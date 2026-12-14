"""Applies defaults and validates retrieval settings. Unsupported configurations are rejected with 400."""

from dataclasses import dataclass

from app.config import Settings
from app.errors import ApiException
from app.schemas.retrieval import Filters, Reranking, RetrievalStrategy


@dataclass(frozen=True, slots=True)
class ResolvedReranking:
    enabled: bool
    candidate_count: int
    final_result_count: int


class RetrievalRequestResolver:
    def __init__(self, settings: Settings):
        self._s = settings

    def strategy(self, requested: RetrievalStrategy | None) -> RetrievalStrategy:
        return requested or RetrievalStrategy.HYBRID

    def reranking(self, reranking: Reranking | None) -> ResolvedReranking:
        """None means "not specified": reranking is off and the defaults apply to the result limit."""
        s = self._s
        if reranking is None:
            return ResolvedReranking(False, s.default_candidate_count, s.default_final_result_count)
        candidates = reranking.candidate_count or s.default_candidate_count
        final = reranking.final_result_count or s.default_final_result_count
        if candidates > s.max_candidate_count:
            raise ApiException.bad_request(f"reranking.candidateCount cannot exceed {s.max_candidate_count}.")
        if final > candidates:
            raise ApiException.bad_request("reranking.finalResultCount cannot exceed reranking.candidateCount.")
        return ResolvedReranking(reranking.enabled, candidates, final)

    def filters(self, filters: Filters | None) -> Filters | None:
        if filters is None or filters.is_empty():
            return None
        years = filters.publication_year
        if years and years.min is not None and years.max is not None and years.min > years.max:
            raise ApiException.bad_request("filters.publicationYear.min cannot be greater than max.")
        return filters
