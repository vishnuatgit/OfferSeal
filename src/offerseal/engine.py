"""Runs the proof, then every check, and builds the report."""

from __future__ import annotations

import dataclasses
import logging
import re
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait

from offerseal import employer, followup
from offerseal.checks import REGISTRY, Check, Context
from offerseal.checks.more import brands_named, offer_domains
from offerseal.checks.network import age_domains, site_domain
from offerseal.extract import garbled
from offerseal.lookups import AgeResult, CompanyResult, Lookups, SiteResult
from offerseal.proof import jws
from offerseal.proof.college import NOT_A_SITE, PlacementFile
from offerseal.proof.company import CompanyFileError, CompanyFiles, HiringFile
from offerseal.proof.domains import plain_domain
from offerseal.proof.verify import Outcome, verify_code
from offerseal.report import (
    CheckResult,
    CompanyMatch,
    Document,
    Line,
    Report,
    Severity,
    SignedDetails,
    Status,
    proof_line,
    warning_line,
)
from offerseal.text import host_of, normalise, sentence_scope

log = logging.getLogger("offerseal.engine")
ORDER = [
    "signature",
    "claims_match",
    "sealed_file",
    "official_channels",
    "college_list",
    "brand_impersonation",
    "lookalike_domain",
    "fee_request",
    "easy_money",
    "payment_details",
    "sensitive_request",
    "free_mail_sender",
    "email_auth",
    "domain_age",
    "website",
    "company_ids",
    "government_claim",
    "pressure_language",
    "chat_only_process",
    "risky_links",
    "missing_identity",
    "pdf_metadata",
]
LOOKUP_SECONDS = 9


TEXT_CHECKS = {
    "fee_request",
    "easy_money",
    "payment_details",
    "sensitive_request",
    "pressure_language",
    "chat_only_process",
    "risky_links",
    "brand_impersonation",
    "company_ids",
    "government_claim",
    "missing_identity",
}


NO_TEXT = {
    "recruiter": "A recruiter check has no offer text.",
    "code": "Only the code was given, not the letter's text.",
}


def _no_text(done: CheckResult, source: str) -> CheckResult:
    """A text check that had no text to read: its real title, and a reason that fits how OfferSeal was used."""
    reason = NO_TEXT.get(source, "No offer text was given.")
    return CheckResult(id=done.id, title=done.title, status=Status.NOT_APPLICABLE, reason=reason)


def _mostly_other_script(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    return len(letters) > 20 and sum(ch.isascii() for ch in letters) / len(letters) < 0.5


def _company_domain(value: str | None) -> str | None:
    if not value:
        return None
    domain = plain_domain(host_of(value.strip().rsplit("@", 1)[-1]))
    return domain.removeprefix("www.") if domain and domain.count(".") > 1 else domain


def _next_steps(report: Report, source: str = "") -> list[str]:
    ids = {c.id for c in report.checks if c.status == Status.WARNING}
    steps = []
    if source == "recruiter":
        oc = next((c for c in report.checks if c.id == "official_channels"), None)
        if ids:
            steps.append("Do not pay any money, and never share an OTP, PIN or password, for a job.")
        if oc is not None and oc.status == Status.PASSED and any("listed" in n for n in oc.notes):
            steps.append(
                "The company's own file lists this contact. Scammers can copy a real address into a message, so "
                "reply to the listed address or number yourself rather than to the message you got."
            )
        elif oc is not None and oc.status == Status.WARNING and oc.severity == Severity.SERIOUS:
            steps.append(
                "The company's file doesn't list this contact. If the file may be out of date, ask the company's HR "
                "team, using the email or number on its own website, whether this person recruits for them."
            )
        else:
            steps.append(
                "Find the company's own website yourself, then ask its HR team, using the email or number listed "
                "there, whether this person or address recruits for them."
            )
        steps.append("Check that the job is listed on the company's careers page.")
        if ids:
            steps.append("If you have already paid or shared details, report it at cybercrime.gov.in or call 1930.")
        return steps
    if report.proof.text.startswith("Withdrawn by"):
        steps.append(
            "The company has withdrawn this letter. Don't act on it: ask the company, using contact details from "
            "its own website, whether you have a newer letter."
        )
    elif report.proof.text.startswith("Key revoked by"):
        steps.append(
            "The company has revoked the key behind this code. Don't rely on the letter: ask the company, using "
            "contact details from its own website, whether the offer is real."
        )
    elif report.proof.kind == "caution" and "the offer ended" in report.proof.text:
        steps.append(
            "This offer's end date has passed. Ask the company, using contact details from its own website, "
            "whether it still stands before you resign, travel or pay for anything."
        )
    elif report.proof.kind == "mismatch":
        steps.append(
            "Don't rely on this letter as it is. Ask the company, using contact details from its own website, to "
            "confirm your name, role, start date and pay."
        )
    if report.warnings.kind == "serious":
        steps.append("Do not pay any money, and never share an OTP, PIN or password, for a job.")
    if "easy_money" in ids:
        steps.append(
            "Don't do paid 'tasks' and never pay or 'recharge' to unlock earnings: that is where the money goes."
        )
    sig = report.by_id("signature")
    if report.proof.kind == "signed" and sig and any("The key is new" in n for n in sig.notes):
        steps.append(
            "The key that signed this letter was added recently. Call or email the company, using contact details "
            "from its own website, to confirm the offer before you accept it."
        )
    if report.proof.kind == "signed":
        steps.append(
            f"Make sure {report.signed.iss if report.signed else 'the signing domain'} is really the company's "
            "website. A signature proves who signed, not who they are."
        )
        if (claims := report.by_id("claims_match")) and claims.status == Status.NOT_APPLICABLE:
            steps.append("Check that the signed name, role, start date and pay are exactly what your letter says.")
    company = report.company
    if company and company.website:
        name = company.label or company.named
        steps.append(
            f"Confirm the offer with {name} through contact details on its official website, {company.website}, "
            "not a number or link from this message."
        )
    else:
        steps.append(
            "Confirm the offer through contact details you find yourself on the company's official website, "
            "not a number or link from this message."
        )
    if ids & {"brand_impersonation", "lookalike_domain"}:
        steps.append(
            "Find the company's careers page yourself (search for it, don't use links from the message) and check "
            "that this job is listed there."
        )
    if "government_claim" in ids:
        steps.append("Check any government or AICTE claim at factcheck.pib.gov.in or internship.aicte-india.org.")
    if ids:
        steps.append(
            "If you have already paid or shared details, report it at cybercrime.gov.in or call 1930, "
            "India's cybercrime helpline, as soon as you can."
        )
    return steps


def _company(ctx: Context, named: list) -> CompanyMatch | None:
    """The company the offer names, its official website when one is known, and whether the offer's addresses
    are on it. A signed letter already names its company, so this is for offers without proof."""
    if ctx.proof and ctx.proof.iss:
        return None
    hosts = [s.host for s in offer_domains(ctx)]
    if ctx.company_domain and ctx.doc.source != "recruiter":
        # The person typed the website they know is the company's: compare the offer with that, and with the
        # email domains in the company's own hiring file if it has one.
        domain = ctx.company_domain
        name = named[0].name if named else domain
        listed = list(ctx.company.email_domains) if ctx.company else []
        entered = CompanyMatch(
            named=name,
            website=f"https://{domain}/",
            domain=domain,
            domains=list(dict.fromkeys([domain, *listed])),
            source="the website you entered",
            confidence="listed",
            looked_up=True,
            search_url=employer.search_url(name),
        )
        return employer.compare(entered, hosts)
    found = {ctx.found.name: ctx.found} if ctx.found else {}
    match = employer.best_match(named, found, ctx.online)
    if match is None:
        return None
    return employer.compare(match, hosts)


def _warning_line(checks: list[CheckResult], text: str, ocr: bool = False) -> Line:
    """The warnings headline. "No warning signs" is only said when there was enough text to look at."""
    line = warning_line([c for c in checks if c.id != "signature"])
    if line.kind != "none":
        return line
    if not text:
        return Line(kind="not_checked", text="No offer text was checked")
    if ocr and garbled(text):
        return Line(kind="unreadable", text="The image couldn't be read clearly")
    if len(re.findall(r"\w+", text)) < 12:
        return Line(kind="short", text="Too little text to check")
    return line


def _look_up(ctx: Context, lookups: Lookups, name: str | None = None) -> Context:
    """Registration dates, the website and the named company's official site, fetched in parallel within
    LOOKUP_SECONDS; late ones become errors."""
    domains, site = age_domains(ctx), site_domain(ctx)
    pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="lookup")
    try:
        ages = {d: pool.submit(lookups.domain_age, d) for d in domains}
        web = pool.submit(lookups.website, site) if site else None
        who = pool.submit(lookups.company, name) if name and hasattr(lookups, "company") else None
        pending: list[Future] = [*ages.values(), *([web] if web else []), *([who] if who else [])]
        wait(pending, timeout=LOOKUP_SECONDS)

        def done(future, fallback):
            try:
                return future.result(timeout=0) if future.done() else fallback
            except Exception:  # a lookup must never break a report
                return fallback

        return dataclasses.replace(
            ctx,
            online=True,
            ages={d: done(f, AgeResult(d, error="the lookup took too long")) for d, f in ages.items()},
            site=done(web, SiteResult(site or "", error="the website took too long")) if web else None,
            found=done(who, CompanyResult(name or "", error="the search took too long")) if who else None,
        )
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def run(
    doc: Document,
    files: CompanyFiles | None = None,
    registry: dict[str, Check] | None = None,
    lookups: Lookups | None = None,
    colleges: CompanyFiles | None = None,
) -> Report:
    """`colleges` fetches a college's placements.json, for a document that names the student's college."""
    text = normalise(doc.text)
    with sentence_scope(text):
        return _run(doc, text, files, registry, lookups, colleges)


def _college(doc: Document, colleges) -> tuple[str | None, PlacementFile | None, CompanyFileError | None]:
    """The student's college domain, its recruiter list, or why the list couldn't be read."""
    if not doc.college_domain:
        return None, None, None
    domain = _company_domain(doc.college_domain)
    if not domain:
        return doc.college_domain.strip()[:80], None, CompanyFileError(NOT_A_SITE)
    if colleges is None:
        return domain, None, CompanyFileError("OfferSeal is offline here, so the list wasn't fetched")
    try:
        return domain, colleges.get(domain), None
    except CompanyFileError as exc:
        return domain, None, exc


def _run(
    doc: Document,
    text: str,
    files: CompanyFiles | None,
    registry: dict[str, Check] | None,
    lookups: Lookups | None,
    colleges: CompanyFiles | None = None,
) -> Report:
    started = time.perf_counter()
    registry = REGISTRY if registry is None else registry
    code = doc.code or jws.find_code(text)
    proof: Outcome | None = None
    if code:
        proof = verify_code(code, files) if files else Outcome(Status.UNVERIFIED, "No way to fetch the company file.")
    domain = proof.iss if proof and proof.iss else _company_domain(doc.company_domain)
    company: HiringFile | None = proof.company if proof else None
    error: CompanyFileError | None = proof.company_error if proof else None
    if domain and company is None and error is None:
        if files is None:
            error = CompanyFileError("offline: no company file was given")
        else:
            try:
                company = files.get(domain)
            except CompanyFileError as exc:
                error = exc
    college_domain, college, college_error = _college(doc, colleges)
    ctx = Context(
        doc=doc,
        text=text,
        proof=proof,
        company_domain=domain,
        company=company,
        company_error=error,
        college_domain=college_domain,
        college=college,
        college_error=college_error,
    )
    named = employer.names(text, brands_named(text)) if text else []
    search = named[0].name if named and named[0].brand is None else None
    if lookups is not None:
        ctx = _look_up(ctx, lookups, search)
    names = [n for n in ORDER if n in registry] + [n for n in registry if n not in ORDER]
    if not doc.college_domain:
        names = [n for n in names if n != "college_list"]  # only shown to students who gave their college
    has_email = any(c.kind == "email" for c in doc.contacts)
    checks = [
        _no_text(registry[n](ctx), doc.source)
        if not text and (n in TEXT_CHECKS or (n == "free_mail_sender" and not has_email))
        else registry[n](ctx)
        for n in names
    ]
    signed = None
    if proof and proof.claims and proof.iss:
        c = proof.claims
        signed = SignedDetails(
            iss=proof.iss,
            kid=proof.kid or "",
            key_status=proof.key_status,
            key_holder=proof.key_holder,
            organisation=company.organisation.name if company else None,
            **{k: c.get(k) for k in ("jti", "iat", "doc", "name", "role", "start", "pay")},
            exp=c.get("exp") if isinstance(c.get("exp"), int) and not isinstance(c.get("exp"), bool) else None,
        )
    sig = next((c for c in checks if c.id == "signature"), None)
    report = Report(
        proof=proof_line(
            sig,
            proof.iss if proof else None,
            next((c for c in checks if c.id == "claims_match"), None),
            withdrawn=bool(proof and proof.withdrawn),
            revoked=bool(proof and proof.revoked),
            expired_on=proof.expired_on if proof else None,
        ),
        warnings=_warning_line(checks, text, doc.ocr),
        signed=signed,
        company=_company(ctx, named),
        checks=checks,
    )
    report.next_steps = _next_steps(report, doc.source)
    report.notes = list(doc.notes)
    if doc.source != "recruiter":
        followup.attach(report, text)
    if _mostly_other_script(text):
        report.notes.append(
            "OfferSeal reads English and Hinglish best. Parts written in another script may be missed, so read "
            "the offer carefully yourself too."
        )
    if doc.ocr:
        report.notes.insert(0, "The text was read from an image, so it may have small mistakes. Check it below.")
    # Check IDs, statuses and timing only: never document text or signed details.
    log.info(
        "report proof=%s warnings=%s fired=%s ms=%d",
        report.proof.kind,
        report.warnings.kind,
        ",".join(c.id for c in checks if c.status == Status.WARNING) or "-",
        (time.perf_counter() - started) * 1000,
    )
    return report
