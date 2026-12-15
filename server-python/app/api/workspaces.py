from datetime import UTC, datetime

from fastapi import APIRouter

from app.models.workspace import DEFAULT_WORKSPACE_ID, DEFAULT_WORKSPACE_NAME
from app.schemas.responses import WorkspaceResponse

router = APIRouter(tags=["workspaces"])

_STARTED_AT = datetime.now(UTC)


@router.get("/workspaces", response_model=list[WorkspaceResponse])
async def list_workspaces():
    """Part 1 has a single implicit research library; workspace management arrives in a later part."""
    return [WorkspaceResponse(id=str(DEFAULT_WORKSPACE_ID), name=DEFAULT_WORKSPACE_NAME, created_at=_STARTED_AT)]
