from typing import Annotated

from fastapi import APIRouter, Query

from app.dependencies import CurrentUser, DbDep, WorkspaceServiceDep
from app.repositories.documents import DocumentRepository
from app.schemas.responses import RetrievalOptionsResponse

router = APIRouter(tags=["retrieval"])


@router.get("/retrieval/options", response_model=RetrievalOptionsResponse)
async def retrieval_options(
    user: CurrentUser,
    workspaces: WorkspaceServiceDep,
    db: DbDep,
    workspace_id: Annotated[str | None, Query(alias="workspaceId")] = None,
):
    """V4/V5: the document types and tags that exist in the caller's workspaces, to populate filter controls."""
    scope = await workspaces.resolve_scope(user, workspace_id, allow_all_accessible=True)
    documents = DocumentRepository(db)
    types = await documents.distinct("metadata.document_type", scope)
    tags = await documents.distinct("metadata.tags", scope)
    return RetrievalOptionsResponse(document_types=sorted(t for t in types if t), tags=sorted(t for t in tags if t))
