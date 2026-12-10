"""Verify a signed code against the issuer's company file."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from hireproof.proof import jws
from hireproof.proof.company import CompanyFileError, CompanyFiles, HiringFile, well_known_url
from hireproof.report import Status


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
            "This doesn't look like a complete HireProof code. Paste the whole link printed under the QR code, "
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
    out.status = Status.PASSED
    retired = " (a retired key: still valid for letters issued while it was in use)" if key.status == "retired" else ""
    out.reason = f"Signed by {parsed.iss} with key {parsed.kid!r}{retired}."
    return out
