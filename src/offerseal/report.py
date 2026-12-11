"""The result model: a document in, a report with a proof line and a warning line out."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Status(StrEnum):
    WARNING = "warning"
    PASSED = "passed"
    NOT_APPLICABLE = "not_applicable"
    UNVERIFIED = "unverified"


class Severity(StrEnum):
    SERIOUS = "serious"
    CAUTION = "caution"


class Contact(BaseModel):
    """A channel the user says contacted them: an email, a phone number, an agency or a link."""

    kind: str = Field(pattern="^(email|phone|agency|link)$")
    value: str = Field(max_length=200)
    channel: str | None = Field(default=None, pattern="^(call|whatsapp|sms|email|telegram)$")


class PdfInfo(BaseModel):
    """A PDF's own record of the app that made it and when."""

    producer: str | None = None
    creator: str | None = None
    created: datetime | None = None
    modified: datetime | None = None


class EmailInfo(BaseModel):
    """The headers of an email file or pasted email source that the checks use."""

    sender: str | None = None
    reply_to: str | None = None
    return_path: str | None = None
    subject: str | None = None
    auth_results: str | None = None


class Document(BaseModel):
    """What the checks read. Held in memory only, never stored or logged."""

    text: str = ""
    code: str | None = None
    company_domain: str | None = None
    college_domain: str | None = None  # the student's college website, whose recruiter list is compared
    contacts: list[Contact] = Field(default_factory=list)
    source: str = "paste"
    ocr: bool = False
    pdf: PdfInfo | None = None
    email: EmailInfo | None = None
    notes: list[str] = Field(default_factory=list)
    file: bytes | None = Field(default=None, exclude=True, repr=False)  # an uploaded PDF, for a sealed letter
    links: list[str] = Field(default_factory=list, exclude=True, repr=False)  # verify links read from QR codes


class Evidence(BaseModel):
    quote: str
    match: str | None = None
    start: int | None = None
    end: int | None = None
    note: str | None = None


class CheckResult(BaseModel):
    id: str
    title: str
    status: Status
    severity: Severity | None = None
    why: str = ""
    reason: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class SignedDetails(BaseModel):
    iss: str
    kid: str
    key_status: str | None = None
    key_holder: str | None = None
    jti: str | None = None
    iat: int | None = None
    doc: str | None = None
    name: str | None = None
    role: str | None = None
    start: str | None = None
    pay: str | None = None
    exp: int | None = None  # the offer's signed end date (Unix time), if the company set one
    organisation: str | None = None


class Line(BaseModel):
    kind: str
    text: str


class CompanyMatch(BaseModel):
    """The company an offer names, and its official website if OfferSeal found one. Never a verdict."""

    named: str
    quote: str | None = None
    label: str | None = None
    description: str | None = None
    website: str | None = None
    domain: str | None = None
    domains: list[str] = Field(default_factory=list)
    source: str | None = None
    source_url: str | None = None
    confidence: str = "none"  # listed, strong, possible or none
    offer_domains: list[str] = Field(default_factory=list)
    # same: on the official domain; similar: same name, other ending; differs: another domain; none: no address;
    # name_absent: no official website known, and no address carries the company's name or initials
    agrees: str = "none"
    free_mail: list[str] = Field(default_factory=list)
    looked_up: bool = False
    error: str | None = None
    search_url: str = ""


class Report(BaseModel):
    proof: Line
    warnings: Line
    signed: SignedDetails | None = None
    company: CompanyMatch | None = None
    checks: list[CheckResult]
    next_steps: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    # Drafts for the person to send (see followup.py): made from the offer in memory, never kept.
    confirm_note: str | None = None
    complaint: str | None = None
    disclaimer: str = (
        "OfferSeal shows the signs it found in this text, with quotes. It doesn't judge any company. "
        "A valid signature proves who signed the letter, not that the employer is honest."
    )

    def by_id(self, check_id: str) -> CheckResult | None:
        return next((c for c in self.checks if c.id == check_id), None)


def proof_line(
    signature: CheckResult | None,
    iss: str | None,
    claims: CheckResult | None = None,
    withdrawn: bool = False,
    revoked: bool = False,
    expired_on: str | None = None,
) -> Line:
    """The headline about the proof. A valid signature on a letter whose details differ is a mismatch too:
    the letter was changed after signing, or the code was copied from someone else's letter."""
    if signature is None or signature.status == Status.NOT_APPLICABLE:
        return Line(kind="not_signed", text="Not signed")
    if (
        signature.status == Status.PASSED
        and claims is not None
        and claims.status == Status.WARNING
        and claims.severity == Severity.SERIOUS  # a caution (a code that signs too little) is not a mismatch
    ):
        return Line(kind="mismatch", text="The code is real, but this letter's details differ")
    if signature.status == Status.PASSED:
        return Line(kind="signed", text=f"Signed by {iss}")
    if signature.status == Status.WARNING and withdrawn:
        return Line(kind="mismatch", text=f"Withdrawn by {iss}")
    if signature.status == Status.WARNING and revoked:
        return Line(kind="mismatch", text=f"Key revoked by {iss}")
    if signature.status == Status.WARNING and expired_on:
        return Line(kind="caution", text=f"Signed by {iss}, but the offer ended on {expired_on}")
    if signature.status == Status.WARNING:
        return Line(kind="mismatch", text="Signature does not match")
    return Line(kind="unverified", text="Could not verify")


def warning_line(checks: list[CheckResult]) -> Line:
    warnings = [c for c in checks if c.status == Status.WARNING]
    if any(c.severity == Severity.SERIOUS for c in warnings):
        return Line(kind="serious", text="Serious warning signs")
    if warnings:
        return Line(kind="caution", text="Some warning signs")
    return Line(kind="none", text="No warning signs found. This does not prove the offer is real.")
