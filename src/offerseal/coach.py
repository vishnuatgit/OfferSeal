"""Suggestions worded for the student, made on the server without any AI service.

- strengthen(): a weak CV line rewritten to start with what the student did. It only changes the opening
  ("Responsible for making a website" -> "Created a website"); it never adds a fact, number or skill.
- job_words(): the job's words that a related CV line doesn't use yet, most important first.
"""

from __future__ import annotations

import re
from collections import Counter

WEAK = re.compile(
    r"^(?P<weak>responsible\s+for|worked\s+on|involved\s+in|tasks\s+included|duties\s+included|"
    r"helped(?:\s+(?:in|with|to))?|assisted(?:\s+(?:in|with))?|was\s+part\s+of)\s+(?P<rest>\S.*)$",
    re.I,
)
TEAM_WORK = ("helped", "assisted", "was part of")  # the student did it with others: say so
PAST = {
    "making": "Created",
    "building": "Built",
    "creating": "Created",
    "developing": "Developed",
    "designing": "Designed",
    "implementing": "Implemented",
    "automating": "Automated",
    "cleaning": "Cleaned",
    "training": "Trained",
    "testing": "Tested",
    "deploying": "Deployed",
    "managing": "Managed",
    "organising": "Organised",
    "organizing": "Organized",
    "improving": "Improved",
    "predicting": "Predicted",
    "analysing": "Analysed",
    "analyzing": "Analyzed",
    "writing": "Wrote",
    "coding": "Coded",
    "maintaining": "Maintained",
    "researching": "Researched",
    "studying": "Studied",
    "classifying": "Classified",
    "detecting": "Detected",
    "forecasting": "Forecast",
    "visualising": "Visualised",
    "visualizing": "Visualized",
    "preparing": "Prepared",
    "conducting": "Conducted",
    "planning": "Planned",
    "migrating": "Migrated",
    "integrating": "Integrated",
    "optimising": "Optimised",
    "optimizing": "Optimized",
    "teaching": "Taught",
    "coordinating": "Coordinated",
    "collecting": "Collected",
    "scraping": "Scraped",
    "documenting": "Documented",
    "reviewing": "Reviewed",
    "handling": "Handled",
}
BASE = {  # "Helped build the portal" -> "Built the portal as part of a team"
    "build": "Built",
    "make": "Created",
    "create": "Created",
    "develop": "Developed",
    "design": "Designed",
    "implement": "Implemented",
    "automate": "Automated",
    "clean": "Cleaned",
    "train": "Trained",
    "test": "Tested",
    "deploy": "Deployed",
    "manage": "Managed",
    "organise": "Organised",
    "organize": "Organized",
    "improve": "Improved",
    "analyse": "Analysed",
    "analyze": "Analyzed",
    "write": "Wrote",
    "plan": "Planned",
    "prepare": "Prepared",
    "conduct": "Conducted",
    "collect": "Collected",
    "teach": "Taught",
}
NOUNS = {  # "Responsible for the development of a website" -> "Developed a website"
    "development": "Developed",
    "design": "Designed",
    "creation": "Created",
    "testing": "Tested",
    "management": "Managed",
    "maintenance": "Maintained",
    "analysis": "Analysed",
    "implementation": "Implemented",
    "organisation": "Organised",
    "organization": "Organized",
    "deployment": "Deployed",
    "documentation": "Documented",
}
NOUN_OF = re.compile(r"^(?:the\s+)?(" + "|".join(NOUNS) + r")\s+of\s+(\S.*)$", re.I)
THING = re.compile(
    r"\b(?:website|web\s*app|app|application|portal|api|backend|frontend|bot|chatbot|tool|system|game|extension|"
    r"dashboard|pipeline|script|model|classifier)s?\b",
    re.I,
)
LEAD_IN = {"a", "an", "the", "my", "our", "project", "projects", "about", "on", "for", "in", "of", "to", "team"}
WORD = re.compile(r"[a-z][a-z+#-]{2,}")
STOP_WORDS = """
and the for with from into our your you will are who that this have has can should must any all also
more work working ability able using use used new other such well within across per their them they
its job role candidate candidates looking strong good excellent knowledge understanding experience
skills skill basic including include includes etc team teams help helping answer answers question
questions make ensure day daily weekly week required preferred plus bonus
"""
STOP = frozenset(STOP_WORDS.split())


def strengthen(line: str) -> str | None:
    """The line, starting with what the student did; None when there is no safe way to say it better."""
    m = WEAK.match(line.strip())
    if not m:
        return None
    weak = " ".join(m.group("weak").lower().split()[:3])
    team = weak.startswith(TEAM_WORK)
    rest = m.group("rest").strip()
    words = rest.split()
    new = None
    found = NOUN_OF.match(rest)
    if found:
        new = f"{NOUNS[found.group(1).lower()]} {found.group(2)}"
    else:
        for i, word in enumerate(words[:6]):
            key = word.lower().strip(",.;:")
            if key in PAST or (team and i == 0 and key in BASE):
                if all(w.lower() in LEAD_IN for w in words[:i]):
                    new = " ".join([PAST.get(key) or BASE[key], *words[i + 1 :]])
                break
            if key not in LEAD_IN:
                break
    plain_weak = weak in ("worked on", "responsible for", "involved in")
    if new is None and not team and plain_weak and THING.search(" ".join(words[:6])):
        new = "Built " + rest
    if not new or len(new.split()) < 3:
        return None
    if team and "team" not in new.lower():
        new = new.rstrip(" .") + " as part of a team"
    return new[0].upper() + new[1:]


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith("s") else word


def job_words(job_line: str, cv_line: str, jd: str, limit: int = 3) -> list[str]:
    """Words of the job line that the CV line doesn't use, the ones the whole job repeats most first."""
    have = {_stem(w) for w in WORD.findall(cv_line.lower())}
    counts = Counter(_stem(w) for w in WORD.findall(jd.lower()))
    missing = []
    for word in WORD.findall(job_line.lower()):
        if word in STOP or len(word) < 4 or _stem(word) in have or word in missing:
            continue
        missing.append(word)
    missing.sort(key=lambda w: -counts[_stem(w)])
    return missing[:limit]
