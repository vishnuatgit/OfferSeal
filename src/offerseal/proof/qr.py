"""QR codes for verify links, as PNG and SVG (segno, no image library needed)."""

from __future__ import annotations

import io

import segno


def verify_link(verifier: str, code: str) -> str:
    """The code goes after `#`, so browsers never send it to any server's access log."""
    return verifier.rstrip("/") + "/v#" + code


def make(link: str):
    return segno.make(link, error="m", micro=False)


def png(link: str, scale: int = 4) -> bytes:
    buf = io.BytesIO()
    make(link).save(buf, kind="png", scale=scale, border=2)
    return buf.getvalue()


def svg(link: str, scale: int = 4) -> bytes:
    buf = io.BytesIO()
    make(link).save(buf, kind="svg", scale=scale, border=2, xmldecl=False, svgns=True, title="OfferSeal verify code")
    return buf.getvalue()
