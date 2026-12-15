import pytest
from bson import ObjectId

from app.models.document import ProcessingStatus
from app.models.workspace import DEFAULT_WORKSPACE_ID
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.services.readiness import ReadinessMonitor
from tests.conftest import wait_until
from tests.unit.test_extract import make_pdf

pytestmark = pytest.mark.integration


async def upload(api, name, content: bytes, **form):
    return await api.post("/api/v1/documents", data=form, files={"file": (name, content, "application/octet-stream")})


async def test_upload_stores_chunks_but_is_not_ready_until_embeddings_are_queryable(app, api):
    text = ("Nuclear energy provides low-carbon baseload power. " * 200).encode()
    response = await upload(
        api,
        "nuclear.txt",
        text,
        author="Research Institute",
        publicationYear="2024",
        tags="energy,nuclear",
    )
    assert response.status_code == 201
    created = response.json()
    assert (created["processingStatus"], created["title"], created["tags"]) == (
        "PROCESSING",
        "nuclear",
        ["energy", "nuclear"],
    )
    doc_id = ObjectId(created["id"])

    chunks = ChunkRepository(app.state.db)
    await wait_until(lambda: _stored(chunks, doc_id))

    # Chunks exist, yet the document is still PROCESSING: embeddings are not known to be queryable.
    current = (await api.get(f"/api/v1/documents/{created['id']}")).json()
    assert current["processingStatus"] == "PROCESSING" and current["chunkCount"] == await chunks.count_for_document(doc_id)
    stored = await chunks.list_for_document(doc_id)
    assert stored and all(c["ready"] is False for c in stored)  # retrieval filters on ready=true: not searchable yet
    assert all(
        c["workspace_id"] == DEFAULT_WORKSPACE_ID and c["page_number"] is None for c in stored
    )  # no invented page numbers
    assert stored[0]["metadata"] == {
        "author": "Research Institute",
        "publication_year": 2024,
        "source": None,
        "tags": ["energy", "nuclear"],
    }
    assert [c["chunk_index"] for c in stored] == list(range(len(stored)))


async def _stored(chunks, doc_id):
    return await chunks.count_for_document(doc_id) > 0


async def test_readiness_monitor_marks_ready_only_when_every_chunk_is_queryable(app, api, search):
    created = (await upload(api, "a.txt", b"Some text to embed. " * 50)).json()
    doc_id = ObjectId(created["id"])
    docs, chunks = DocumentRepository(app.state.db), ChunkRepository(app.state.db)
    await wait_until(lambda: _stored(chunks, doc_id))
    monitor = ReadinessMonitor(docs, chunks, search, app.state.settings)

    search.queryable = False
    await monitor.check_processing_documents()
    assert (await docs.find(doc_id)).processing_status is ProcessingStatus.PROCESSING

    search.queryable = True  # Atlas finished embedding
    await monitor.check_processing_documents()
    assert (await docs.find(doc_id)).processing_status is ProcessingStatus.READY
    assert all(c["ready"] for c in await chunks.list_for_document(doc_id))


async def test_a_document_that_never_becomes_queryable_fails_instead_of_hanging(app, api, search):
    doc_id = ObjectId((await upload(api, "a.txt", b"Some text to embed. " * 50)).json()["id"])
    docs, chunks = DocumentRepository(app.state.db), ChunkRepository(app.state.db)
    await wait_until(lambda: _stored(chunks, doc_id))
    impatient = app.state.settings.model_copy(update={"readiness_timeout_seconds": 0.0})
    await ReadinessMonitor(docs, chunks, search, impatient).check_processing_documents()
    failed = await docs.find(doc_id)
    assert failed.processing_status is ProcessingStatus.FAILED and "not queryable" in failed.failure_reason
    assert await chunks.count_for_document(doc_id) == 0


async def test_pdf_pages_are_preserved_for_citations(app, api):
    pdf = make_pdf("Alpha page one content about reactors.", "Beta page two content about storage.")
    doc_id = ObjectId((await upload(api, "paper.pdf", pdf)).json()["id"])
    chunks = ChunkRepository(app.state.db)
    await wait_until(lambda: _stored(chunks, doc_id))
    stored = await chunks.list_for_document(doc_id)
    assert [c["page_number"] for c in stored] == [1, 2]
    assert (await api.get(f"/api/v1/documents/{doc_id}")).json()["pageCount"] == 2


async def test_processing_documents_cannot_be_deleted_but_ready_ones_can(api, fixtures):
    busy = await fixtures.save_document("Busy", ProcessingStatus.PROCESSING)
    assert (await api.delete(f"/api/v1/documents/{busy.id}")).status_code == 409
    done = await fixtures.save_document("Done", ProcessingStatus.READY)
    assert (await api.delete(f"/api/v1/documents/{done.id}")).status_code == 204
    assert (await api.get(f"/api/v1/documents/{done.id}")).status_code == 404


async def test_failed_extraction_marks_the_document_failed_and_leaves_no_chunks(app, api):
    doc_id = ObjectId((await upload(api, "broken.pdf", b"%PDF-1.4 garbage, not a real pdf")).json()["id"])
    docs = DocumentRepository(app.state.db)
    await wait_until(lambda: _failed(docs, doc_id))
    body = (await api.get(f"/api/v1/documents/{doc_id}")).json()
    assert (body["processingStatus"], body["failureReason"]) == ("FAILED", "The PDF could not be read.")
    assert await ChunkRepository(app.state.db).count_for_document(doc_id) == 0


async def _failed(docs, doc_id):
    doc = await docs.find(doc_id)
    return doc and doc.processing_status is ProcessingStatus.FAILED


async def test_rejects_unsupported_types_fake_pdfs_and_empty_files(api):
    assert (await upload(api, "virus.exe", b"MZ")).status_code == 400
    fake = await upload(api, "fake.pdf", b"this is plain text")
    assert fake.status_code == 400 and fake.json()["message"] == "The file is not a valid PDF."
    assert (await upload(api, "empty.txt", b"")).status_code == 400
    missing_file = await api.post("/api/v1/documents")
    assert missing_file.status_code == 400 and missing_file.json()["error"] == "VALIDATION_FAILED"


async def test_oversized_uploads_are_rejected_with_413(app, api):
    limit = app.state.settings.max_upload_bytes
    response = await upload(api, "big.txt", b"x" * (limit + 1))
    assert response.status_code == 413 and response.json()["error"] == "PAYLOAD_TOO_LARGE"
