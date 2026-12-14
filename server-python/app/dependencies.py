"""FastAPI dependencies: shared resources live on app.state (created in the lifespan); services are built per request."""

from typing import Annotated

from fastapi import Depends, Request
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings
from app.generation.llm import AnswerGenerator
from app.repositories.chunks import ChunkRepository
from app.repositories.conversations import ConversationRepository
from app.repositories.documents import DocumentRepository
from app.repositories.evaluations import EvaluationRepository
from app.repositories.workspaces import WorkspaceRepository
from app.retrieval.atlas import AtlasChunkSearch
from app.retrieval.indexes import AtlasIndexService
from app.retrieval.resolver import RetrievalRequestResolver
from app.retrieval.services import (
    FilteredRetrievalService,
    HybridRetrievalService,
    OptimizedRetrievalService,
    RerankingRetrievalService,
    VectorRetrievalService,
)
from app.security import authenticate
from app.services.chat import ChatService
from app.services.conversations import ConversationService
from app.services.documents import DocumentService
from app.services.evaluation import EvaluationQueue, EvaluationService
from app.services.file_storage import FileStorage
from app.services.ingestion import IngestionQueue
from app.services.workspaces import WorkspaceService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> AsyncDatabase:
    return request.app.state.db


SettingsDep = Annotated[Settings, Depends(get_settings)]
DbDep = Annotated[AsyncDatabase, Depends(get_db)]
CurrentUser = Annotated[str, Depends(authenticate)]


def get_workspace_service(db: DbDep) -> WorkspaceService:
    return WorkspaceService(WorkspaceRepository(db))


WorkspaceServiceDep = Annotated[WorkspaceService, Depends(get_workspace_service)]


def get_document_service(
    request: Request, db: DbDep, workspaces: WorkspaceServiceDep, settings: SettingsDep
) -> DocumentService:
    state = request.app.state
    return DocumentService(
        DocumentRepository(db), ChunkRepository(db), workspaces, state.storage, state.ingestion_queue, settings
    )


def get_conversation_service(db: DbDep, workspaces: WorkspaceServiceDep) -> ConversationService:
    return ConversationService(ConversationRepository(db), workspaces)


def get_chat_service(
    request: Request,
    db: DbDep,
    workspaces: WorkspaceServiceDep,
    conversations: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ChatService:
    generator: AnswerGenerator = request.app.state.generator
    return ChatService(workspaces, conversations, DocumentRepository(db), generator)


def get_chunk_search(request: Request) -> AtlasChunkSearch:
    return request.app.state.chunk_search


def get_index_service(request: Request) -> AtlasIndexService:
    return request.app.state.indexes


ChunkSearchDep = Annotated[AtlasChunkSearch, Depends(get_chunk_search)]


def get_resolver(settings: SettingsDep) -> RetrievalRequestResolver:
    return RetrievalRequestResolver(settings)


ResolverDep = Annotated[RetrievalRequestResolver, Depends(get_resolver)]


def get_vector_retrieval(search: ChunkSearchDep, settings: SettingsDep) -> VectorRetrievalService:
    return VectorRetrievalService(search, settings)


def get_hybrid_retrieval(search: ChunkSearchDep, resolver: ResolverDep, settings: SettingsDep) -> HybridRetrievalService:
    return HybridRetrievalService(search, resolver, settings)


def get_reranking_retrieval(
    search: ChunkSearchDep, resolver: ResolverDep, settings: SettingsDep
) -> RerankingRetrievalService:
    return RerankingRetrievalService(search, resolver, settings)


def get_filtered_retrieval(search: ChunkSearchDep, resolver: ResolverDep, settings: SettingsDep) -> FilteredRetrievalService:
    return FilteredRetrievalService(search, resolver, settings)


def get_optimized_retrieval(
    search: ChunkSearchDep,
    resolver: ResolverDep,
    settings: SettingsDep,
    indexes: Annotated[AtlasIndexService, Depends(get_index_service)],
) -> OptimizedRetrievalService:
    return OptimizedRetrievalService(search, indexes, resolver, settings)


def get_evaluation_service(
    request: Request,
    db: DbDep,
    workspaces: WorkspaceServiceDep,
    resolver: ResolverDep,
    retrieval: Annotated[OptimizedRetrievalService, Depends(get_optimized_retrieval)],
) -> EvaluationService:
    queue: EvaluationQueue = request.app.state.evaluation_queue
    return EvaluationService(EvaluationRepository(db), workspaces, resolver, retrieval, queue)


__all__ = ["FileStorage", "IngestionQueue", "ChunkRepository"]
