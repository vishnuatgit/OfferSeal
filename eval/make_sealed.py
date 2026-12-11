"""Make the saved sealed letter: eval/proof/sealed-letter/letter.pdf, a synthetic letter sealed with the test-only
key and stamped by this version of OfferSeal. Run once: python -m eval.make_sealed

Do not run it again to make a failing test pass. tests/test_backend_audit.py checks that this saved file still
verifies. If it stops verifying after a library update (pypdf, segno), every letter companies have already sealed
would stop verifying too: fix the code, not the file."""

from __future__ import annotations

import json
from pathlib import Path

from offerseal.proof import jws, keys, stamp
from offerseal.web.demo import CLAIMS
from tests.test_launch_fixes import text_pdf

HERE = Path(__file__).parent / "proof"
FOLDER = HERE / "sealed-letter"
ISS, KID = "example.com", "2026-12"


def main() -> None:
    key = keys.load_private((HERE / "keys" / "test-only-active.pem").read_bytes())
    original = text_pdf()
    claims = {"iss": ISS, **CLAIMS, "jti": "SEALED-0001", "pdf_sha256": stamp.fingerprint(original)}
    claims["pdf_bytes"] = len(original)
    link = f"https://offerseal.example/v#{jws.sign(claims, key, KID)}"
    FOLDER.mkdir(exist_ok=True)
    (FOLDER / "letter.pdf").write_bytes(stamp.stamp(original, link))
    meta = {
        "case": "a letter sealed and stamped on 11 Dec 2026, which must keep verifying",
        "synthetic": True,
        "company_file": "../proof-001/hiring.json",
        "made_with": {"offerseal": "0.1.0", "pypdf": _version("pypdf"), "segno": _version("segno")},
    }
    (FOLDER / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(FOLDER / "letter.pdf")


def _version(name: str) -> str:
    from importlib.metadata import version

    return version(name)


if __name__ == "__main__":
    main()
