from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile

from app.dependencies import CurrentUser, get_document_service
from app.models.document import DocumentMetadata
from app.schemas.responses import DocumentResponse
from app.services.documents import DocumentService

router = APIRouter(tags=["documents"])
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
_EXCLUDE_NONE = {"response_model_exclude_none": True}


@router.get("/documents", response_model=list[DocumentResponse], **_EXCLUDE_NONE)
async def list_documents(
    user: CurrentUser,
    documents: DocumentServiceDep,
    workspace_id: Annotated[str | None, Query(alias="workspaceId")] = None,
):
    return [DocumentResponse.from_model(d) for d in await documents.list_documents(user, workspace_id)]


@router.post("/documents", status_code=201, response_model=DocumentResponse, **_EXCLUDE_NONE)
async def upload_document(
    request: Request,
    response: Response,
    user: CurrentUser,
    documents: DocumentServiceDep,
    file: Annotated[UploadFile, File()],
    workspace_id: Annotated[str, Form(alias="workspaceId")],
    title: Annotated[str | None, Form()] = None,
    author: Annotated[str | None, Form()] = None,
    publication_year: Annotated[int | None, Form(alias="publicationYear")] = None,
    document_type: Annotated[str | None, Form(alias="documentType")] = None,
    source: Annotated[str | None, Form()] = None,
    tags: Annotated[list[str] | None, Form()] = None,
):
    """Multipart upload (PDF, .txt, .md). Returns 201 with processingStatus PROCESSING; the document becomes
    READY only after Atlas has embedded every chunk (poll GET /documents/{id})."""
    metadata = DocumentMetadata(
        author=(author or "").strip() or None,
        publication_year=publication_year,
        source=(source or "").strip() or None,
        document_type=(document_type or "").strip() or "document",
        tags=[t.strip() for raw in tags or [] for t in raw.split(",") if t.strip()],
    )  # "a,b" and repeated fields
    created = DocumentResponse.from_model(await documents.upload(user, workspace_id, file, metadata, title))
    response.headers["Location"] = f"{request.url.path.rstrip('/')}/{created.id}"
    return created


@router.get("/documents/{document_id}", response_model=DocumentResponse, **_EXCLUDE_NONE)
async def get_document(document_id: str, user: CurrentUser, documents: DocumentServiceDep):
    return DocumentResponse.from_model(await documents.get(user, document_id))


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: str, user: CurrentUser, documents: DocumentServiceDep) -> Response:
    await documents.delete(user, document_id)
    return Response(status_code=204)
