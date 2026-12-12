"""Compact JWS with EdDSA (Ed25519) only, per RFC 7515 and RFC 8037.

Everything is refused unless it is exactly what a OfferSeal signed code may be: `alg` is EdDSA,
the key is never taken from the code itself (`jku`, `jwk`, `x5u`, `x5c`), the code is at most
4 KB, and the issuer is a plain domain name.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from offerseal.proof.domains import plain_domain

MAX_CODE_BYTES = 4096
TYP = "hiring-doc+jws"
REFUSED_HEADERS = ("jku", "jwk", "x5u", "x5c", "crit")
CLAIM_FIELDS = ("name", "role", "start", "pay", "jti", "doc", "pdf_sha256")
_B64 = re.compile(r"^[A-Za-z0-9_-]*$")
# Linear time on hostile input: a code starts only at a non-base64url boundary (the lookbehind, so a run like
# "eyJeyJeyJ…" has one start, not one per character), and each part is capped — a real code is at most 4 KB
# (MAX_CODE_BYTES). Without both, "eyJ" repeated tens of thousands of times is O(n^2) and stalls the server.
CODE_IN_TEXT = re.compile(
    r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,4096}\.eyJ[A-Za-z0-9_-]{8,4096}\.[A-Za-z0-9_-]{0,4096}"
)


class CodeError(ValueError):
    """A code that cannot be checked. `refused` means it asked for something OfferSeal never allows."""

    def __init__(self, reason: str, *, refused: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.refused = refused


def b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64d(text: str) -> bytes:
    if not _B64.match(text) or len(text) % 4 == 1:
        raise CodeError("The code is not valid base64url.")
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError) as exc:
        raise CodeError("The code is not valid base64url.") from exc


def _json_object(raw: bytes, part: str) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CodeError(f"The code's {part} is not valid JSON.") from exc
    if not isinstance(value, dict):
        raise CodeError(f"The code's {part} is not a JSON object.")
    return value


def sign_raw(header: dict[str, Any], payload: bytes, key: Ed25519PrivateKey) -> str:
    signing_input = b64e(json.dumps(header, separators=(",", ":")).encode()) + "." + b64e(payload)
    return signing_input + "." + b64e(key.sign(signing_input.encode("ascii")))


def sign(claims: dict[str, Any], key: Ed25519PrivateKey, kid: str) -> str:
    header = {"alg": "EdDSA", "kid": kid, "typ": TYP}
    body = {k: v for k, v in claims.items() if v not in (None, "")}
    return sign_raw(header, json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode(), key)


def verify_raw(code: str, key: Ed25519PublicKey) -> bool:
    head, _, sig = code.rpartition(".")
    try:
        key.verify(b64d(sig), head.encode("ascii"))
        return True
    except (InvalidSignature, CodeError, UnicodeEncodeError):
        return False


def extract(text: str) -> str:
    """The code from a verify link (`.../v#<code>`), a pasted code, or a letter that prints one."""
    text = (text or "").strip()
    if len(text.encode("utf-8", "ignore")) > MAX_CODE_BYTES * 2:
        raise CodeError("The code is larger than 4 KB.")
    if "#" in text:
        text = text.rsplit("#", 1)[1]
    found = CODE_IN_TEXT.search(text)  # a code among other words: "Scan this: <link> thanks", or in quotes
    if found:
        return found.group(0)
    return re.sub(r"\s+", "", text)


def find_code(text: str) -> str | None:
    match = CODE_IN_TEXT.search(text or "")
    return match.group(0) if match else None


@dataclass(frozen=True)
class Parsed:
    code: str
    header: dict[str, Any]
    claims: dict[str, Any]

    @property
    def kid(self) -> str:
        return self.header["kid"]

    @property
    def iss(self) -> str:
        return self.claims["iss"]


def parse(text: str) -> Parsed:
    """Check a code's shape and header. Raises CodeError before any network request is made."""
    code = extract(text)
    if len(code.encode("ascii", "ignore")) > MAX_CODE_BYTES:
        raise CodeError("The code is larger than 4 KB.")
    parts = code.split(".")
    if len(parts) != 3 or not parts[0] or not parts[1]:
        raise CodeError("This is not a signed code (it needs three parts separated by dots).")
    header = _json_object(b64d(parts[0]), "header")
    if header.get("alg") != "EdDSA":
        raise CodeError(f"The code uses alg {str(header.get('alg'))[:20]!r}; only EdDSA is accepted.", refused=True)
    for name in REFUSED_HEADERS:
        if name in header:
            raise CodeError(f"The code carries a {name!r} header; keys are never taken from a code.", refused=True)
    if header.get("typ", TYP) != TYP:
        raise CodeError("The code is not a OfferSeal hiring document.", refused=True)
    if not isinstance(header.get("kid"), str) or not 0 < len(header["kid"]) <= 64:
        raise CodeError("The code does not name its key (kid).")
    claims = _json_object(b64d(parts[1]), "signed details")
    iss = claims.get("iss")
    domain = plain_domain(iss) if isinstance(iss, str) else None
    if domain is None or domain != iss:
        raise CodeError("The issuer (iss) must be a plain domain name, not a URL, an IP address or localhost.")
    for name in CLAIM_FIELDS:
        if name in claims and (not isinstance(claims[name], str) or len(claims[name]) > 300):
            raise CodeError(f"The signed field {name!r} is not valid.")
    for name in ("iat", "pdf_bytes", "exp"):
        v = claims.get(name)
        # iat and exp are seconds since the epoch: cap them below where datetime.fromtimestamp overflows, so a
        # letter signed with an absurd date is refused cleanly instead of raising deep in verification.
        bad_time = name in ("iat", "exp") and isinstance(v, int) and v > 4102444800  # 2100-01-01 UTC
        if name in claims and (not isinstance(v, int) or isinstance(v, bool) or v < 0 or bad_time):
            raise CodeError(f"The signed field {name!r} is not valid.")
    if "exp" in claims and isinstance(claims.get("iat"), int) and claims["exp"] <= claims["iat"]:
        raise CodeError("The signed end date (exp) is before the letter was signed.")
    if ("pdf_sha256" in claims) != ("pdf_bytes" in claims) or len(claims.get("pdf_sha256", "x" * 43)) != 43:
        raise CodeError("The signed file fingerprint is not valid.")
    if len(b64d(parts[2])) != 64:
        raise CodeError("The signature is not an Ed25519 signature.", refused=True)
    return Parsed(code=code, header=header, claims=claims)
