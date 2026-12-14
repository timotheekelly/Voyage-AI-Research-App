from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from app.dependencies import CurrentUser, get_conversation_service
from app.schemas.requests import CreateConversationRequest
from app.schemas.responses import ConversationResponse
from app.services.conversations import ConversationService

router = APIRouter(tags=["conversations"])
ConversationServiceDep = Annotated[ConversationService, Depends(get_conversation_service)]
_EXCLUDE_NONE = {"response_model_exclude_none": True}


@router.get("/conversations", response_model=list[ConversationResponse], **_EXCLUDE_NONE)
async def list_conversations(
    user: CurrentUser,
    conversations: ConversationServiceDep,
    workspace_id: Annotated[str | None, Query(alias="workspaceId")] = None,
):
    return [ConversationResponse.summary(c) for c in await conversations.list_conversations(user, workspace_id)]


@router.post("/conversations", status_code=201, response_model=ConversationResponse, **_EXCLUDE_NONE)
async def create_conversation(
    body: CreateConversationRequest,
    request: Request,
    response: Response,
    user: CurrentUser,
    conversations: ConversationServiceDep,
):
    created = await conversations.create(user, body)
    response.headers["Location"] = f"{request.url.path.rstrip('/')}/{created.id}"
    return ConversationResponse.with_messages(created, [])


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse, **_EXCLUDE_NONE)
async def get_conversation(conversation_id: str, user: CurrentUser, conversations: ConversationServiceDep):
    conversation = await conversations.require_owned(user, conversation_id)
    return ConversationResponse.with_messages(conversation, await conversations.messages_of(conversation.id))


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, user: CurrentUser, conversations: ConversationServiceDep) -> Response:
    await conversations.delete(user, conversation_id)
    return Response(status_code=204)
