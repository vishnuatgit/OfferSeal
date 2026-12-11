"""Look over a company's hiring.json the way a candidate's check will use it, and say what could be better."""

from __future__ import annotations

from datetime import date

from offerseal.proof.company import HiringFile
from offerseal.proof.jws import CodeError

KINDS = {"offer": "offer letters", "interview": "interview invitations", "certificate": "certificates"}


def keys(file: HiringFile) -> list[dict]:
    rows = []
    for k in file.keys:
        try:
            k.public_key()
            ok = True
        except (CodeError, ValueError):
            ok = False
        rows.append(
            {
                "kid": k.kid,
                "status": k.status,
                "holder": k.holder,
                "signs": ", ".join(KINDS[d] for d in k.docs) if k.docs else "any letter",
                "dates": " to ".join(d for d in (k.from_, k.until) if d) or None,
                "ok": ok,
            }
        )
    return rows


def advice(file: HiringFile, today: date | None = None) -> list[str]:
    today = today or date.today()
    notes = []
    active = [k for k in file.keys if k.status == "active"]
    if not file.keys:
        notes.append(
            "There are no signing keys, so no letter can be proven to be yours. Add one on the companies page."
        )
    elif not active:
        notes.append("Every key is retired or revoked, so new letters can't be checked. Add an active key.")
    if any(row["ok"] is False for row in keys(file)):
        notes.append("A key's public value (x) isn't a valid Ed25519 key. Copy it again from the sign page.")
    if not file.email_domains:
        notes.append("No email domains are listed, so candidates can't tell your recruiters' emails from fakes.")
    if not file.never_charges_candidates:
        notes.append(
            '"never_charges_candidates" isn\'t true. If you never charge candidates, say so: it is the clearest '
            "sign against fee scams."
        )
    if not file.organisation.careers_page:
        notes.append("No careers page is listed. Add it so candidates know where your real openings are.")
    if file.updated:
        try:
            if (today - date.fromisoformat(file.updated)).days > 365:
                notes.append(f"The file was last updated on {file.updated}, over a year ago. Check it is still right.")
        except ValueError:
            notes.append(f'"updated" should be a date like 2026-12-11, not {file.updated!r}.')
    return notes
