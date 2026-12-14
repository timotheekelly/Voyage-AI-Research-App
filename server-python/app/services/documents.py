import logging
from datetime import UTC, datetime

from bson import ObjectId
from fastapi import UploadFile

from app.config import Settings
from app.errors import ApiException
from app.models.document import DocumentMetadata, ProcessingStatus, ResearchDocument
from app.models.ids import parse_object_id
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.services.file_storage import FileStorage
from app.services.ingestion import IngestionQueue
from app.services.workspaces import WorkspaceService

log = logging.getLogger(__name__)

# Content type is decided from the file extension (and, for PDFs, the header); client-declared types are not trusted.
_EXTENSIONS = {".pdf": "application/pdf", ".md": "text/markdown", ".markdown": "text/markdown", ".txt": "text/plain"}
_STORED_SUFFIX = {"application/pdf": ".pdf", "text/markdown": ".md", "text/plain": ".txt"}


class DocumentService:
    """Document metadata, upload validation and deletion. Text processing happens in IngestionService."""

    def __init__(
        self,
        documents: DocumentRepository,
        chunks: ChunkRepository,
        workspaces: WorkspaceService,
        storage: FileStorage,
        queue: IngestionQueue,
        settings: Settings,
    ):
        self._documents, self._chunks, self._workspaces = documents, chunks, workspaces
        self._storage, self._queue, self._s = storage, queue, settings

    async def list_documents(self, user_id: str, workspace_id: str | None) -> list[ResearchDocument]:
        scope = await self._workspaces.resolve_scope(user_id, workspace_id, allow_all_accessible=True)
        return await self._documents.list_in_workspaces(scope)

    async def get(self, user_id: str, document_id: str) -> ResearchDocument:
        doc = await self._documents.find(parse_object_id(document_id, "Document"))
        if doc is None:
            raise ApiException.not_found("Document")
        await self._workspaces.require_member(doc.workspace_id, user_id)
        return doc

    async def upload(
        self, user_id: str, workspace_id: str, file: UploadFile, metadata: DocumentMetadata, title: str | None
    ) -> ResearchDocument:
        workspace = await self._workspaces.require_member(workspace_id, user_id)
        filename = _safe_filename(file.filename)
        content_type = _content_type_for(filename)
        data = await file.read(self._s.max_upload_bytes + 1)  # never buffer more than the limit
        if len(data) > self._s.max_upload_bytes:
            raise ApiException(413, "PAYLOAD_TOO_LARGE", "The uploaded file exceeds the maximum allowed size.")
        if not data:
            raise ApiException.bad_request("The uploaded file is empty.")
        if content_type == "application/pdf" and not data.startswith(b"%PDF-"):
            raise ApiException.bad_request("The file is not a valid PDF.")

        document_id = ObjectId()
        storage_key = f"{document_id}{_STORED_SUFFIX[content_type]}"
        doc = ResearchDocument(
            id=document_id,
            workspace_id=workspace.id,
            title=(title or "").strip() or _stem(filename),
            filename=filename,
            content_type=content_type,
            metadata=metadata,
            processing_status=ProcessingStatus.UPLOADING,
            storage_key=storage_key,
            size_bytes=len(data),
            uploaded_at=datetime.now(UTC),
        )
        await self._documents.insert(doc)
        try:
            await self._storage.store(storage_key, data)
        except OSError as exc:
            await self._documents.delete(document_id)  # do not leave a document with no file behind
            raise ApiException(500, "STORAGE_FAILED", "The file could not be stored.", cause=exc) from exc

        await self._documents.set_status(document_id, ProcessingStatus.PROCESSING)
        doc.processing_status = ProcessingStatus.PROCESSING
        try:
            self._queue.submit(document_id)
        except ApiException:
            await self._storage.delete(storage_key)
            await self._documents.delete(document_id)
            raise
        return doc

    async def delete(self, user_id: str, document_id: str) -> None:
        doc = await self.get(user_id, document_id)
        if doc.processing_status in (ProcessingStatus.PROCESSING, ProcessingStatus.UPLOADING):
            raise ApiException.conflict("The document is still being processed and cannot be deleted yet.")
        await self._chunks.delete_for_document(doc.id)
        try:
            await self._storage.delete(doc.storage_key)
        except OSError:
            log.warning("Could not delete stored file for %s", doc.id, exc_info=True)
        await self._documents.delete(doc.id)


def _safe_filename(name: str | None) -> str:
    if not name or not name.strip():
        return "upload"
    return name.replace("\\", "/").rsplit("/", 1)[-1]


def _content_type_for(filename: str) -> str:
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    try:
        return _EXTENSIONS[suffix]
    except KeyError:
        raise ApiException.bad_request(
            "Unsupported file type. Supported formats: PDF, plain text (.txt), Markdown (.md)."
        ) from None


def _stem(filename: str) -> str:
    dot = filename.rfind(".")
    return filename[:dot] if dot > 0 else filename
