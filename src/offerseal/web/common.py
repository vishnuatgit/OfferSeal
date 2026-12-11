"""Shared by the web app and its route modules: limits, form models, titles and small helpers."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from starlette.formparsers import MultiPartParser

from offerseal import screen
from offerseal.proof.domains import plain_domain
from offerseal.report import Contact, Report, Status

HERE = Path(__file__).parent
MAX_UPLOAD = 5 * 1024 * 1024
SCREEN_LIMITS = {"cvs": screen.MAX_CVS, "mb": screen.MAX_CV_BYTES // (1024 * 1024), "ocr": screen.MAX_OCR_CVS}
READ_QUEUE_SECONDS = 25
MAX_TEXT = 100_000

MAX_JD = 20_000  # characters in a job description
# Keep uploads in memory: never spooled to a temporary file on disk.
MultiPartParser.spool_max_size = MAX_UPLOAD + 1024 * 1024
log = logging.getLogger("offerseal.web")

CHECK_TITLES = {
    "signature": "Signature on the letter",
    "claims_match": "Letter text matches what was signed",
    "official_channels": "Contacts the company lists",
    "fee_request": "Fees or deposits",
    "payment_details": "UPI IDs, bank accounts, payment links",
    "sensitive_request": "OTPs, PINs, passwords, ID copies",
    "free_mail_sender": "Free email senders",
    "pressure_language": "Pressure and secrecy",
    "chat_only_process": "No interview, chat-only hiring",
    "risky_links": "Shorteners, forms, app downloads",
    "brand_impersonation": "Well-known company names",
    "lookalike_domain": "Look-alike website names",
    "easy_money": "Easy money and paid tasks",
    "email_auth": "Email sender checks",
    "domain_age": "How old the website name is",
    "website": "The company's website",
    "company_ids": "CIN and GSTIN numbers",
    "government_claim": "Government or AICTE claims",
    "missing_identity": "Company name and address",
    "pdf_metadata": "How the PDF was made",
    "college_list": "Your college's recruiter list",
}


# Prefetch our own pages on hover (moderate) or press: plain GET pages only, never the API, files or downloads.
SPECULATION_RULES = json.dumps(
    {
        "prefetch": [
            {
                "where": {
                    "and": [
                        {"href_matches": "/*"},
                        {"not": {"href_matches": "/api/*"}},
                        {"not": {"href_matches": "/static/*"}},
                        {"not": {"href_matches": "/demo/qr.*"}},
                        {"not": {"href_matches": "/.well-known/*"}},
                        {"not": {"selector_matches": "[download], [data-no-prefetch]"}},
                    ]
                },
                "eagerness": "moderate",
            }
        ]
    }
)


class CheckIn(BaseModel):
    text: str = Field(default="", max_length=MAX_TEXT)
    company_domain: str | None = Field(default=None, max_length=253)
    code: str | None = Field(default=None, max_length=8192)
    contacts: list[Contact] = Field(default_factory=list, max_length=10)
    college_domain: str | None = Field(default=None, max_length=253)


class AtsIn(BaseModel):
    cv_text: str = Field(max_length=MAX_TEXT)
    job_description: str = Field(max_length=MAX_JD)
    region: Literal["auto", "india", "abroad"] = "auto"


class VerifyIn(BaseModel):
    code: str = Field(max_length=8192)
    letter_text: str = Field(default="", max_length=MAX_TEXT)


def _asset_version() -> str:
    """A fingerprint of the static files, so browsers fetch them again whenever they change."""
    digest = hashlib.sha256()
    for name in ("app.css", "app.js", "theme.js"):
        digest.update((HERE / "static" / name).read_bytes())
    return digest.hexdigest()[:10]


def _skip_summary(checks) -> str:
    """'8 checks didn't apply, 7 because no offer text was given'."""
    n = len(checks)
    head = f"{n} {'check' if n == 1 else 'checks'} didn't apply"
    reason, count = Counter((c.reason or "").rstrip(".") for c in checks).most_common(1)[0]
    if not reason:
        return head
    reason = reason[0].lower() + reason[1:]
    return f"{head}: {reason}" if count == n else f"{head}, {count} because {reason}"


def _nice_date(value: str | None) -> str | None:
    """2027-01-11 -> 11 January 2027; anything else unchanged."""
    try:
        d = date.fromisoformat(value or "")
    except ValueError:
        return value
    return f"{d.day} {d:%B %Y}"


def highlight(text: str, report: Report) -> list[tuple[str, str | None, str | None]] | None:
    """The text split into plain and marked parts (with the check that marked each), for every warning."""
    spans = sorted(
        (ev.start, ev.end, c.severity.value if c.severity else "caution", c.id)
        for c in report.checks
        if c.status == Status.WARNING and c.id != "signature"
        for ev in c.evidence
        if ev.start is not None and ev.end is not None and ev.end > ev.start
    )
    if not spans:
        return None
    parts: list[tuple[str, str | None, str | None]] = []
    pos = 0
    for start, end, severity, check_id in spans:
        start = max(start, pos)
        if end <= start:
            continue
        if start > pos:
            parts.append((text[pos:start], None, None))
        parts.append((text[start:end], severity, check_id))
        pos = end
    parts.append((text[pos:], None, None))
    return parts


def _demo_domain() -> str:
    for name in ("OFFERSEAL_PUBLIC_HOST", "RENDER_EXTERNAL_HOSTNAME"):
        domain = plain_domain(os.environ.get(name, ""))
        if domain:
            return domain
    return "demo.offerseal.test"


class Feedback(BaseModel):
    answer: Literal["yes", "no"]
    token: str = Field(default="", max_length=100)


class QrBatch(BaseModel):
    links: list[str] = Field(min_length=1, max_length=200)


def verify_link(link: str) -> bool:
    """An OfferSeal verify link (http or https, a code after /v#), short enough for a QR code."""
    scheme, _, rest = link.partition("://")
    return scheme in ("http", "https") and "/v#eyJ" in rest and len(link) <= 4400 and not any(c.isspace() for c in link)


def ascii_domain(value: str) -> str:
    """A website name in another script (bücher.de, 例え.jp) in the form DNS uses (xn--...); others unchanged."""
    try:
        return value.encode("idna").decode("ascii") if not value.isascii() else value
    except UnicodeError:
        return value


class QrRequest(BaseModel):
    link: str = Field(max_length=4400)


def letter_words(text: str, code: str) -> int:
    """Real words (four letters or more) in an upload besides its code and links. A screenshot of just the QR code
    has almost none: OCR reads the code's squares as short noise such as "Efe acm fi um et es"."""
    text = (text or "").replace(code, " ")
    words = (w.strip(".,;:!?()\"'") for w in text.split() if "://" not in w and "#" not in w)
    return len([w for w in words if len(w) >= 4 and w.isalpha()])


COMPANY_FIELDS = (
    "name",
    "domain",
    "cin",
    "careers",
    "emails",
    "phones",
    "agencies",
    "portals",
    "withdrawn",
    "key",
    "kid",
    "holder",
    "roles",
    "may_offer",
    "may_interview",
    "may_certificate",
)
