"""Verify a signed code against the issuer's company file."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from offerseal.proof import jws
from offerseal.proof.company import CompanyFileError, CompanyFiles, HiringFile, well_known_url
from offerseal.report import Status


@dataclass
class Outcome:
    status: Status
    reason: str
    claims: dict[str, Any] = field(default_factory=dict)
    kid: str | None = None
    key_status: str | None = None
    company: HiringFile | None = None
    company_error: CompanyFileError | None = None

    @property
    def iss(self) -> str | None:
        return self.claims.get("iss")


def verify_code(text: str, files: CompanyFiles) -> Outcome:
    try:
        parsed = jws.parse(text)
    except jws.CodeError as exc:
        if exc.refused:
            return Outcome(Status.WARNING, exc.reason)
        return Outcome(
            Status.UNVERIFIED,
            "This doesn't look like a complete OfferSeal code. Paste the whole link printed under the QR code, "
            f"or upload a screenshot of the QR code. (Details: {exc.reason})",
        )
    out = Outcome(Status.UNVERIFIED, "", claims=parsed.claims, kid=parsed.kid)
    try:
        out.company = files.get(parsed.iss)
    except CompanyFileError as exc:
        out.company_error = exc
        out.reason = f"The company file at {well_known_url(parsed.iss)} could not be read: {exc.reason}."
        return out
    key = out.company.key(parsed.kid)
    if key is None:
        out.status = Status.WARNING
        out.reason = f"The key {parsed.kid!r} is not listed in {parsed.iss}'s company file."
        return out
    out.key_status = key.status
    if key.status == "revoked":
        out.reason = (
            f"{parsed.iss} has revoked the key this letter was signed with, so its signature can no longer "
            "be trusted. Confirm the offer with the company directly."
        )
        return out
    try:
        public = key.public_key()
    except jws.CodeError as exc:
        out.reason = exc.reason
        return out
    if not jws.verify_raw(parsed.code, public):
        out.status = Status.WARNING
        out.reason = (
            "The signature does not match the signed details: the details or the code were changed after "
            "signing, or it was signed with a different key."
        )
        return out
    outside = _outside_key_dates(parsed.claims.get("iat"), key)
    if outside:
        out.status = Status.WARNING
        out.reason = outside
        return out
    out.status = Status.PASSED
    retired = " (a retired key: still valid for letters issued while it was in use)" if key.status == "retired" else ""
    out.reason = f"Signed by {parsed.iss} with key {parsed.kid!r}{retired}."
    return out


def _outside_key_dates(iat, key) -> str | None:
    """A letter dated before its key's "from" day or after a retired key's "until" day. The date is the signer's
    own claim, so this catches mistakes and old keys reused, not a leaked key (that is what "revoked" is for)."""
    if not isinstance(iat, int):
        return None
    from datetime import UTC, date, datetime, timedelta

    # The dates are calendar days in the company's own time zone and the letter's time is UTC, so allow a day
    # either side: a key made just after midnight in India signs letters still dated the day before in UTC.
    day = timedelta(days=1)
    signed = datetime.fromtimestamp(iat, UTC).date()
    try:
        start = date.fromisoformat(key.from_) if key.from_ else None
        end = date.fromisoformat(key.until) if key.until else None
    except ValueError:
        return None
    if start and signed < start - day:
        return f"The letter is dated {signed.isoformat()}, before its key {key.kid!r} was first used ({start})."
    if end and key.status == "retired" and signed > end + day:
        return (
            f"The letter is dated {signed.isoformat()}, after its key {key.kid!r} was retired on {end.isoformat()}. "
            "Confirm the offer with the company directly."
        )
    return None
