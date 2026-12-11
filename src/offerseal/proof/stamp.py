"""Put a verify QR code onto an offer letter PDF, in memory: nothing is kept."""

from __future__ import annotations

import io

from PIL import Image
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.errors import PdfReadError

from offerseal.proof import qr

MAX_PAGES = 30
SIZE = 92  # points: about 3.2 cm, which phones read easily from print
MARGIN = 28


class StampError(ValueError):
    pass


def stamp(pdf: bytes, link: str, *, page: str = "last", corner: str = "bottom-right") -> bytes:
    try:
        reader = PdfReader(io.BytesIO(pdf))
        if reader.is_encrypted:
            raise StampError("That PDF is password-protected. Save a copy without a password and try again.")
        if not 0 < len(reader.pages) <= MAX_PAGES:
            raise StampError(f"The letter must have 1 to {MAX_PAGES} pages.")
        # An embedded image, not vector shapes, so OfferSeal (and other readers) can find the code in the PDF too.
        png = Image.open(io.BytesIO(qr.png(link, scale=8))).convert("L")
        buf = io.BytesIO()
        png.save(buf, "PDF", resolution=72)
        mark = PdfReader(io.BytesIO(buf.getvalue())).pages[0]
        writer = PdfWriter(clone_from=reader)
        target = writer.pages[0 if page == "first" else -1]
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
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as exc:
        raise StampError("That file could not be read as a PDF.") from exc
