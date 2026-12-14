"""Text extraction. Synchronous and CPU-bound: call it with asyncio.to_thread so it never blocks the event loop."""

import re
from dataclasses import dataclass

import pymupdf


class DocumentExtractionError(Exception):
    """Text could not be extracted. The message is safe to store as a document's failure reason."""


@dataclass(frozen=True, slots=True)
class PageText:
    """Text from one PDF page, one Markdown section, or a whole plain-text file."""

    page_number: int | None
    section_title: str | None
    text: str


_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


def normalize(text: str) -> str:
    """Unify line endings, drop control characters and collapse runs of blank lines (paragraph structure is kept)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract(content_type: str, data: bytes) -> list[PageText]:
    match content_type:
        case "application/pdf":
            pages = _extract_pdf(data)
        case "text/markdown":
            pages = _extract_markdown(data.decode("utf-8", errors="replace"))
        case "text/plain":
            # Plain text has no pages, so no page number is invented for it.
            pages = [PageText(None, None, data.decode("utf-8", errors="replace"))]
        case _:
            raise DocumentExtractionError(f"Unsupported content type: {content_type}")
    cleaned = [PageText(p.page_number, p.section_title, normalize(p.text)) for p in pages]
    non_blank = [p for p in cleaned if p.text]
    if not non_blank:
        raise DocumentExtractionError("No extractable text was found (scanned PDFs need OCR, which is not supported).")
    return non_blank


def _extract_pdf(data: bytes) -> list[PageText]:
    try:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise DocumentExtractionError("The PDF is encrypted.")
            # Page boundaries are preserved: each page is its own PageText so chunks never span pages.
            return [PageText(i + 1, None, page.get_text("text")) for i, page in enumerate(pdf)]
    except DocumentExtractionError:
        raise
    except Exception as exc:  # PyMuPDF raises several unrelated types for corrupt files
        raise DocumentExtractionError("The PDF could not be read.") from exc


def _extract_markdown(markdown: str) -> list[PageText]:
    """Split on headings so a chunk never mixes unrelated sections (headings inside code fences are ignored)."""
    sections: list[PageText] = []
    title: str | None = None
    body: list[str] = []
    in_fence = False
    for line in markdown.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        heading = None if in_fence else _HEADING.match(line)
        if heading:
            sections.append(PageText(None, title, "\n".join(body)))
            title, body = heading.group(2), []
        else:
            body.append(line)
    sections.append(PageText(None, title, "\n".join(body)))
    return sections
