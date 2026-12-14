"""Turns the model's [n] markers into verified citations.

The prompt numbers the retrieved passages 1..N; here every marker is checked against that range. Markers that do not
refer to a retrieved passage are removed, and valid ones are renumbered in order of first use so the returned
citations line up with the markers in the text. The LLM never supplies document ids, pages or titles.
"""

import re
from dataclasses import dataclass

from bson import ObjectId

from app.models.conversation import StoredCitation
from app.retrieval.types import RetrievedChunk

_MARKER = re.compile(r"(\s?)\[(\d{1,3})]")


@dataclass(frozen=True, slots=True)
class ResolvedAnswer:
    text: str
    citations: list[StoredCitation]


def resolve_citations(answer: str, passages: list[RetrievedChunk], titles: dict[ObjectId, str]) -> ResolvedAnswer:
    renumbered: dict[int, int] = {}  # original marker -> new marker

    def replace(match: re.Match[str]) -> str:
        original = int(match.group(2))
        if not 1 <= original <= len(passages):
            return ""  # invented source: drop the marker
        number = renumbered.setdefault(original, len(renumbered) + 1)
        return f"{match.group(1)}[{number}]"

    text = _MARKER.sub(replace, answer).strip()
    citations = []
    for original, number in renumbered.items():
        p = passages[original - 1]
        citations.append(
            StoredCitation(
                number,
                p.document_id,
                p.chunk_id,
                titles.get(p.document_id, "Untitled document"),
                p.page_number,
                p.section_title,
                p.content,
                p.score,
            )
        )
    return ResolvedAnswer(text, citations)
