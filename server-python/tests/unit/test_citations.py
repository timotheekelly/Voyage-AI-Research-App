from bson import ObjectId

from app.generation.citations import resolve_citations
from app.generation.prompts import build_user_prompt
from app.retrieval.types import RetrievedChunk

D1, D2 = ObjectId(), ObjectId()
PASSAGES = [
    RetrievedChunk(ObjectId(), D1, ObjectId(), "First passage", 3, None, 0.9),
    RetrievedChunk(ObjectId(), D2, ObjectId(), "Second passage", None, "Methods", 0.8),
    RetrievedChunk(ObjectId(), D1, ObjectId(), "Third passage", 5, None, 0.7),
]
TITLES = {D1: "Doc One", D2: "Doc Two"}


def test_maps_markers_to_real_chunks_and_renumbers_by_first_use():
    r = resolve_citations("Claim A [3]. Claim B [1][3].", PASSAGES, TITLES)
    assert r.text == "Claim A [1]. Claim B [2][1]."
    assert [c.chunk_id for c in r.citations] == [PASSAGES[2].chunk_id, PASSAGES[0].chunk_id]
    assert [c.reference for c in r.citations] == [1, 2]
    assert (r.citations[0].title, r.citations[0].page_number, r.citations[0].passage) == ("Doc One", 5, "Third passage")


def test_removes_invented_markers():
    r = resolve_citations("Real [2] and invented [9] and zero [0].", PASSAGES, TITLES)
    assert r.text == "Real [1] and invented and zero."
    assert [c.chunk_id for c in r.citations] == [PASSAGES[1].chunk_id]


def test_answer_without_markers_has_no_citations():
    r = resolve_citations("I cannot answer from the supplied documents.", PASSAGES, TITLES)
    assert r.citations == [] and r.text == "I cannot answer from the supplied documents."


def test_unknown_document_gets_a_placeholder_title_not_an_invented_one():
    assert resolve_citations("x [1]", PASSAGES, {}).citations[0].title == "Untitled document"


def test_context_numbers_passages_and_labels_location_without_inventing_pages():
    prompt = build_user_prompt("What?", PASSAGES, TITLES)
    assert "[1] (Doc One, page 3)\nFirst passage" in prompt
    assert "[2] (Doc Two, section Methods)\nSecond passage" in prompt  # no page for plain text / markdown
    assert prompt.endswith("Question: What?")
