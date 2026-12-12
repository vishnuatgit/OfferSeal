"""The proof checks: the signature, the signed details against the letter, and official channels."""

from __future__ import annotations

import re
from datetime import date

from offerseal.checks import Context, quote, register, result
from offerseal.checks.signs import contact_emails, contact_phones, fee_evidence
from offerseal.data import load
from offerseal.proof.domains import site, within
from offerseal.proof.jws import CODE_IN_TEXT
from offerseal.report import CheckResult, Evidence, Severity, Status
from offerseal.text import digits, fold, has_words, host_of, links, phone_key, sentence_at

MONTHS = "january february march april may june july august september october november december".split()  # noqa: SIM905


@register
def signature(ctx: Context) -> CheckResult:
    title = "Signature"
    if ctx.proof is None:
        return result("signature", title, Status.NOT_APPLICABLE, reason="No signed code was found.")
    p = ctx.proof
    if p.status == Status.WARNING and p.expired_on:
        return result(
            "signature",
            title,
            Status.WARNING,
            severity=Severity.CAUTION,
            reason=p.reason,
            why="The company gave this offer an end date when it sealed it, and that date has passed. That doesn't "
            "make the letter fake, but the offer may no longer stand.",
        )
    if p.status == Status.WARNING:
        if p.withdrawn:
            why = "The company has withdrawn this letter, so it is no longer a valid offer."
        elif p.revoked:
            why = (
                "The company has revoked the key that made this code, for example because it leaked, so the "
                "signature no longer proves who made it."
            )
        else:
            why = (
                "A signature that does not match means this code was not made by the company it names, or was "
                "changed after it was made."
            )
        return result("signature", title, Status.WARNING, severity=Severity.SERIOUS, reason=p.reason, why=why)
    if p.status == Status.PASSED and p.new_key:
        note = (
            f"{p.reason} The key is new: it was added on {p.new_key}. Companies add keys from time to time, but a "
            "key added in the last two weeks is also what someone who took over the company's website would add, "
            "so confirm this offer through contact details on the company's own website."
        )
        return result("signature", title, p.status, reason=p.reason, notes=[note])
    return result("signature", title, p.status, reason=p.reason)


def _date_found(iso: str, text: str) -> bool:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return fold(iso) in text
    month = MONTHS[d.month - 1]
    day = rf"0?{d.day}(?:st|nd|rd|th)?"
    patterns = [
        rf"\b{d.year}-{d.month:02d}-{d.day:02d}\b",
        rf"\b0?{d.day}\s?[/.-]\s?0?{d.month}\s?[/.-]\s?{d.year}\b",
        rf"\b{day}\s+(?:of\s+)?{month[:3]}[a-z]*\.?,?\s+{d.year}\b",
        rf"\b{month[:3]}[a-z]*\.?\s+{day},?\s+{d.year}\b",
    ]
    return any(re.search(p, text) for p in patterns)


def _pay_found(pay: str, text: str) -> bool:
    want = digits(pay)
    if not want:
        return fold(pay) in text
    return any(digits(m.group(0)) == want for m in re.finditer(r"\d[\d,. ]*\d|\d", text))


@register
def claims_match(ctx: Context) -> CheckResult:
    title = "Letter matches the signed details"
    p = ctx.proof
    if p is None or not p.claims:
        return result("claims_match", title, Status.NOT_APPLICABLE, reason="No signed details to compare.")
    if p.status == Status.WARNING:
        return result(
            "claims_match",
            title,
            Status.NOT_APPLICABLE,
            reason="The signature failed, so its details can't be trusted.",
        )
    if not p.claims.get("name") or not any(p.claims.get(f) for f in ("role", "start", "pay")):
        return result(
            "claims_match",
            title,
            Status.WARNING,
            severity=Severity.CAUTION,
            why="The code is signed, but it names too little to tie it to one letter: a code needs at least the "
            "candidate's name and a role, start date or pay. A code like this could be copied onto any letter.",
            evidence=[
                Evidence(
                    quote=", ".join(f"{k}: {v}" for k, v in p.claims.items() if k in ("name", "role", "start", "pay"))
                    or "no details",
                    note="all the details this code signs",
                )
            ],
        )
    letter = CODE_IN_TEXT.sub(" ", ctx.text)
    if len(letter.strip()) < 40:
        return result(
            "claims_match",
            title,
            Status.NOT_APPLICABLE,
            reason="Only the code was given. Paste the letter's text too, or compare the signed details "
            "with your letter yourself.",
        )
    text = fold(letter)
    labels = {"name": "Name", "role": "Role", "start": "Start date", "pay": "Pay"}
    missing: list[Evidence] = []
    matched: list[str] = []
    for field, label in labels.items():
        value = p.claims.get(field)
        if not value:
            continue
        if field == "start":
            ok = _date_found(value, text)
        elif field == "pay":
            ok = _pay_found(value, text)
        else:
            ok = has_words(value, text)
        if ok:
            matched.append(label)
        else:
            missing.append(Evidence(quote=f"{label}: {value}", note="signed, but not found in the letter"))
    if missing:
        return result(
            "claims_match",
            title,
            Status.WARNING,
            severity=Severity.SERIOUS,
            why="The letter's text differs from what the company signed. It was edited after signing, or the "
            "code was copied from someone else's letter.",
            evidence=missing,
            notes=[f"Matched: {', '.join(matched)}."] if matched else [],
        )
    return result("claims_match", title, Status.PASSED, notes=[f"Found in the letter: {', '.join(matched)}."])


@register
def sealed_file(ctx: Context) -> CheckResult:
    """A code that carries the letter's file fingerprint: is this PDF exactly the sealed file?"""
    title = "The PDF is the file the company sealed"
    p = ctx.proof
    if p is None or p.status != Status.PASSED or "pdf_sha256" not in p.claims:
        return result("sealed_file", title, Status.NOT_APPLICABLE, reason="The code doesn't seal a PDF file.")
    pdf = ctx.doc.file
    code = ctx.doc.code or ""
    link = next((x for x in ctx.doc.links if code and x.endswith("#" + code)), "")
    if pdf is None or not link:
        return result(
            "sealed_file",
            title,
            Status.UNVERIFIED,
            reason="The company sealed the letter's PDF too. Upload that PDF itself, not a photo or the text, to "
            "check that every word of it is what the company sealed.",
        )
    from offerseal.proof.stamp import SealTimeout, sealed

    try:
        match = sealed(pdf, link, p.claims["pdf_sha256"], p.claims["pdf_bytes"])
    except SealTimeout:
        return result(
            "sealed_file",
            title,
            Status.UNVERIFIED,
            reason="This PDF is large and couldn't be checked against the sealed file in time. Try the original "
            "file the company sent, or ask the company for it.",
        )
    if match:
        return result(
            "sealed_file",
            title,
            Status.PASSED,
            notes=["Every page and every word of this PDF is exactly what the company sealed."],
        )
    return result(
        "sealed_file",
        title,
        Status.UNVERIFIED,
        reason="This PDF isn't byte for byte the file the company sealed. Saving it again or printing it to PDF "
        "changes the file too, so this alone doesn't mean it was edited. If anything in it looks different from "
        "what you were told, ask the company for the original file.",
    )


def _file_date(f) -> str:
    """When the company last updated its file, so a stale file isn't mistaken for a fake recruiter."""
    if f.updated:
        return f"The file was last updated on {f.updated}; a newer recruiter or number may not be in it yet."
    return "The file doesn't say when it was last updated, so a newer recruiter or number may not be in it yet."


def _no_file(ctx: Context, title: str, status: Status, reason: str) -> CheckResult:
    """No company file to compare with: an email address can still be compared with the company's own domain."""
    domain = ctx.company_domain or ""
    free = load("free_mail")
    others, own = [], []
    for c in ctx.doc.contacts:
        if c.kind != "email" or "@" not in c.value:
            continue
        host = c.value.rsplit("@", 1)[-1].lower()
        if within(host, [domain]):
            own.append(f"{c.value} is on {domain} itself, a good sign, though not proof.")
        elif host not in free:  # free mail has its own check
            others.append(Evidence(quote=c.value, note=f"this address is on {host}, not on {domain}"))
    if others:
        return result(
            "official_channels",
            title,
            Status.WARNING,
            severity=Severity.CAUTION,
            reason=reason,
            why="Company recruiters normally write from the company's own domain. A different domain can be a "
            "recruitment agency, or someone pretending to be the company. Ask the company whether it works with them.",
            evidence=others,
        )
    return result("official_channels", title, status, reason=reason, notes=own)


@register
def official_channels(ctx: Context) -> CheckResult:
    title = "Official hiring channels"
    if not ctx.company_domain:
        return result(
            "official_channels",
            title,
            Status.NOT_APPLICABLE,
            reason="No company website was given, so there is no company file to compare with.",
        )
    if ctx.company is None:
        err = ctx.company_error
        if err is not None and err.missing:
            reason = f"{ctx.company_domain} does not publish a hiring.json file yet, so its official contacts can't be "
            reason += "checked."
            return _no_file(ctx, title, Status.NOT_APPLICABLE, reason)
        reason = err.reason if err else "unknown error"
        return _no_file(ctx, title, Status.UNVERIFIED, f"The company file could not be read: {reason}.")
    f = ctx.company
    org_domains = [d.lower() for d in f.email_domains] + [ctx.company_domain]
    agency_domains = [a.domain.lower() for a in f.agencies if a.domain]
    site_domains = org_domains + agency_domains + [host_of(u) for u in f.job_portals]
    if f.organisation.careers_page:
        site_domains.append(host_of(f.organisation.careers_page))
    phones = {phone_key(p.number): p for p in f.phone_numbers}
    serious: list[Evidence] = []
    caution: list[Evidence] = []
    ok: list[str] = []

    def email_ok(domain: str) -> bool:
        return within(domain, org_domains + agency_domains)

    def phone_check(number: str, whatsapp: bool) -> str | None:
        entry = phones.get(phone_key(number))
        if entry is None:
            return f"{number} is not listed in {f.organisation.name}'s hiring file"
        if whatsapp and "whatsapp" not in entry.channels:
            return f"{number} is listed for {', '.join(entry.channels)} only, not WhatsApp"
        return None

    text = ctx.text
    for m in contact_emails(text):
        if email_ok(m.group(1)):
            ok.append(f"{m.group(0)} is on a listed domain.")
        else:
            serious.append(quote(text, m.start(), m.end(), f"{m.group(1)} is not listed in the company's hiring file"))
    for m in contact_phones(text):
        s, e = sentence_at(text, m.start())
        problem = phone_check(m.group(0), "whatsapp" in text[s:e].lower())
        if problem:
            serious.append(quote(text, m.start(), m.end(), problem))
        else:
            ok.append(f"{m.group(0).strip()} is a listed hiring number.")
    for m in links(text):
        host = host_of(m.group(0))
        if CODE_IN_TEXT.search(m.group(0)):
            continue  # a verify link: any verifier may carry the code
        if host and not within(host, site_domains) and site(host) not in site_domains:
            caution.append(quote(text, m.start(), m.end(), f"{host} is not a site listed in the company's hiring file"))
    for c in ctx.doc.contacts:
        value = c.value.strip()
        if c.kind == "email":
            domain = value.rsplit("@", 1)[-1].lower()
            (
                ok.append(f"{value} is on a listed domain.")
                if email_ok(domain)
                else serious.append(Evidence(quote=value, note=f"{domain} is not listed in the company's hiring file"))
            )
        elif c.kind == "phone":
            problem = phone_check(value, c.channel == "whatsapp")
            if problem:
                serious.append(Evidence(quote=value, note=problem))
            else:
                ok.append(f"{value} is a listed hiring number{' for WhatsApp' if c.channel == 'whatsapp' else ''}.")
        elif c.kind == "agency":
            name = fold(value)
            match = next((a for a in f.agencies if fold(a.name) == name or (a.domain and a.domain == name)), None)
            if match:
                ok.append(f"{match.name} is a listed agency.")
            else:
                serious.append(Evidence(quote=value, note="not an agency listed in the company's hiring file"))
        elif c.kind == "link":
            host = host_of(value)
            if within(host, site_domains):
                ok.append(f"{host} is a listed site.")
            else:
                serious.append(Evidence(quote=value, note=f"{host} is not a site listed in the company's hiring file"))
    if f.never_charges_candidates:
        for ev in fee_evidence(text):
            ev.note = f"{f.organisation.name}'s hiring file says it never charges candidates"
            serious.append(ev)
    evidence = serious + caution
    if evidence:
        return result(
            "official_channels",
            title,
            Status.WARNING,
            severity=Severity.SERIOUS if serious else Severity.CAUTION,
            why=f"{f.organisation.name} publishes its official hiring channels at "
            f"https://{ctx.company_domain}/.well-known/hiring.json. Anything not listed there did not come from "
            f"its hiring team, as far as the company's own file says. {_file_date(f)}",
            evidence=evidence,
            notes=ok,
        )
    if not ok:
        return result(
            "official_channels",
            title,
            Status.PASSED,
            notes=[
                f"{f.organisation.name} publishes a hiring file. No emails, numbers or links to compare were found."
            ],
        )
    return result("official_channels", title, Status.PASSED, notes=ok)
