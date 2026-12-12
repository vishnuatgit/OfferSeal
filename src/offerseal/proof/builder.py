"""Builds a hiring.json from the plain fields of the companies form. Pure: no network, no files.

The form takes only the public key. A pasted private key is refused with advice to replace it, because
by the time it reaches the server it has already left the company's computer.
"""

from __future__ import annotations

import json
import re
from datetime import date

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import ValidationError

from offerseal.proof.company import HiringFile
from offerseal.proof.domains import plain_domain
from offerseal.proof.jws import CodeError, b64d, b64e

MAX_LINES = 50
_X = re.compile(r"^[A-Za-z0-9_-]{43}$")
_KID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_CHANNELS = ("call", "whatsapp", "sms")
PRIVATE_KEY_ADVICE = (
    "That is a private key. Never paste it anywhere, including here. OfferSeal did not keep it, but it has "
    "left your computer, so treat it as exposed: make a new key with 'offerseal keys new', delete this one, "
    "and paste only the public part that command prints."
)


class BuildError(ValueError):
    """A plain message about one field, safe to show next to the form."""


def looks_private(text: str) -> bool:
    """A PEM private key, or a JWK with its private part ("d")."""
    if re.search(r"PRIVATE\s+KEY", text, re.IGNORECASE):
        return True
    try:
        obj = json.loads(text)
    except ValueError:
        return bool(re.search(r'"d"\s*:', text))
    items = obj if isinstance(obj, list) else obj.get("keys", [obj]) if isinstance(obj, dict) else []
    return any(isinstance(k, dict) and "d" in k for k in items)


def public_key(text: str, kid: str, start: str) -> dict:
    """The key entry from what `offerseal keys new` printed, a public key PEM, or the bare `x` value."""
    text = text.strip()
    if not text:
        raise BuildError("Paste your public key: the lines 'offerseal keys new' printed.")
    if looks_private(text):
        raise BuildError(PRIVATE_KEY_ADVICE)
    x = None
    if text.startswith("{"):
        try:
            obj = json.loads(text)
        except ValueError:
            raise BuildError(
                "The public key isn't valid JSON. Paste all the lines 'offerseal keys new' printed."
            ) from None
        if not isinstance(obj, dict) or not isinstance(obj.get("x"), str):
            raise BuildError("The public key has no 'x' value. Paste the lines 'offerseal keys new' printed.")
        if obj.get("kty", "OKP") != "OKP" or obj.get("crv", "Ed25519") != "Ed25519":
            raise BuildError("Only Ed25519 keys are accepted. Make one with 'offerseal keys new'.")
        x = obj["x"]
        kid = kid or str(obj.get("kid") or "")
    elif "BEGIN PUBLIC KEY" in text:
        try:
            key = load_pem_public_key(text.encode())
        except ValueError:
            raise BuildError("The public key PEM could not be read.") from None
        if not isinstance(key, Ed25519PublicKey):
            raise BuildError("Only Ed25519 keys are accepted. Make one with 'offerseal keys new'.")
        x = b64e(key.public_bytes_raw())
    elif _X.fullmatch(text):
        x = text
    if not x or not _X.fullmatch(x):
        raise BuildError("That doesn't look like a public key. Paste the lines 'offerseal keys new' printed.")
    try:
        Ed25519PublicKey.from_public_bytes(b64d(x))
    except (CodeError, ValueError):
        raise BuildError("The public key is not a valid Ed25519 key.") from None
    kid = kid.strip() or start[:7]
    if not _KID.fullmatch(kid):
        raise BuildError("The key name (kid) may use only letters, digits, dots, dashes and underscores.")
    return {"kid": kid, "kty": "OKP", "crv": "Ed25519", "x": x, "status": "active", "from": start}


def _lines(text: str, what: str) -> list[str]:
    items = [line.strip() for line in re.split(r"[\r\n]+", text or "") if line.strip()]
    if len(items) > MAX_LINES:
        raise BuildError(f"Too many {what}: at most {MAX_LINES}.")
    return items


def _domain(value: str, what: str) -> str:
    domain = plain_domain(value.strip().split("//")[-1].split("/")[0].rsplit("@", 1)[-1].removeprefix("www."))
    if not domain:
        raise BuildError(f"{value[:80]!r} is not a domain name ({what}). Write it like example.com.")
    return domain


def site(value: str) -> str:
    """The company's website as a plain domain, from "example.com" or "https://example.com/"."""
    return _domain(value, "your website")


def _url(value: str, what: str) -> str:
    url = value.strip()
    if not url.startswith("https://") or not plain_domain(url[8:].split("/")[0]) or len(url) > 500:
        raise BuildError(f"{url[:80]!r} is not a web address ({what}). Write it like https://example.com/careers.")
    return url


def phones(text: str) -> list[dict]:
    """One number per line, with its channels in words: "+91 90000 00000 (call, WhatsApp)"."""
    out = []
    for line in _lines(text, "phone numbers"):
        number = line.split("(")[0].strip()
        if not re.fullmatch(r"\+?[\d\s().-]{8,24}", number) or sum(c.isdigit() for c in number) < 8:
            raise BuildError(f"{line[:80]!r} is not a phone number. Write it like +91 90000 00000 (call, WhatsApp).")
        words = line.lower()
        channels = [c for c in _CHANNELS if c in words] or ["call"]
        out.append({"number": number, "channels": channels})
    return out


def agencies(text: str) -> list[dict]:
    """One agency per line: "Name, domain" (the domain is optional)."""
    out = []
    for line in _lines(text, "agencies"):
        name, _, domain = line.rpartition(",") if "," in line else (line, "", "")
        name = name.strip()
        if not name or len(name) > 200:
            raise BuildError(
                f"{line[:80]!r} needs an agency name. Write it like Example Staffing, examplestaffing.com."
            )
        out.append({"name": name, **({"domain": _domain(domain.strip(), "agency")} if domain.strip() else {})})
    return out


def _with_role(entry: dict, form: dict[str, str]) -> dict:
    """Who holds the key and what it may sign. Both boxes ticked (the default) means any kind of document."""
    holder = (form.get("holder") or "").strip()
    if len(holder) > 100:
        raise BuildError("Keep 'who holds this key' to 100 characters.")
    if holder:
        entry["holder"] = holder
    if form.get("roles"):  # the form's role boxes were shown
        docs = [d for d in ("offer", "interview", "certificate") if form.get(f"may_{d}")]
        if not docs:
            raise BuildError("Tick at least one kind of letter this key may sign.")
        if len(docs) < 3:
            entry["docs"] = docs
    return entry


def build(form: dict[str, str], today: date | None = None) -> dict:
    """The hiring.json for the form's fields, already checked against the format."""
    for value in form.values():
        if isinstance(value, str) and looks_private(value):
            raise BuildError(PRIVATE_KEY_ADVICE)
    start = (today or date.today()).isoformat()
    name = (form.get("name") or "").strip()
    if not name or len(name) > 200:
        raise BuildError("Enter your company's name as it appears on offer letters.")
    domain = site(form.get("domain") or "")
    organisation = {"name": name}
    cin = (form.get("cin") or "").strip().upper()
    if cin:
        if not re.fullmatch(r"[A-Z0-9]{21}", cin):
            raise BuildError("A CIN has 21 letters and digits, like U72900KA2020PTC123456. Leave it empty if unsure.")
        organisation["cin"] = cin
    if (form.get("careers") or "").strip():
        organisation["careers_page"] = _url(form["careers"], "careers page")
    emails = [
        _domain(d, "email domains") for d in _lines((form.get("emails") or "").replace(",", "\n"), "email domains")
    ]
    data = {
        "version": "0.1",
        "updated": start,
        "organisation": organisation,
        "email_domains": list(dict.fromkeys(emails or [domain])),
        "phone_numbers": phones(form.get("phones") or ""),
        "agencies": agencies(form.get("agencies") or ""),
        "job_portals": [_url(u, "job portal page") for u in _lines(form.get("portals") or "", "job portal pages")],
        "never_charges_candidates": bool(form.get("never_charges")),
        "keys": [_with_role(public_key(form.get("key") or "", (form.get("kid") or "").strip(), start), form)],
    }
    withdrawn = list(dict.fromkeys(_lines(form.get("withdrawn") or "", "withdrawn letters")))
    if any(len(x) > 64 or not re.fullmatch(r"[\w.-]+", x) for x in withdrawn):
        raise BuildError("A withdrawn letter ID is not valid: use the letter ID shown when it was sealed.")
    if withdrawn:
        data["withdrawn_letters"] = withdrawn
    try:
        HiringFile.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise BuildError(
            f"Something in the form doesn't fit the format ({'.'.join(map(str, first['loc']))})."
        ) from None
    return data


def to_json(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def badge_html(base: str) -> str:
    """A badge for a company's own careers page. It carries its picture with it, so it loads nothing from OfferSeal,
    and it only invites a check: anyone can paste a badge, so it must never look like a result."""
    return (
        f'<a href="{base}v" rel="noopener" style="display:inline-flex;align-items:center;gap:8px;padding:9px 14px;'
        "border:1px solid #b9c4da;border-radius:10px;background:#fff;color:#12203f;font:600 14px/1.2 system-ui,"
        'sans-serif;text-decoration:none"><svg width="18" height="18" viewBox="0 0 20 20" fill="none" '
        'stroke="#1746d1" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M10 2.5l6.2 2.3v4.7c0 4-2.7 6.8-6.2 8-3.5-1.2-6.2-4-6.2-8V4.8z"/><path d="M7.2 10l2 2 3.8-4"/>'
        "</svg>Check our offer letters with OfferSeal</a>"
    )
