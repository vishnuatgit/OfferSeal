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
    key_holder: str | None = None
    company: HiringFile | None = None
    company_error: CompanyFileError | None = None
    withdrawn: bool = False  # the company has listed this letter's ID as withdrawn
    revoked: bool = False  # the company has revoked the key that signed it
    expired_on: str | None = None  # the signed end date (exp) has passed: that day, as YYYY-MM-DD in India
    new_key: str | None = None  # the signing key is new (YYYY-MM-DD): from its "from" date, or first seen here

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
    out.key_holder = key.holder
    if key.status == "revoked":
        out.status = Status.WARNING
        out.revoked = True
        out.reason = (
            f"{parsed.iss} has revoked the key {parsed.kid!r} that signed this code, so its signature can no longer "
            "be trusted: anyone who got hold of the key could have made it. Confirm the offer with the company "
            "directly, using contact details from its own website."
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
    outside = _outside_key_dates(parsed.claims.get("iat"), key) or _not_allowed(
        parsed.claims.get("doc"), key, parsed.iss
    )
    if outside:
        out.status = Status.WARNING
        out.reason = outside
        return out
    jti = parsed.claims.get("jti")
    if jti and jti in out.company.withdrawn_letters:
        out.status = Status.WARNING
        out.withdrawn = True
        out.reason = (
            f"{parsed.iss} has withdrawn this letter (ID {jti}) in its own company file, so it is no longer a "
            "valid offer. Ask the company directly, using contact details from its own website, whether there "
            "is a newer letter."
        )
        return out
    ended = _ended(parsed.claims.get("exp"))
    if ended:
        out.status = Status.WARNING
        out.expired_on = ended
        out.reason = (
            f"{parsed.iss} sealed this offer with an end date, {ended}, and that day has passed. It was really "
            "signed by the company, but it is no longer an open offer. Ask the company whether it still stands."
        )
        return out
    out.status = Status.PASSED
    out.new_key = _new_key(parsed.iss, key, files)
    retired = " (a retired key: still valid for letters issued while it was in use)" if key.status == "retired" else ""
    held = f", held by {key.holder}" if key.holder else ""
    out.reason = f"Signed by {parsed.iss} with key {parsed.kid!r}{held}{retired}."
    return out


def _ended(exp, now: float | None = None) -> str | None:
    """The signed end date as YYYY-MM-DD (India time) if it has passed, else None."""
    import time
    from datetime import datetime, timedelta, timezone

    if not isinstance(exp, int) or isinstance(exp, bool) or exp > (now if now is not None else time.time()):
        return None
    return datetime.fromtimestamp(exp, timezone(timedelta(hours=5, minutes=30))).date().isoformat()


DOC_NAMES = {"offer": "offer letters", "interview": "interview invitations", "certificate": "certificates"}


def _not_allowed(doc, key, iss: str) -> str | None:
    """A key used for a kind of document its company doesn't allow it to sign (its `docs`)."""
    if not key.docs:
        return None
    kind = doc if isinstance(doc, str) and doc else "offer"
    if kind in key.docs:
        return None
    allowed = " and ".join(DOC_NAMES[d] for d in key.docs)
    holder = f", held by {key.holder}," if key.holder else ""
    return (
        f"{iss}'s company file allows key {key.kid!r}{holder} to sign only {allowed}, not "
        f"{DOC_NAMES.get(kind, 'this kind of document')}. Confirm with the company directly."
    )


NEW_KEY_DAYS = 14


def _new_key(iss: str, key, files) -> str | None:
    """The day a key was added, when that was in the last 14 days: by the key's own "from" date, or by when this
    server first saw it in a file it already knew. New keys are normal (keys are rotated); this is a notice, not
    a warning, because a key added very recently is also what a hijacked website or DNS would serve."""
    from datetime import UTC, date, datetime, timedelta

    today = datetime.now(UTC).astimezone(timezone_india()).date()
    days = []
    try:
        if key.from_:
            days.append(date.fromisoformat(key.from_))
    except ValueError:
        pass
    added = getattr(files, "key_added", None)
    seen = added(iss, key.kid) if added else None
    if seen:
        days.append(datetime.fromtimestamp(seen, UTC).astimezone(timezone_india()).date())
    recent = [d for d in days if timedelta(0) <= today - d < timedelta(days=NEW_KEY_DAYS)]
    return max(recent).isoformat() if recent else None


def timezone_india():
    from datetime import timedelta, timezone

    return timezone(timedelta(hours=5, minutes=30))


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
