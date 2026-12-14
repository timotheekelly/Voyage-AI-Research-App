"""The five versioned retrieval services. Each is deliberately small and explicit; AtlasChunkSearch does the work."""

from bson import ObjectId

from app.config import RetrievalConfiguration, Settings
from app.errors import ApiException
from app.retrieval.atlas import AtlasChunkSearch
from app.retrieval.indexes import AtlasIndexService
from app.retrieval.resolver import RetrievalRequestResolver
from app.retrieval.types import RetrievalOutcome, RetrievalQuery
from app.schemas.responses import RetrievalConfigurationResponse
from app.schemas.retrieval import Filters, Optimization, Reranking, RetrievalStrategy


class VectorRetrievalService:
    """V1: semantic retrieval only, via Atlas Vector Search on the automated-embedding index."""

    def __init__(self, search: AtlasChunkSearch, settings: Settings):
        self._search, self._s = search, settings

    async def retrieve(self, question: str, workspace_ids: list[ObjectId]) -> RetrievalOutcome:
        n = self._s.default_final_result_count
        return await self._search.search(
            RetrievalQuery(
                question,
                workspace_ids,
                RetrievalStrategy.VECTOR,
                False,
                None,
                n,
                n,
                self._s.default_configuration.index_name,
            )
        )


class HybridRetrievalService:
    """V2: vector, text or hybrid retrieval.

    Exact-term queries ("AP1000", an author name) are where TEXT/HYBRID shine: lexical search matches the literal
    token, while a vector search only finds passages that are semantically close and can rank a rare identifier poorly.
    """

    def __init__(self, search: AtlasChunkSearch, resolver: RetrievalRequestResolver, settings: Settings):
        self._search, self._resolver, self._s = search, resolver, settings

    async def retrieve(
        self, question: str, workspace_ids: list[ObjectId], strategy: RetrievalStrategy | None
    ) -> RetrievalOutcome:
        s = self._s
        return await self._search.search(
            RetrievalQuery(
                question,
                workspace_ids,
                self._resolver.strategy(strategy),
                False,
                None,
                s.default_candidate_count,
                s.default_final_result_count,
                s.default_configuration.index_name,
            )
        )


class RerankingRetrievalService:
    """V3: first-stage retrieval, then Atlas-native $rerank (Voyage reranker) when enabled."""

    def __init__(self, search: AtlasChunkSearch, resolver: RetrievalRequestResolver, settings: Settings):
        self._search, self._resolver, self._s = search, resolver, settings

    async def retrieve(
        self, question: str, workspace_ids: list[ObjectId], strategy: RetrievalStrategy | None, reranking: Reranking | None
    ) -> RetrievalOutcome:
        rr = self._resolver.reranking(reranking)
        return await self._search.search(
            RetrievalQuery(
                question,
                workspace_ids,
                self._resolver.strategy(strategy),
                rr.enabled,
                None,
                rr.candidate_count,
                rr.final_result_count,
                self._s.default_configuration.index_name,
            )
        )


class FilteredRetrievalService:
    """V4: V3 plus metadata filters. Authorized workspace ids and filters are both applied inside the Atlas query."""

    def __init__(self, search: AtlasChunkSearch, resolver: RetrievalRequestResolver, settings: Settings):
        self._search, self._resolver, self._s = search, resolver, settings

    async def retrieve(
        self,
        question: str,
        workspace_ids: list[ObjectId],
        strategy: RetrievalStrategy | None,
        reranking: Reranking | None,
        filters: Filters | None,
    ) -> RetrievalOutcome:
        rr = self._resolver.reranking(reranking)
        return await self._search.search(
            RetrievalQuery(
                question,
                workspace_ids,
                self._resolver.strategy(strategy),
                rr.enabled,
                self._resolver.filters(filters),
                rr.candidate_count,
                rr.final_result_count,
                self._s.default_configuration.index_name,
            )
        )


class OptimizedRetrievalService:
    """V5: V4 plus a selectable retrieval configuration.

    Clients choose from the server-defined registry; arbitrary model names or quantization values are rejected.
    Each configuration is served by its own Atlas vector index, because changing the embedding model or the
    quantization rebuilds an index.
    """

    def __init__(
        self, search: AtlasChunkSearch, indexes: AtlasIndexService, resolver: RetrievalRequestResolver, settings: Settings
    ):
        self._search, self._indexes, self._resolver, self._s = search, indexes, resolver, settings

    async def retrieve(
        self,
        question: str,
        workspace_ids: list[ObjectId],
        strategy: RetrievalStrategy | None,
        reranking: Reranking | None,
        filters: Filters | None,
        optimization: Optimization | None,
    ) -> RetrievalOutcome:
        config = self.resolve_configuration(
            optimization.embedding_configuration if optimization else None,
            optimization.quantization if optimization else None,
        )
        rr = self._resolver.reranking(reranking)
        return await self._search.search(
            RetrievalQuery(
                question,
                workspace_ids,
                self._resolver.strategy(strategy),
                rr.enabled,
                self._resolver.filters(filters),
                rr.candidate_count,
                rr.final_result_count,
                config.index_name,
            )
        )

    def resolve_configuration(self, config_id: str | None, quantization: str | None) -> RetrievalConfiguration:
        wanted = config_id or "default"
        config = next((c for c in self._s.retrieval_configurations if c.id == wanted), None)
        if config is None:
            raise ApiException.bad_request(
                f"Unsupported optimization.embeddingConfiguration '{wanted}'. See GET /api/v5/retrieval/configurations."
            )
        if quantization and quantization != config.quantization:
            raise ApiException.bad_request(
                f"Unsupported optimization.quantization '{quantization}' for configuration '{wanted}' "
                f"(supported: {config.quantization})."
            )
        return config

    async def configurations(self) -> list[RetrievalConfigurationResponse]:
        out = []
        for c in self._s.retrieval_configurations:
            reason = await self._indexes.unavailable_reason(c.index_name)
            out.append(
                RetrievalConfigurationResponse(
                    id=c.id,
                    label=c.label,
                    embedding_model=c.embedding_model,
                    quantization=c.quantization,
                    requires_reindex=c.requires_reindex,
                    requires_reembedding=c.requires_reembedding,
                    available=reason is None,
                    unavailable_reason=reason,
                    description=c.description,
                )
            )
        return out
