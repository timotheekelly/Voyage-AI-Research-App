"""Token-sized sliding-window chunking."""

import re
from dataclasses import dataclass
from functools import lru_cache

import tiktoken

from app.ingestion.extract import PageText

_WORD = re.compile(r"\S+")


@dataclass(frozen=True, slots=True)
class ChunkText:
    index: int
    page_number: int | None
    section_title: str | None
    start_offset: int
    end_offset: int
    text: str
    token_count: int


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    # cl100k_base is an APPROXIMATION of Voyage's tokenizer: counts differ slightly, which is fine for sizing chunks.
    return tiktoken.get_encoding("cl100k_base")


def chunk_pages(pages: list[PageText], chunk_size: int, overlap: int) -> list[ChunkText]:
    """Split pages into ~chunk_size-token chunks that repeat ~overlap tokens between neighbours.

    Windows are built over whitespace-delimited words, so chunks are exact substrings of the page text (offsets are
    exact) and never cut a word. A chunk never crosses a page or section boundary. Pure and synchronous (CPU-bound).
    """
    chunks: list[ChunkText] = []
    for page in pages:
        _chunk_page(page, chunk_size, overlap, chunks)
    return chunks


def _chunk_page(page: PageText, chunk_size: int, overlap: int, out: list[ChunkText]) -> None:
    text = page.text
    words = [(m.start(), m.end(), m.group()) for m in _WORD.finditer(text)]
    if not words:
        return
    # encode_ordinary: document text must never be interpreted as special tokens like <|endoftext|>
    counts = [len(t) for t in _encoding().encode_ordinary_batch([f" {w}" for _, _, w in words])]
    n = len(words)
    i = 0
    while i < n:
        j, total = i, 0
        while j < n and (j == i or total + counts[j] <= chunk_size):
            total += counts[j]
            j += 1
        start, end = words[i][0], words[j - 1][1]
        out.append(ChunkText(len(out), page.page_number, page.section_title, start, end, text[start:end], total))
        if j >= n:
            break
        # Next window starts far enough back to repeat roughly `overlap` tokens, but always makes progress.
        k, carried = j, 0
        while k > i + 1 and carried + counts[k - 1] <= overlap:
            carried += counts[k - 1]
            k -= 1
        i = k
