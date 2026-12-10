"""The two online checks. The lookups ran before the checks (engine.py); these only read their results."""

from __future__ import annotations

from datetime import UTC, datetime

from hireproof.checks import Context, register, result
from hireproof.checks.more import brand_list, offer_domains, official
from hireproof.data import load
from hireproof.proof.domains import registrable
from hireproof.report import CheckResult, Evidence, Severity, Status

MAX_DOMAINS = 4


def _skip(domain: str) -> bool:
    """Free email services, link shorteners and the big employers' own domains are old and need no lookup."""
    if domain in load("free_mail") or domain in load("shorteners"):
        return True
    return any(official(domain, b) for b in brand_list())


def age_domains(ctx: Context) -> list[str]:
    """The registrable domains worth a registration-date lookup, most telling first."""
    found = []
    if ctx.proof and ctx.proof.iss:
        found.append(ctx.proof.iss)
    if ctx.company_domain:
        found.append(ctx.company_domain)
    found += [s.host for s in offer_domains(ctx) if s.kind == "email"]
    found += [s.host for s in offer_domains(ctx) if s.kind == "link"]
    out = []
    for host in found:
        domain = registrable(host)
        if domain and domain not in out and not _skip(domain):
            out.append(domain)
    return out[:MAX_DOMAINS]


def site_domain(ctx: Context) -> str | None:
    """The company's website: the signing domain, the one the user gave, the sender's domain, or a linked one."""
    if ctx.proof and ctx.proof.iss:
        return registrable(ctx.proof.iss)
    if ctx.company_domain:
        return registrable(ctx.company_domain)
    seen = offer_domains(ctx)
    for kind in ("email", "link"):
        for s in seen:
            domain = registrable(s.host)
            if s.kind == kind and not _skip(domain):
                return domain
    return None


def _ago(days: int) -> str:
    return "today" if days == 0 else "1 day ago" if days == 1 else f"{days} days ago"


@register
def domain_age(ctx: Context) -> CheckResult:
    cid, title = "domain_age", "How new the domains are"
    if not ctx.online:
        return result(cid, title, Status.NOT_APPLICABLE, reason="Online checks are off.")
    ages = [a for a in ctx.ages.values() if not a.skipped]
    if not ages:
        return result(cid, title, Status.NOT_APPLICABLE, reason="No company domain to look up.")
    now = datetime.now(UTC)
    serious, caution, ok, unknown = [], [], [], []
    for a in ages:
        if a.created is None:
            unknown.append(f"{a.domain}: {a.error or 'no date'}")
            continue
        created = a.created if a.created.tzinfo else a.created.replace(tzinfo=UTC)
        days = max((now - created).days, 0)
        ev = Evidence(quote=a.domain, note=f"registered {_ago(days)}, on {created:%d %b %Y}")
        if days < 30:
            serious.append(ev)
        elif days < 180:
            caution.append(ev)
        else:
            ok.append(f"{a.domain} was registered in {created:%Y}.")
    if serious or caution:
        return result(
            cid,
            title,
            Status.WARNING,
            severity=Severity.SERIOUS if serious else Severity.CAUTION,
            why="Scam offers often use a domain registered days or weeks earlier, then drop it. A new domain can be "
            "genuine, for example a new startup, but it's a reason to check the company carefully.",
            evidence=serious + caution,
            notes=ok + [f"Not checked: {u}." for u in unknown],
        )
    if ok:
        return result(cid, title, Status.PASSED, notes=ok + [f"Not checked: {u}." for u in unknown])
    return result(
        cid, title, Status.UNVERIFIED, reason="The registration date could not be found: " + "; ".join(unknown) + "."
    )


@register
def website(ctx: Context) -> CheckResult:
    cid, title = "website", "Company website"
    if not ctx.online:
        return result(cid, title, Status.NOT_APPLICABLE, reason="Online checks are off.")
    site = ctx.site
    if site is None:
        return result(cid, title, Status.NOT_APPLICABLE, reason="No company website to open.")
    if not site.loaded:
        return result(
            cid, title, Status.UNVERIFIED, reason=f"https://{site.domain} didn't load: {site.error or 'no answer'}."
        )
    if "demo" in site.found:
        return result(cid, title, Status.PASSED, notes=[f"{site.domain} is HireProof's demo company."])
    if site.found:
        return result(
            cid, title, Status.PASSED, notes=[f"https://{site.domain} loads and mentions {', '.join(site.found)}."]
        )
    return result(
        cid,
        title,
        Status.WARNING,
        severity=Severity.CAUTION,
        why="A real company's website usually has a careers, jobs or contact page. A site with none, or one made only "
        "to look like a company, is a reason to check further. Some genuine sites build these pages with scripts "
        "that HireProof doesn't run, so open the site yourself.",
        evidence=[
            Evidence(quote=f"https://{site.domain}", note="the homepage mentions no careers, jobs or contact page")
        ],
    )
