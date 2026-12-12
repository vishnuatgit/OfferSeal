"""Put a verify QR code onto an offer letter PDF, in memory: nothing is kept.

The code is added as an incremental update: the original file's bytes are kept as they are and the stamp is
appended after them. So a code that carries the original file's SHA-256 (`pdf_sha256`, `pdf_bytes`) seals the
whole letter: `sealed()` checks that a PDF is exactly that original plus this stamp, and nothing else.
"""

from __future__ import annotations

import base64
import hashlib
import io
import time

from PIL import Image
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.errors import PdfReadError

from offerseal.proof import qr

MAX_PAGES = 30
SIZE = 92  # points: about 3.2 cm, which phones read easily from print
MARGIN = 28


PAGES = ("last", "first")
CORNERS = ("bottom-right", "bottom-left", "top-right", "top-left")


class StampError(ValueError):
    pass


class SealTimeout(Exception):
    """Checking a sealed PDF ran past its time budget (a huge or complex file). The caller reports
    'couldn't confirm', never a verdict."""


SEAL_BUDGET_SECONDS = 8.0


def fingerprint(pdf: bytes) -> str:
    """The file's SHA-256, base64url without padding, as the `pdf_sha256` claim carries it."""
    return base64.urlsafe_b64encode(hashlib.sha256(pdf).digest()).rstrip(b"=").decode("ascii")


def stamp(pdf: bytes, link: str, *, page: str = "last", corner: str = "bottom-right") -> bytes:
    from offerseal.extract import MAX_PAGE_STREAM

    try:
        reader = PdfReader(io.BytesIO(pdf))
        if reader.is_encrypted:
            raise StampError("That PDF is password-protected. Save a copy without a password and try again.")
        if not 0 < len(reader.pages) <= MAX_PAGES:
            raise StampError(f"The letter must have 1 to {MAX_PAGES} pages.")
        page_index = 0 if page == "first" else -1
        contents = reader.pages[page_index].get_contents()
        if contents is not None and len(contents.get_data()) > MAX_PAGE_STREAM:
            raise StampError("That page has too many drawing instructions to stamp. Print it to a new PDF first.")
        # An embedded image, not vector shapes, so OfferSeal (and other readers) can find the code in the PDF too.
        png = Image.open(io.BytesIO(qr.png(link, scale=8))).convert("L")
        buf = io.BytesIO()
        png.save(buf, "PDF", resolution=72)
        mark = PdfReader(io.BytesIO(buf.getvalue())).pages[0]
        writer = PdfWriter(io.BytesIO(pdf), incremental=True)  # the original bytes stay as they are
        target = writer.pages[page_index]
        if target.rotation % 360:
            target.transfer_rotation_to_content()  # a turned page: place the code where the reader sees the corner
        box = target.cropbox  # the part of the page that is shown and printed
        scale = SIZE / float(mark.mediabox.width)
        left = float(box.left) + MARGIN if corner.endswith("left") else float(box.right) - MARGIN - SIZE
        bottom = float(box.top) - MARGIN - SIZE if corner.startswith("top") else float(box.bottom) + MARGIN
        target.merge_transformed_page(mark, Transformation().scale(scale).translate(left, bottom))
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    except StampError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError, AttributeError, RecursionError) as exc:
        raise StampError("That file could not be read as a PDF.") from exc


def sealed(pdf: bytes, link: str, sha256: str, size: int, *, budget: float = SEAL_BUDGET_SECONDS) -> bool:
    """Whether `pdf` is exactly the sealed original (`size` bytes with this SHA-256) with this code stamped on it.

    Tries each page/corner the stamp could sit in (up to eight re-stamps). Raises `SealTimeout` if that runs past
    `budget` seconds, so one oversized file can't tie up a worker."""
    if not 0 < size < len(pdf) or fingerprint(pdf[:size]) != sha256:
        return False
    original = pdf[:size]
    deadline = time.monotonic() + budget
    for page in PAGES:
        for corner in CORNERS:
            if time.monotonic() > deadline:
                raise SealTimeout
            try:
                if stamp(original, link, page=page, corner=corner) == pdf:
                    return True
            except StampError:
                return False
    return False
