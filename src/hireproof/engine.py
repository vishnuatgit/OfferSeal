"""Runs the proof, then every check, and builds the report."""

from __future__ import annotations

import dataclasses
import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait

from hireproof.checks import REGISTRY, Check, Context
from hireproof.checks.network import age_domains, site_domain
from hireproof.lookups import AgeResult, Lookups, SiteResult
from hireproof.proof import jws
from hireproof.proof.company import CompanyFileError, CompanyFiles, HiringFile
from hireproof.proof.domains import plain_domain
from hireproof.proof.verify import Outcome, verify_code
from hireproof.report import CheckResult, Document, Report, SignedDetails, Status, proof_line, warning_line
from hireproof.text import host_of, normalise

log = logging.getLogger("hireproof.engine")
ORDER = [
    "signature",
    "claims_match",
    "official_channels",
    "brand_impersonation",
    "lookalike_domain",
    "fee_request",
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


def _no_text(name: str) -> CheckResult:
    return CheckResult(id=name, title=name, status=Status.NOT_APPLICABLE, reason="No offer text was given.")


def _company_domain(value: str | None) -> str | None:
    if not value:
        return None
    return plain_domain(host_of(value))


def _next_steps(report: Report) -> list[str]:
    ids = {c.id for c in report.checks if c.status == Status.WARNING}
    steps = []
    if report.warnings.kind == "serious" or report.proof.kind == "mismatch":
        steps.append("Do not pay any money, and never share an OTP, PIN or password, for a job.")
    if report.proof.kind == "signed":
        steps.append(
            f"Make sure {report.signed.iss if report.signed else 'the signing domain'} is really the company's "
            "website. A signature proves who signed, not who they are."
        )
        if report.by_id("claims_match") and report.by_id("claims_match").status == Status.NOT_APPLICABLE:
            steps.append("Check that the signed name, role, start date and pay are exactly what your letter says.")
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
    if ids & {"fee_request", "payment_details", "sensitive_request", "risky_links"}:
        steps.append(
            "If you have already paid or shared details, report it at cybercrime.gov.in or call 1930, "
            "India's cybercrime helpline, as soon as you can."
        )
    return steps


def _look_up(ctx: Context, lookups: Lookups) -> Context:
    """Registration dates and the website, fetched in parallel within LOOKUP_SECONDS; late ones become errors."""
    domains, site = age_domains(ctx), site_domain(ctx)
    pool = ThreadPoolExecutor(max_workers=5, thread_name_prefix="lookup")
    try:
        ages = {d: pool.submit(lookups.domain_age, d) for d in domains}
        web = pool.submit(lookups.website, site) if site else None
        wait([*ages.values(), *([web] if web else [])], timeout=LOOKUP_SECONDS)

        def done(future, fallback):
            try:
                return future.result(timeout=0) if future.done() else fallback
            except Exception:  # a lookup must never break a report
                return fallback

        return dataclasses.replace(
            ctx,
            online=True,
            ages={d: done(f, AgeResult(d, error="the lookup took too long")) for d, f in ages.items()},
            site=done(web, SiteResult(site, error="the website took too long")) if web else None,
        )
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def run(
    doc: Document,
    files: CompanyFiles | None = None,
    registry: dict[str, Check] | None = None,
    lookups: Lookups | None = None,
) -> Report:
    started = time.perf_counter()
    registry = REGISTRY if registry is None else registry
    text = normalise(doc.text)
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
    ctx = Context(doc=doc, text=text, proof=proof, company_domain=domain, company=company, company_error=error)
    if lookups is not None:
        ctx = _look_up(ctx, lookups)
    names = [n for n in ORDER if n in registry] + [n for n in registry if n not in ORDER]
    has_email = any(c.kind == "email" for c in doc.contacts)
    checks = [
        _no_text(n)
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
            organisation=company.organisation.name if company else None,
            **{k: c.get(k) for k in ("jti", "iat", "doc", "name", "role", "start", "pay")},
        )
    sig = next((c for c in checks if c.id == "signature"), None)
    report = Report(
        proof=proof_line(sig, proof.iss if proof else None, next((c for c in checks if c.id == "claims_match"), None)),
        warnings=warning_line([c for c in checks if c.id != "signature"]),
        signed=signed,
        checks=checks,
    )
    report.next_steps = _next_steps(report)
    report.notes = list(doc.notes)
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
