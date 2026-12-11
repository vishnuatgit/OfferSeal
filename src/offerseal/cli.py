"""offerseal keys new | init | sign | verify | check"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import date
from pathlib import Path

from offerseal import __version__, engine
from offerseal.proof import jws, keys, qr
from offerseal.proof.company import HiringFile, OnlineCompanyFiles, StaticCompanyFiles, parse_file
from offerseal.proof.domains import plain_domain
from offerseal.report import Document, Report

DEFAULT_VERIFIER = "https://offerseal.onrender.com"
MARK = {"warning": "!", "passed": "ok", "not_applicable": "-", "unverified": "?"}


def _fail(message: str) -> int:
    print(f"offerseal: {message}", file=sys.stderr)
    return 2


def format_report(report: Report) -> str:
    lines = [report.proof.text, report.warnings.text, ""]
    if report.signed:
        s = report.signed
        lines += [f"  Signed by  {s.iss}  (key {s.kid}, {s.key_status or 'unknown status'})"]
        for label, value in (("Name", s.name), ("Role", s.role), ("Start", s.start), ("Pay", s.pay)):
            if value:
                lines.append(f"  {label:<10} {value}")
        lines.append("")
    for c in report.checks:
        sev = f" [{c.severity}]" if c.severity else ""
        lines.append(f"[{MARK[c.status]:>2}] {c.id}{sev}: {c.reason or c.title}")
        for ev in c.evidence:
            lines.append(f"       “{ev.quote}”" + (f"  ({ev.note})" if ev.note else ""))
    lines += ["", "Next steps:"] + [f"  - {s}" for s in report.next_steps] + ["", report.disclaimer]
    return "\n".join(lines)


def _exit_code(report: Report) -> int:
    if report.proof.kind == "mismatch" or report.warnings.kind == "serious":
        return 1
    return 2 if report.proof.kind == "unverified" else 0


def _lookups(a):
    """Domain age and website checks go online, so they are off unless --online is given."""
    if not getattr(a, "online", False):
        return None
    from offerseal.lookups import OnlineLookups

    return OnlineLookups()


def _files(key_file: str | None):
    if not key_file:
        return OnlineCompanyFiles()
    file = parse_file(Path(key_file).read_bytes())
    return _AnyDomain(file)


class _AnyDomain(StaticCompanyFiles):
    """Offline: the given company file stands in for whichever domain the code names."""

    def __init__(self, file: HiringFile):
        super().__init__({})
        self.file = file

    def get(self, domain: str) -> HiringFile:
        return self.file


def cmd_keys_new(a) -> int:
    out = Path(a.out)
    if out.exists():
        return _fail(f"{out} already exists; refusing to overwrite a key")
    key = keys.new_key()
    keys.save_private(key, out)
    print(json.dumps(keys.jwk_entry(key, a.kid, start=date.today().isoformat()), indent=2))
    print(f"\nPrivate key written to {out}. Keep it off shared drives and out of git.", file=sys.stderr)
    return 0


def end_of_day(day: str) -> int:
    """The last second of a YYYY-MM-DD day in India, as Unix time: an offer "open until" that day."""
    from datetime import datetime, timedelta, timezone

    d = date.fromisoformat(day)
    return int(
        datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=timezone(timedelta(hours=5, minutes=30))).timestamp()
    )


def cmd_keys_rotate(a) -> int:
    """Make a new key, retire the active ones (letters they signed stay valid) and update hiring.json."""
    path, out = Path(a.hiring), Path(a.out)
    if out.exists():
        return _fail(f"{out} already exists; refusing to overwrite a key")
    data = json.loads(path.read_text(encoding="utf-8"))
    HiringFile.model_validate(data)
    current = data.setdefault("keys", [])
    if any(k.get("kid") == a.kid for k in current):
        return _fail(f"hiring.json already has a key named {a.kid!r}; choose another --kid")
    today = date.today().isoformat()
    retired = []
    for entry in current:
        if entry.get("status", "active") == "active":
            entry["status"], entry["until"] = "retired", today
            retired.append(entry["kid"])
    key = keys.new_key()
    current.append(keys.jwk_entry(key, a.kid, start=today))
    data["updated"] = today
    HiringFile.model_validate(data)
    keys.save_private(key, out)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    old = ", ".join(retired) or "none"
    print(f"New key {a.kid!r} written to {out} and added to {path}. Retired: {old}.")
    print(
        f"Publish the updated {path}, then sign with --key {out} --kid {a.kid}. Letters signed with the retired "
        'keys stay valid. If a key leaked, set its status to "revoked" instead.',
        file=sys.stderr,
    )
    return 0


def _role(entry: dict, a) -> dict:
    if a.holder:
        entry["holder"] = a.holder
    if a.may_sign and set(a.may_sign) != {"offer", "interview", "certificate"}:
        entry["docs"] = list(dict.fromkeys(a.may_sign))
    return entry


def cmd_init(a) -> int:
    domain = plain_domain(a.domain)
    if not domain:
        return _fail("--domain must be a plain domain name such as example.com")
    key = keys.load_private(Path(a.key).read_bytes())
    phones = []
    for p in a.phone or []:
        number, _, channels = p.partition(":")
        phones.append({"number": number, "channels": channels.split(",") if channels else ["call"]})
    agencies = []
    for item in a.agency or []:
        name, _, adomain = item.partition("=")
        agencies.append({"name": name, **({"domain": adomain} if adomain else {})})
    data = {
        "version": "0.1",
        "updated": date.today().isoformat(),
        "organisation": {"name": a.name, **({"careers_page": a.careers} if a.careers else {})},
        "email_domains": a.email_domain or [domain],
        "phone_numbers": phones,
        "agencies": agencies,
        "job_portals": a.portal or [],
        "never_charges_candidates": not a.charges_fee,
        "keys": [_role(keys.jwk_entry(key, a.kid, start=date.today().isoformat()), a)],
    }
    HiringFile.model_validate(data)
    Path(a.out).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {a.out}. Publish it at https://{domain}/.well-known/hiring.json")
    return 0


def cmd_sign(a) -> int:
    iss = plain_domain(a.iss)
    if not iss:
        return _fail("--iss must be a plain domain name such as example.com")
    try:
        date.fromisoformat(a.start)
    except ValueError:
        return _fail("--start must be a date as YYYY-MM-DD")
    now = int(time.time())
    exp = None
    if a.open_until:
        try:
            exp = end_of_day(a.open_until)
        except ValueError:
            return _fail("--open-until must be a date as YYYY-MM-DD")
        if exp <= now:
            return _fail("--open-until has already passed; pick a later day")
    key = keys.load_private(Path(a.key).read_bytes())
    claims = {
        "iss": iss,
        "jti": a.jti or uuid.uuid4().hex[:16],
        "iat": now,
        "doc": a.doc,
        "name": a.name,
        "role": a.role,
        "start": a.start,
        "pay": a.pay,
        "exp": exp,
    }
    claims = {k: v for k, v in claims.items() if v is not None}
    code = jws.sign(claims, key, a.kid)
    if len(code) > jws.MAX_CODE_BYTES:
        return _fail("the signed code is over 4 KB; shorten the details")
    link = qr.verify_link(a.verifier, code)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "code.txt").write_text(code + "\n", encoding="utf-8")
    (out / "link.txt").write_text(link + "\n", encoding="utf-8")
    (out / "qr.png").write_bytes(qr.png(link, scale=6))
    (out / "qr.svg").write_bytes(qr.svg(link))
    print(link)
    print(f"\nWrote code.txt, link.txt, qr.png and qr.svg to {out}/ ({len(link)} characters).", file=sys.stderr)
    return 0


def _read_arg(value: str) -> str:
    if value.startswith("@"):
        return Path(value[1:]).read_text(encoding="utf-8")
    if value == "-":
        return sys.stdin.read()
    return value


def cmd_verify(a) -> int:
    letter = Path(a.letter).read_text(encoding="utf-8") if a.letter else ""
    doc = Document(text=letter, code=_read_arg(a.code), source="code")
    report = engine.run(doc, _files(a.key_file), lookups=_lookups(a))
    print(report.model_dump_json(indent=2) if a.json else format_report(report))
    return _exit_code(report)


def cmd_check(a) -> int:
    from offerseal.api import read_document

    data = sys.stdin.buffer.read() if a.file == "-" else Path(a.file).read_bytes()
    doc = read_document(data, "" if a.file == "-" else a.file, a.company)
    for note in [] if a.json else doc.notes:
        print(f"Note: {note}", file=sys.stderr)
    report = engine.run(doc, _files(a.key_file), lookups=_lookups(a))
    print(report.model_dump_json(indent=2) if a.json else format_report(report))
    return _exit_code(report)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="offerseal", description="Sign and verify offer letters; check offers.")
    p.add_argument("--version", action="version", version=f"offerseal {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    k = sub.add_parser("keys", help="make a signing key").add_subparsers(dest="keys_command", required=True)
    kn = k.add_parser("new", help="make a new Ed25519 key")
    kn.add_argument("--out", default="offerseal-key.pem")
    kn.add_argument("--kid", default=date.today().strftime("%Y-%m"))
    kr = k.add_parser("rotate", help="make a new key, retire the active one and update hiring.json")
    kr.add_argument("--hiring", default="hiring.json", help="the hiring.json to update")
    kr.add_argument("--out", required=True, help="where to write the new private key")
    kr.add_argument("--kid", default=date.today().strftime("%Y-%m-%d"), help="the new key's name (default: today)")
    kr.set_defaults(fn=cmd_keys_rotate)
    kn.set_defaults(fn=cmd_keys_new)

    i = sub.add_parser("init", help="write a hiring.json company file")
    i.add_argument("--domain", required=True)
    i.add_argument("--name", required=True, help="the organisation's legal name")
    i.add_argument("--key", required=True, help="the private key file from `keys new`")
    i.add_argument("--holder", help="who holds this key, shown to candidates (e.g. 'HR team' or an agency's name)")
    i.add_argument(
        "--may-sign", nargs="+", choices=["offer", "interview", "certificate"], help="limit the key to these documents"
    )
    i.add_argument("--kid", default=date.today().strftime("%Y-%m"))
    i.add_argument("--email-domain", action="append", help="repeat for each hiring email domain")
    i.add_argument("--phone", action="append", help="NUMBER or NUMBER:call,whatsapp; repeatable")
    i.add_argument("--agency", action="append", help="'Name' or 'Name=domain'; repeatable")
    i.add_argument("--portal", action="append", help="an official job-portal page URL; repeatable")
    i.add_argument("--careers", help="the careers page URL")
    i.add_argument("--charges-fee", action="store_true", help="omit the 'never charges candidates' promise")
    i.add_argument("--out", default="hiring.json")
    i.set_defaults(fn=cmd_init)

    s = sub.add_parser("sign", help="sign an offer letter's details; writes the code and QR codes")
    s.add_argument("--key", required=True)
    s.add_argument("--kid", required=True)
    s.add_argument("--iss", required=True, help="your domain, where hiring.json is published")
    s.add_argument(
        "--doc", choices=["offer", "interview", "certificate"], default="offer", help="what is signed (default: offer)"
    )
    s.add_argument("--name", required=True)
    s.add_argument("--role", required=True)
    s.add_argument("--start", required=True, help="YYYY-MM-DD")
    s.add_argument("--pay", help="as printed on the letter, e.g. 'INR 6,00,000 per annum'")
    s.add_argument("--jti", help="the letter's own ID (default: random)")
    s.add_argument("--open-until", help="YYYY-MM-DD: after this day (India time) the offer shows as ended")
    s.add_argument("--verifier", default=DEFAULT_VERIFIER)
    s.add_argument("--out-dir", default="signed")
    s.set_defaults(fn=cmd_sign)

    v = sub.add_parser("verify", help="verify a signed code or verify link")
    v.add_argument("code", help="the code or link; @file to read it from a file; - for stdin")
    v.add_argument("--letter", help="the letter's text, to compare with the signed details")
    v.add_argument("--key-file", help="a hiring.json to verify against offline")
    v.add_argument("--online", action="store_true", help="also look up domain ages and the company website")
    v.add_argument("--json", action="store_true")
    v.set_defaults(fn=cmd_verify)

    c = sub.add_parser("check", help="check an offer for warning signs: text, PDF, image or .eml file")
    c.add_argument("file", help="a text, PDF, image (OCR needs Tesseract) or .eml file; - for stdin")
    c.add_argument("--company", help="the company's website, to compare against its hiring.json")
    c.add_argument("--key-file", help="a hiring.json to use offline")
    c.add_argument("--online", action="store_true", help="also look up domain ages and the company website")
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_check)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
