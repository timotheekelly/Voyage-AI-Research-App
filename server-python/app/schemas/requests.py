from typing import Annotated

from pydantic import AfterValidator, Field

from app.schemas.base import RequestModel


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


Question = Annotated[str, Field(max_length=4000), AfterValidator(_not_blank)]


class ChatRequest(RequestModel):
    question: Question
    conversation_id: str | None = None
    # Accepted so clients can send it, but Part 1 has a single implicit library, so it is not used.
    workspace_id: str | None = None


class CreateConversationRequest(RequestModel):
    title: str | None = Field(default=None, max_length=200)
    workspace_id: str | None = None
