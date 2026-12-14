import pymupdf
import pytest

from app.ingestion.extract import DocumentExtractionError, PageText, extract, normalize


def make_pdf(*pages: str) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_pdf_text_is_extracted_per_page_with_page_numbers():
    pages = extract("application/pdf", make_pdf("Nuclear energy overview", "Reactor safety systems"))
    assert [p.page_number for p in pages] == [1, 2]
    assert "Nuclear energy overview" in pages[0].text
    assert "Reactor safety" in pages[1].text


def test_corrupt_pdf_is_rejected():
    with pytest.raises(DocumentExtractionError):
        extract("application/pdf", b"%PDF-1.4 not really a pdf")


def test_pdf_without_text_is_rejected():
    with pytest.raises(DocumentExtractionError, match="No extractable text"):
        extract("application/pdf", make_pdf(""))


def test_markdown_is_split_by_heading_and_ignores_headings_in_code_fences():
    md = "Preamble\n\n# Intro\nHello\n\n## Methods\n```\n# not a heading\n```\nText"
    sections = extract("text/markdown", md.encode())
    assert [s.section_title for s in sections] == [None, "Intro", "Methods"]
    assert "# not a heading" in sections[2].text


def test_plain_text_is_one_block_without_an_invented_page_number():
    assert extract("text/plain", b"just text") == [PageText(None, None, "just text")]


def test_normalize_collapses_blank_runs_and_control_characters():
    assert normalize("a\r\n\r\n\r\n\r\nb\x00c") == "a\n\nbc"
