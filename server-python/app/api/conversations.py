from fastapi import APIRouter, Request, Response

from app.dependencies import ConversationServiceDep
from app.schemas.requests import CreateConversationRequest
from app.schemas.responses import ConversationResponse

router = APIRouter(tags=["conversations"])
_EXCLUDE_NONE = {"response_model_exclude_none": True}


@router.get("/conversations", response_model=list[ConversationResponse], **_EXCLUDE_NONE)
async def list_conversations(conversations: ConversationServiceDep):
    return [ConversationResponse.summary(c) for c in await conversations.list_conversations()]


@router.post("/conversations", status_code=201, response_model=ConversationResponse, **_EXCLUDE_NONE)
async def create_conversation(
    body: CreateConversationRequest, request: Request, response: Response, conversations: ConversationServiceDep
):
    created = await conversations.create(body)
    response.headers["Location"] = f"{request.url.path.rstrip('/')}/{created.id}"
    return ConversationResponse.with_messages(created, [])


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse, **_EXCLUDE_NONE)
async def get_conversation(conversation_id: str, conversations: ConversationServiceDep):
    conversation = await conversations.get(conversation_id)
    return ConversationResponse.with_messages(conversation, await conversations.messages_of(conversation.id))


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str, conversations: ConversationServiceDep) -> Response:
    await conversations.delete(conversation_id)
    return Response(status_code=204)
