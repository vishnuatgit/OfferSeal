"""Writes the signed-letter fixtures in eval/proof/. Run: python -m eval.make_fixtures

Synthetic. Every fixture signs only for reserved example domains (example.com, *.test), never a real
company. Keys are test-only and live in eval/proof/keys/. Output is deterministic (Ed25519 signatures
are deterministic and `iat` is fixed), so re-running changes nothing unless this file changes.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from offerseal.proof import jws, keys

ROOT = Path(__file__).parent / "proof"
KEYS = ROOT / "keys"
ISS = "example.com"
CLAIMS = {
    "iss": ISS,
    "jti": "EX-2026-0042",
    "iat": 1796083200,
    "doc": "offer",
    "name": "Rahul Verma",
    "role": "Data Analyst Intern",
    "start": "2027-02-01",
    "pay": "INR 30,000 per month",
}
LETTER = """Example Labs Private Limited
Ref: EX-2026-0042

Dear Rahul Verma,

We are pleased to offer you the role of Data Analyst Intern, starting on 1 February 2027.
Your stipend will be INR {pay} per month. This follows your interview on 12 December 2026.
For questions, write to hiring@example.com or call our hiring line on +91 90000 11111.
"""


def key(name: str):
    path = KEYS / f"test-only-{name}.pem"
    if not path.exists():
        KEYS.mkdir(parents=True, exist_ok=True)
        path.write_bytes(keys.to_pem(keys.new_key()))
    return keys.load_private(path.read_bytes())


def company(**overrides) -> dict:
    data = {
        "version": "0.1",
        "updated": "2026-12-01",
        "organisation": {
            "name": "Example Labs Private Limited (synthetic)",
            "careers_page": "https://example.com/careers",
        },
        "email_domains": ["example.com"],
        "phone_numbers": [
            {"number": "+91 90000 11111", "channels": ["call"]},
            {"number": "+91 90000 22222", "channels": ["call", "whatsapp"]},
        ],
        "agencies": [{"name": "Example Staffing", "domain": "examplestaffing.example"}],
        "job_portals": [],
        "never_charges_candidates": True,
        "keys": [
            keys.jwk_entry(key("active"), "2026-12", "active", "2026-12-01"),
            keys.jwk_entry(key("retired"), "2025-06", "retired", "2025-06-01"),
            keys.jwk_entry(key("revoked"), "2025-01", "revoked", "2025-01-01"),
        ],
    }
    data.update(overrides)
    return data


def raw(header: dict, claims: dict, signer=None) -> str:
    return jws.sign_raw(header, json.dumps(claims, separators=(",", ":")).encode(), signer or key("active"))


def tamper_payload(code: str, **changes) -> str:
    head, payload, sig = code.split(".")
    claims = json.loads(jws.b64d(payload))
    claims.update(changes)
    return ".".join([head, jws.b64e(json.dumps(claims, separators=(",", ":")).encode()), sig])


def cases() -> list[dict]:
    good = jws.sign(CLAIMS, key("active"), "2026-12")
    hp = {"alg": "EdDSA", "kid": "2026-12", "typ": jws.TYP}
    letter = LETTER.format(pay="30,000")
    return [
        dict(
            case="valid letter, code matches the text",
            code=good,
            letter=letter,
            expected={"signature": "passed", "claims_match": "passed", "official_channels": "passed"},
        ),
        dict(
            case="valid letter signed with a retired key",
            code=jws.sign(CLAIMS, key("retired"), "2025-06"),
            letter=letter,
            expected={"signature": "passed", "claims_match": "passed"},
        ),
        dict(
            case="listed WhatsApp number, email domain and agency",
            code=good,
            letter=letter + "You can also WhatsApp our hiring line on +91 90000 22222. Example Staffing "
            "(contact jobs@examplestaffing.example) is helping with scheduling.\n",
            expected={"signature": "passed", "official_channels": "passed"},
        ),
        dict(
            case="signed details edited: pay changed by one digit",
            code=tamper_payload(good, pay="INR 80,000 per month"),
            letter=LETTER.format(pay="80,000"),
            expected={"signature": "warning", "claims_match": "not_applicable"},
        ),
        dict(
            case="code signed with a key the company file does not list",
            code=jws.sign(CLAIMS, key("other"), "2027-01"),
            expected={"signature": "warning"},
        ),
        dict(
            case="kid exists but the signature was made by another key",
            code=jws.sign(CLAIMS, key("other"), "2026-12"),
            expected={"signature": "warning"},
        ),
        dict(
            case="valid code on a letter whose pay was edited",
            code=good,
            letter=LETTER.format(pay="45,000"),
            expected={"signature": "passed", "claims_match": "warning"},
        ),
        dict(
            case="real code copied onto a letter with another person's name",
            code=good,
            letter=letter.replace("Rahul Verma", "Sneha Iyer"),
            expected={"signature": "passed", "claims_match": "warning"},
        ),
        dict(
            case="key marked revoked",
            code=jws.sign(CLAIMS, key("revoked"), "2025-01"),
            expected={"signature": "unverified"},
        ),
        dict(case="no company file (404)", code=good, server={"status": 404}, expected={"signature": "unverified"}),
        dict(case="company file times out", code=good, server={"timeout": True}, expected={"signature": "unverified"}),
        dict(
            case="company file over 64 KB",
            code=good,
            server={"body_size": 70_000},
            expected={"signature": "unverified"},
        ),
        dict(
            case="company file is not valid JSON",
            code=good,
            server={"body": "<html>not json</html>"},
            expected={"signature": "unverified"},
        ),
        dict(
            case="company file redirects to another domain",
            code=good,
            server={"redirect": "https://evil.test/.well-known/hiring.json"},
            expected={"signature": "unverified"},
        ),
        dict(
            case="company file redirects to a private IP address",
            code=good,
            server={"redirect": "https://10.0.0.8/.well-known/hiring.json"},
            expected={"signature": "unverified"},
        ),
        dict(
            case="alg none",
            code=raw({"alg": "none", "kid": "2026-12"}, CLAIMS).rsplit(".", 1)[0] + ".",
            fetches=0,
            expected={"signature": "warning"},
        ),
        dict(case="alg HS256", code=raw({**hp, "alg": "HS256"}, CLAIMS), fetches=0, expected={"signature": "warning"}),
        dict(case="alg RS256", code=raw({**hp, "alg": "RS256"}, CLAIMS), fetches=0, expected={"signature": "warning"}),
        dict(
            case="jku header",
            code=raw({**hp, "jku": "https://evil.test/keys.json"}, CLAIMS),
            fetches=0,
            expected={"signature": "warning"},
        ),
        dict(
            case="jwk header",
            code=raw({**hp, "jwk": keys.jwk_entry(key("other"), "x")}, CLAIMS, key("other")),
            fetches=0,
            expected={"signature": "warning"},
        ),
        dict(
            case="x5u header",
            code=raw({**hp, "x5u": "https://evil.test/c.pem"}, CLAIMS),
            fetches=0,
            expected={"signature": "warning"},
        ),
        dict(
            case="iss is an IP address",
            code=raw(hp, {**CLAIMS, "iss": "203.0.113.7"}),
            fetches=0,
            expected={"signature": "unverified"},
        ),
        dict(
            case="iss is localhost",
            code=raw(hp, {**CLAIMS, "iss": "localhost"}),
            fetches=0,
            expected={"signature": "unverified"},
        ),
        dict(
            case="iss is a URL",
            code=raw(hp, {**CLAIMS, "iss": "https://example.com/x"}),
            fetches=0,
            expected={"signature": "unverified"},
        ),
        dict(
            case="code over 4 KB",
            code=raw(hp, {**CLAIMS, "role": "x" * 290, "pad": "y" * 3500}),
            fetches=0,
            expected={"signature": "unverified"},
        ),
        dict(
            case="WhatsApp number the company does not list",
            code=good,
            letter=letter + "Send your documents on WhatsApp to +91 90000 00077.\n",
            expected={"signature": "passed", "official_channels": "warning"},
        ),
        dict(
            case="fee asked although the file says never_charges_candidates",
            code=good,
            letter=letter + "A refundable registration fee of Rs. 1,500 must be paid before joining.\n",
            expected={"signature": "passed", "official_channels": "warning", "fee_request": "warning"},
        ),
        dict(
            case="valid code from a look-alike domain (examp1e.test); the domain checks arrive in phase two",
            code=jws.sign({**CLAIMS, "iss": "examp1e.test"}, key("other"), "2026-12"),
            hiring=company(keys=[keys.jwk_entry(key("other"), "2026-12")]),
            expected={"signature": "passed"},
        ),
    ]


def main() -> None:
    for old in ROOT.glob("proof-*"):
        shutil.rmtree(old)
    for n, c in enumerate(cases(), 1):
        d = ROOT / f"proof-{n:03d}"
        d.mkdir(parents=True)
        (d / "code.txt").write_text(c["code"] + "\n", encoding="utf-8")
        if c.get("letter"):
            (d / "letter.txt").write_text(c["letter"], encoding="utf-8")
        if c.get("server", {}).get("status") != 404:
            (d / "hiring.json").write_text(json.dumps(c.get("hiring") or company(), indent=2) + "\n", encoding="utf-8")
        meta = {"id": d.name, "case": c["case"], "synthetic": True, "expected": c["expected"]}
        if "server" in c:
            meta["server"] = c["server"]
        if "fetches" in c:
            meta["fetches"] = c["fetches"]
        (d / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {n} fixtures to {ROOT}")


if __name__ == "__main__":
    main()
