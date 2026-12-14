import pytest
from bson import ObjectId

from app.models.document import ProcessingStatus
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.services.readiness import ReadinessMonitor
from tests.conftest import wait_until
from tests.unit.test_extract import make_pdf

pytestmark = pytest.mark.integration


async def upload(api, workspace_id, name, content: bytes, version="v3", **form):
    return await api.post(
        f"/api/{version}/documents",
        data={"workspaceId": workspace_id, **form},
        files={"file": (name, content, "application/octet-stream")},
    )


async def test_upload_stores_chunks_but_is_not_ready_until_embeddings_are_queryable(app, api):
    ws = await api.create_workspace("Docs")
    text = ("Nuclear energy provides low-carbon baseload power. " * 200).encode()
    response = await upload(
        api,
        ws,
        "nuclear.txt",
        text,
        author="Research Institute",
        publicationYear="2024",
        documentType="academic-paper",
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
    current = (await api.get(f"/api/v3/documents/{created['id']}")).json()
    assert current["processingStatus"] == "PROCESSING" and current["chunkCount"] == await chunks.count_for_document(doc_id)
    stored = await chunks.list_for_document(doc_id)
    assert stored and all(c["ready"] is False for c in stored)  # retrieval filters on ready=true: not searchable yet
    assert all(c["workspace_id"] == ObjectId(ws) and c["page_number"] is None for c in stored)  # no invented page numbers
    assert stored[0]["metadata"] == {
        "author": "Research Institute",
        "publication_year": 2024,
        "source": None,
        "document_type": "academic-paper",
        "tags": ["energy", "nuclear"],
    }
    assert [c["chunk_index"] for c in stored] == list(range(len(stored)))


async def _stored(chunks, doc_id):
    return await chunks.count_for_document(doc_id) > 0


async def test_readiness_monitor_marks_ready_only_when_every_chunk_is_queryable(app, api, search):
    ws = await api.create_workspace("Docs")
    created = (await upload(api, ws, "a.txt", b"Some text to embed. " * 50)).json()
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
    ws = await api.create_workspace("Docs")
    doc_id = ObjectId((await upload(api, ws, "a.txt", b"Some text to embed. " * 50)).json()["id"])
    docs, chunks = DocumentRepository(app.state.db), ChunkRepository(app.state.db)
    await wait_until(lambda: _stored(chunks, doc_id))
    impatient = app.state.settings.model_copy(update={"readiness_timeout_seconds": 0.0})
    await ReadinessMonitor(docs, chunks, search, impatient).check_processing_documents()
    failed = await docs.find(doc_id)
    assert failed.processing_status is ProcessingStatus.FAILED and "not queryable" in failed.failure_reason
    assert await chunks.count_for_document(doc_id) == 0


async def test_pdf_pages_are_preserved_for_citations(app, api):
    ws = await api.create_workspace("Docs")
    pdf = make_pdf("Alpha page one content about reactors.", "Beta page two content about storage.")
    doc_id = ObjectId((await upload(api, ws, "paper.pdf", pdf)).json()["id"])
    chunks = ChunkRepository(app.state.db)
    await wait_until(lambda: _stored(chunks, doc_id))
    stored = await chunks.list_for_document(doc_id)
    assert [c["page_number"] for c in stored] == [1, 2]
    assert (await api.get(f"/api/v1/documents/{doc_id}")).json()["pageCount"] == 2


async def test_processing_documents_cannot_be_deleted_but_ready_ones_can(api, fixtures):
    ws = await api.create_workspace("Docs")
    busy = await fixtures.save_document(ws, "Busy", ProcessingStatus.PROCESSING)
    assert (await api.delete(f"/api/v1/documents/{busy.id}")).status_code == 409
    done = await fixtures.save_document(ws, "Done", ProcessingStatus.READY)
    assert (await api.delete(f"/api/v1/documents/{done.id}")).status_code == 204
    assert (await api.get(f"/api/v1/documents/{done.id}")).status_code == 404


async def test_failed_extraction_marks_the_document_failed_and_leaves_no_chunks(app, api):
    ws = await api.create_workspace("Docs")
    doc_id = ObjectId((await upload(api, ws, "broken.pdf", b"%PDF-1.4 garbage, not a real pdf")).json()["id"])
    docs = DocumentRepository(app.state.db)
    await wait_until(lambda: _failed(docs, doc_id))
    body = (await api.get(f"/api/v1/documents/{doc_id}")).json()
    assert (body["processingStatus"], body["failureReason"]) == ("FAILED", "The PDF could not be read.")
    assert await ChunkRepository(app.state.db).count_for_document(doc_id) == 0


async def _failed(docs, doc_id):
    doc = await docs.find(doc_id)
    return doc and doc.processing_status is ProcessingStatus.FAILED


async def test_rejects_unsupported_types_fake_pdfs_and_empty_files(api):
    ws = await api.create_workspace("Docs")
    assert (await upload(api, ws, "virus.exe", b"MZ")).status_code == 400
    fake = await upload(api, ws, "fake.pdf", b"this is plain text")
    assert fake.status_code == 400 and fake.json()["message"] == "The file is not a valid PDF."
    assert (await upload(api, ws, "empty.txt", b"")).status_code == 400
    missing_file = await api.post("/api/v1/documents", data={"workspaceId": ws})
    assert missing_file.status_code == 400 and missing_file.json()["error"] == "VALIDATION_FAILED"


async def test_oversized_uploads_are_rejected_with_413(app, api):
    ws = await api.create_workspace("Docs")
    limit = app.state.settings.max_upload_bytes
    response = await upload(api, ws, "big.txt", b"x" * (limit + 1))
    assert response.status_code == 413 and response.json()["error"] == "PAYLOAD_TOO_LARGE"


async def test_non_members_cannot_upload_or_read_documents(make_api, fixtures):
    owner, intruder = make_api(), make_api()
    ws = await owner.create_workspace("Private")
    assert (await upload(intruder, ws, "a.txt", b"hello world")).status_code == 403
    doc = await fixtures.save_document(ws, "Secret")
    assert (await intruder.get(f"/api/v1/documents/{doc.id}")).status_code == 403
    assert (await intruder.get("/api/v1/documents", params={"workspaceId": ws})).status_code == 403
    listed = (await owner.get("/api/v1/documents", params={"workspaceId": ws})).json()
    assert [d["title"] for d in listed] == ["Secret"]
