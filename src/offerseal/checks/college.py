"""The student's college recruiter list: did the company in this offer recruit through the college, and does the
offer write from the domains the placement cell recorded for it?"""

from __future__ import annotations

from datetime import date

from offerseal.checks import Context, register, result
from offerseal.checks.more import Seen, employer_mention, name_pattern, offer_domains
from offerseal.proof.college import NOT_A_SITE, PlacementFile, Recruiter, placements_url
from offerseal.proof.domains import within
from offerseal.report import CheckResult, Evidence, Severity, Status

CID, TITLE = "college_list", "Your college's recruiter list"
WHY = (
    "Your placement cell lists the companies that recruited through your college and the addresses they wrote "
    "from. An offer that uses one of those names but writes from another address may be someone pretending to be "
    "that company."
)


def _day(value: str | None) -> str:
    if not value:
        return ""
    d = date.fromisoformat(value)
    return f" on {d.day} {d:%b %Y}"


def _visit(r: Recruiter) -> str:
    """ " It recruited there on 3 Sep 2026 for Data Intern." or nothing."""
    if not (r.visited or r.roles):
        return ""
    roles = f" for {', '.join(r.roles[:3])}" if r.roles else ""
    return f" It recruited there{_day(r.visited)}{roles}."


MAX_SEARCHED = 100  # recruiters searched for by name in one offer
MAX_MENTIONS = 25  # mentions of one name looked at


def named(text: str, plan: PlacementFile) -> list[tuple[Recruiter, Evidence]]:
    """Recruiters the offer names as the employer. The list comes from a college's website, so the search is
    bounded: only names that appear word for word are searched, at most MAX_SEARCHED of them."""
    if not text:
        return []
    flat = " ".join(text.lower().split())
    head_end = len("\n".join(text.splitlines()[:3]))
    out, searched = [], 0
    for r in plan.recruiters:
        names = [n for n in r.names() if " ".join(n.lower().split()) in flat]
        if not names:
            continue
        searched += 1
        if searched > MAX_SEARCHED:
            break
        mention = employer_mention(text, name_pattern(names), head_end, MAX_MENTIONS)
        if mention:
            out.append((r, mention))
    return out


def _with_note(ev: Evidence, note: str) -> Evidence:
    return ev.model_copy(update={"note": note})


@register
def college_list(ctx: Context) -> CheckResult:
    plan, domain = ctx.college, ctx.college_domain or "your college"
    if plan is None:
        error = ctx.college_error
        if error is None:
            return result(CID, TITLE, Status.NOT_APPLICABLE, reason="No college was given.")
        if error.reason == NOT_A_SITE:
            reason = f'"{domain}" isn\'t a website name, so no college list was read.'
        elif error.missing:
            reason = (
                f"There is no recruiter list at {placements_url(domain)} yet. A placement cell can make one at "
                "OfferSeal's /college page."
            )
        else:
            reason = f"Couldn't read {domain}'s recruiter list: {error.reason}."
        return result(CID, TITLE, Status.UNVERIFIED, reason=reason)
    college = plan.college
    seen = offer_domains(ctx)
    senders = [s for s in seen if s.kind in ("email", "signature")]
    on_list: list[tuple[Recruiter, Seen]] = [
        (r, s) for s in seen for r in plan.recruiters if within(s.host, list(r.domains))
    ]
    mentions = named(ctx.text, plan)
    contact = [f"Placement cell: {plan.contact}"] if plan.contact else []
    caution = []
    for r, _mention in mentions:
        if any(within(s.host, list(r.domains)) for s in seen):
            continue
        listed = ", ".join(r.domains)
        caution += [
            _with_note(s.evidence, f"names {r.name}, but {college}'s list gives its domains as {listed}")
            for s in senders
        ]
    if caution:
        return result(CID, TITLE, Status.WARNING, severity=Severity.CAUTION, why=WHY, evidence=caution[:8])
    if on_list:
        notes = [f"{s.host} is {r.name}'s domain on {college}'s recruiter list.{_visit(r)}" for r, s in on_list]
        notes = list(dict.fromkeys(notes))[:4]
        notes.append(
            "The list shows who recruited through your college. It can't prove this exact offer, so if anything "
            "feels off, ask your placement cell."
        )
        return result(CID, TITLE, Status.PASSED, notes=notes + contact)
    if mentions:
        r = mentions[0][0]
        return result(
            CID,
            TITLE,
            Status.UNVERIFIED,
            reason=f"Names {r.name}, which is on {college}'s recruiter list.{_visit(r)} But the offer gives no "
            "email to compare, so ask your placement cell whether it came through them.",
            notes=contact,
        )
    return result(
        CID,
        TITLE,
        Status.UNVERIFIED,
        reason=f"The company isn't on {college}'s list of campus recruiters. That alone isn't a warning: the list "
        "covers only companies that recruited through your college.",
        notes=contact,
    )
