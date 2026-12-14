from datetime import UTC, datetime

from bson import ObjectId

from app.errors import ApiException
from app.models.ids import parse_object_id
from app.models.workspace import ResearchWorkspace
from app.repositories.workspaces import WorkspaceRepository
from app.schemas.requests import CreateWorkspaceRequest


class WorkspaceService:
    """Workspace management, and the single place where workspace authorization is decided."""

    def __init__(self, workspaces: WorkspaceRepository):
        self._workspaces = workspaces

    async def list_for(self, user_id: str) -> list[ResearchWorkspace]:
        return await self._workspaces.list_for_member(user_id)

    async def create(self, user_id: str, request: CreateWorkspaceRequest) -> ResearchWorkspace:
        if await self._workspaces.owner_has_name(user_id, request.name):
            raise ApiException.conflict(f"You already own a workspace named '{request.name}'.")
        workspace = ResearchWorkspace(ObjectId(), request.name, request.description, user_id, [user_id], datetime.now(UTC))
        await self._workspaces.insert(workspace)
        return workspace

    async def require_member(self, workspace_id: str | ObjectId, user_id: str) -> ResearchWorkspace:
        """404 if the workspace does not exist, 403 if the user is not a member."""
        oid = workspace_id if isinstance(workspace_id, ObjectId) else parse_object_id(workspace_id, "Workspace")
        workspace = await self._workspaces.find(oid)
        if workspace is None:
            raise ApiException.not_found("Workspace")
        if not workspace.has_member(user_id):
            raise ApiException.forbidden("You do not have access to this workspace.")
        return workspace

    async def resolve_scope(self, user_id: str, workspace_id: str | None, *, allow_all_accessible: bool) -> list[ObjectId]:
        """The workspace ids a request may search.

        These ids go INTO the retrieval query's filter, so chunks from unauthorized workspaces are never retrieved
        (rather than retrieved and filtered afterwards). With an explicit workspace the caller must be a member;
        without one (only where allowed) the scope is every workspace the caller belongs to.
        """
        if workspace_id:
            return [(await self.require_member(workspace_id, user_id)).id]
        if not allow_all_accessible:
            raise ApiException.bad_request("workspaceId is required.")
        ids = [w.id for w in await self._workspaces.list_for_member(user_id)]
        if not ids:
            raise ApiException.bad_request("You do not belong to any workspace yet. Create one first.")
        return ids
