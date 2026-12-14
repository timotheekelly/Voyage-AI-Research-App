from fastapi import APIRouter, Request, Response

from app.api.documents import DocumentServiceDep
from app.dependencies import CurrentUser, WorkspaceServiceDep
from app.schemas.requests import CreateWorkspaceRequest
from app.schemas.responses import DocumentResponse, WorkspaceResponse

router = APIRouter(tags=["workspaces"])
_EXCLUDE_NONE = {"response_model_exclude_none": True}


@router.get("/workspaces", response_model=list[WorkspaceResponse], **_EXCLUDE_NONE)
async def list_workspaces(user: CurrentUser, workspaces: WorkspaceServiceDep):
    return [WorkspaceResponse.from_model(w) for w in await workspaces.list_for(user)]


@router.post("/workspaces", status_code=201, response_model=WorkspaceResponse, **_EXCLUDE_NONE)
async def create_workspace(
    body: CreateWorkspaceRequest, request: Request, response: Response, user: CurrentUser, workspaces: WorkspaceServiceDep
):
    created = WorkspaceResponse.from_model(await workspaces.create(user, body))
    response.headers["Location"] = f"{request.url.path.rstrip('/')}/{created.id}"
    return created


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceResponse, **_EXCLUDE_NONE)
async def get_workspace(workspace_id: str, user: CurrentUser, workspaces: WorkspaceServiceDep):
    return WorkspaceResponse.from_model(await workspaces.require_member(workspace_id, user))


@router.get("/workspaces/{workspace_id}/documents", response_model=list[DocumentResponse], **_EXCLUDE_NONE)
async def list_workspace_documents(workspace_id: str, user: CurrentUser, documents: DocumentServiceDep):
    return [DocumentResponse.from_model(d) for d in await documents.list_documents(user, workspace_id)]
