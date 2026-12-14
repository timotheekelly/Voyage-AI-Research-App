"""One router per API version: each has its own request type, so a version rejects settings it does not support.

Handlers stay thin: build the service request, hand the version's retrieval call to ChatService, return the result.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies import (
    CurrentUser,
    get_chat_service,
    get_filtered_retrieval,
    get_hybrid_retrieval,
    get_optimized_retrieval,
    get_reranking_retrieval,
    get_vector_retrieval,
)
from app.retrieval.services import (
    FilteredRetrievalService,
    HybridRetrievalService,
    OptimizedRetrievalService,
    RerankingRetrievalService,
    VectorRetrievalService,
)
from app.schemas.requests import ChatV1Request, ChatV2Request, ChatV3Request, ChatV4Request, ChatV5Request
from app.schemas.responses import ChatResponse, RetrievalConfigurationResponse
from app.services.chat import ChatRequest, ChatService

ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]
_OPTS = {"response_model": ChatResponse, "response_model_exclude_none": True}

v1 = APIRouter(tags=["v1 · vector search"])
v2 = APIRouter(tags=["v2 · hybrid search"])
v3 = APIRouter(tags=["v3 · reranking"])
v4 = APIRouter(tags=["v4 · filtered retrieval"])
v5 = APIRouter(tags=["v5 · optimization"])


@v1.post("/chat", **_OPTS)
async def chat_v1(
    body: ChatV1Request,
    user: CurrentUser,
    chat: ChatServiceDep,
    retrieval: Annotated[VectorRetrievalService, Depends(get_vector_retrieval)],
):
    req = ChatRequest(user, body.question, body.workspace_id, body.conversation_id)
    return await chat.chat(req, lambda scope: retrieval.retrieve(body.question, scope))


@v2.post("/chat", **_OPTS)
async def chat_v2(
    body: ChatV2Request,
    user: CurrentUser,
    chat: ChatServiceDep,
    retrieval: Annotated[HybridRetrievalService, Depends(get_hybrid_retrieval)],
):
    req = ChatRequest(user, body.question, body.workspace_id, body.conversation_id)
    return await chat.chat(req, lambda scope: retrieval.retrieve(body.question, scope, body.retrieval_strategy))


@v3.post("/chat", **_OPTS)
async def chat_v3(
    body: ChatV3Request,
    user: CurrentUser,
    chat: ChatServiceDep,
    retrieval: Annotated[RerankingRetrievalService, Depends(get_reranking_retrieval)],
):
    req = ChatRequest(user, body.question, body.workspace_id, body.conversation_id)
    return await chat.chat(
        req, lambda scope: retrieval.retrieve(body.question, scope, body.retrieval_strategy, body.reranking)
    )


@v4.post("/chat", **_OPTS)
async def chat_v4(
    body: ChatV4Request,
    user: CurrentUser,
    chat: ChatServiceDep,
    retrieval: Annotated[FilteredRetrievalService, Depends(get_filtered_retrieval)],
):
    req = ChatRequest(user, body.question, body.workspace_id, body.conversation_id, allow_all_workspaces=True)
    return await chat.chat(
        req, lambda scope: retrieval.retrieve(body.question, scope, body.retrieval_strategy, body.reranking, body.filters)
    )


@v5.post("/chat", **_OPTS)
async def chat_v5(
    body: ChatV5Request,
    user: CurrentUser,
    chat: ChatServiceDep,
    retrieval: Annotated[OptimizedRetrievalService, Depends(get_optimized_retrieval)],
):
    diagnostics = bool(body.optimization and body.optimization.diagnostics_enabled)
    req = ChatRequest(
        user, body.question, body.workspace_id, body.conversation_id, allow_all_workspaces=True, diagnostics=diagnostics
    )
    return await chat.chat(
        req,
        lambda scope: retrieval.retrieve(
            body.question, scope, body.retrieval_strategy, body.reranking, body.filters, body.optimization
        ),
    )


@v5.get("/retrieval/configurations", response_model=list[RetrievalConfigurationResponse], response_model_exclude_none=True)
async def retrieval_configurations(
    user: CurrentUser, retrieval: Annotated[OptimizedRetrievalService, Depends(get_optimized_retrieval)]
):
    """Which retrieval configurations exist and whether their Atlas indexes are queryable right now."""
    return await retrieval.configurations()
