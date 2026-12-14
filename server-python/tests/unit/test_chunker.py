from app.ingestion.chunker import chunk_pages
from app.ingestion.extract import PageText


def words(n: int, prefix: str) -> str:
    return " ".join(f"{prefix}{i}" for i in range(n))


def test_respects_token_budget_and_overlaps_neighbours():
    chunks = chunk_pages([PageText(1, None, words(600, "word"))], 100, 20)
    assert len(chunks) > 3
    assert all(c.token_count <= 100 for c in chunks)
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert current.start_offset < previous.end_offset  # that is the overlap
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_offsets_point_at_the_exact_source_text():
    text = words(300, "alpha")
    chunks = chunk_pages([PageText(4, None, text)], 80, 10)
    assert all(text[c.start_offset : c.end_offset] == c.text and c.page_number == 4 for c in chunks)


def test_never_mixes_pages_or_sections():
    chunks = chunk_pages([PageText(1, "Intro", words(250, "one")), PageText(2, "Methods", words(250, "two"))], 100, 20)
    for c in chunks:
        assert ("two" not in c.text) if c.page_number == 1 else ("one" not in c.text)
    assert any(c.section_title == "Methods" for c in chunks)
    assert chunks[-1].index == len(chunks) - 1  # indexes continue across pages


def test_short_and_empty_pages():
    assert len(chunk_pages([PageText(1, None, "A short page.")], 100, 20)) == 1
    assert chunk_pages([PageText(1, None, "   ")], 100, 20) == []


def test_zero_overlap_gives_disjoint_chunks():
    chunks = chunk_pages([PageText(1, None, words(200, "w"))], 50, 0)
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert current.start_offset >= previous.end_offset


def test_special_token_text_is_treated_as_plain_text():
    chunks = chunk_pages([PageText(1, None, "before <|endoftext|> after")], 100, 10)
    assert chunks[0].text == "before <|endoftext|> after"
