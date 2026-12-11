"""The check registry. Each check is a pure function of the context: no I/O, no state."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from offerseal.lookups import AgeResult, CompanyResult, SiteResult
from offerseal.proof.college import PlacementFile
from offerseal.proof.company import CompanyFileError, HiringFile
from offerseal.proof.verify import Outcome
from offerseal.report import CheckResult, Document, Evidence, Severity, Status
from offerseal.text import sentence_at


@dataclass(frozen=True)
class Context:
    doc: Document
    text: str
    proof: Outcome | None = None
    company_domain: str | None = None
    company: HiringFile | None = None
    company_error: CompanyFileError | None = None
    online: bool = False
    ages: dict[str, AgeResult] = field(default_factory=dict)
    site: SiteResult | None = None
    found: CompanyResult | None = None  # the named company's official website, if looked up
    college_domain: str | None = None  # the student's college, when they gave one
    college: PlacementFile | None = None  # its recruiter list
    college_error: CompanyFileError | None = None


Check = Callable[[Context], CheckResult]
REGISTRY: dict[str, Check] = {}


def register(fn: Check) -> Check:
    REGISTRY[fn.__name__] = fn
    return fn


def result(cid: str, title: str, status: Status, **kw) -> CheckResult:
    return CheckResult(id=cid, title=title, status=status, **kw)


def quote(text: str, start: int, end: int, note: str | None = None, limit: int = 240) -> Evidence:
    """The sentence around a match, trimmed, with the match's offsets for highlighting."""
    s, e = sentence_at(text, start)
    s, e = max(s, start - limit // 2) if e - s > limit else s, min(e, end + limit // 2) if e - s > limit else e
    snippet = text[s:e].strip()
    return Evidence(quote=snippet, match=text[start:end], start=start, end=end, note=note)


def scan(
    text: str,
    patterns: list[re.Pattern[str]],
    *,
    unless: re.Pattern[str] | None = None,
    also: re.Pattern[str] | None = None,
) -> list[Evidence]:
    """Matches of `patterns`, skipping sentences that match `unless` and, if given, lack `also`."""
    found: list[Evidence] = []
    seen: set[tuple[int, int]] = set()
    skip: set[tuple[int, int]] = set()  # sentences already ruled out, so each is read once
    for pattern in patterns:
        for m in pattern.finditer(text):
            span = sentence_at(text, m.start())
            if span in seen or span in skip:
                continue
            sentence = text[span[0] : span[1]]
            if (unless and unless.search(sentence)) or (also and not also.search(sentence)):
                skip.add(span)
                continue
            seen.add(span)
            found.append(quote(text, m.start(), m.end()))
    return sorted(found, key=lambda ev: ev.start or 0)


def warn_or_pass(cid: str, title: str, evidence: list[Evidence], severity: Severity, why: str, ok: str) -> CheckResult:
    if evidence:
        return result(cid, title, Status.WARNING, severity=severity, why=why, evidence=evidence[:8])
    return result(cid, title, Status.PASSED, notes=[ok])


# Registration order is report order: proof checks first.
from offerseal.checks import college, more, network, proof, signs  # noqa: E402,F401
