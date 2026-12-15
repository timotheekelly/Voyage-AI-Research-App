from fastapi import APIRouter

from app.dependencies import ChatServiceDep
from app.schemas.requests import ChatRequest
from app.schemas.responses import ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse, response_model_exclude_none=True)
async def chat(body: ChatRequest, chat: ChatServiceDep):
    """Ask a question. Retrieves passages with Atlas Vector Search and answers from them, with citations."""
    return await chat.chat(body.question, body.conversation_id)
