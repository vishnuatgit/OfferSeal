"""Text out of uploads, in memory only. Phase one: text PDFs (pypdf). OCR and email files come later."""

from __future__ import annotations

import io

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_PAGES = 20
MAX_CHARS = 100_000


class ExtractError(ValueError):
    pass


def pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractError("The PDF is password-protected.")
        parts = [(page.extract_text() or "") for page in reader.pages[:MAX_PAGES]]
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, ExtractError):
            raise
        raise ExtractError("The PDF could not be read.") from exc
    text = "\n".join(parts).strip()
    if not text:
        raise ExtractError("The PDF has no text layer (it may be a scan). Paste the text instead.")
    return text[:MAX_CHARS]
