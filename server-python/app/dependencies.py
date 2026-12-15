"""FastAPI dependencies: shared resources live on app.state (created in the lifespan); services are built per request."""

from typing import Annotated

from fastapi import Depends, Request
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings
from app.repositories.chunks import ChunkRepository
from app.repositories.conversations import ConversationRepository
from app.repositories.documents import DocumentRepository
from app.services.chat import ChatService
from app.services.conversations import ConversationService
from app.services.documents import DocumentService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> AsyncDatabase:
    return request.app.state.db


SettingsDep = Annotated[Settings, Depends(get_settings)]
DbDep = Annotated[AsyncDatabase, Depends(get_db)]


def get_document_service(request: Request, db: DbDep, settings: SettingsDep) -> DocumentService:
    state = request.app.state
    return DocumentService(DocumentRepository(db), ChunkRepository(db), state.storage, state.ingestion_queue, settings)


def get_conversation_service(db: DbDep) -> ConversationService:
    return ConversationService(ConversationRepository(db))


def get_chat_service(
    request: Request,
    db: DbDep,
    conversations: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ChatService:
    state = request.app.state
    return ChatService(state.vector_search, conversations, DocumentRepository(db), state.generator)


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
ConversationServiceDep = Annotated[ConversationService, Depends(get_conversation_service)]
ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]
