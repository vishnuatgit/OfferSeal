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


# ---- the checks an ATS report is expected to have ----------------------------------------------------------

SENIORITY = re.compile(
    r"\b(?:junior|jr\.?|senior|sr\.?|lead|principal|staff|associate|trainee|intern(?:ship)?|graduate|fresher|"
    r"entry[\s-]level|ii|iii)\b",
    re.I,
)
TITLE_LABEL = re.compile(r"^(?:job\s+title|title|role|position|designation|opening)\s*[:\-]\s*(\S.*)$", re.I)
SENIOR_ROLE = re.compile(r"\b(?:senior|sr\.?|lead|principal|staff|manager|head|architect|director)\b", re.I)
ENTRY_ROLE = re.compile(r"\b(?:intern(?:ship)?|trainee|fresher|graduate|entry[\s-]level|junior|apprentice)\b", re.I)


def job_title(jd: str) -> str | None:
    """The job's title: a "Role:" line, or the first short line of the job description."""
    lines = [line.strip() for line in jd.splitlines() if line.strip()][:6]
    for line in lines:
        m = TITLE_LABEL.match(line)
        if m:
            return _clean_title(m.group(1))
    first = _clean_title(lines[0]) if lines else ""
    words = first.split()
    if 1 <= len(words) <= 7 and ":" not in lines[0] and not first.endswith(".") and "@" not in first:
        return first
    return None


def _clean_title(text: str) -> str:
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    text = re.split(r"\s[-–|@]\s|,", text)[0]
    return " ".join(text.split()).strip(" -:")


def core_title(title: str) -> str:
    """The title without seniority words: "Junior Data Analyst" -> "Data Analyst"."""
    return " ".join(SENIORITY.sub(" ", title).split()).strip(" -/") or title


def title_in(cv: str, title: str | None) -> str | None:
    """The CV line that names the job's title (without seniority words), if one does."""
    if not title:
        return None
    words = [re.escape(w) for w in core_title(title).split()]
    if not words:
        return None
    rx = re.compile(r"\b" + r"[\s-]+".join(words) + r"s?\b", re.I)
    return next((line.strip() for line in cv.splitlines() if rx.search(line)), None)


def level(jd: str, title: str | None) -> str | None:
    """ "senior" or "entry" when the title or the job says so; None otherwise."""
    head = title or ""
    if SENIOR_ROLE.search(head):
        return "senior"
    if ENTRY_ROLE.search(head) or ENTRY_ROLE.search(jd[:3000]):
        return "entry"
    return None


SOFT = {
    "communication": (r"\bcommunicat\w*", "Presented the dashboard to 3 teams; wrote weekly reports"),
    "teamwork": (r"\bteam\s*work|\bcollaborat\w*|\bcross[\s-]functional", "Built the app with a team of 4"),
    "leadership": (r"\bleadership\b|\bled\b|\bleading\b", "Led a team of 5 for the college fest"),
    "problem solving": (
        r"\bproblem[\s-]solving\b|\bsolv(?:e|ed|ing)\b",
        "Fixed a slow query, cutting load time to 2 s",
    ),
    "time management": (r"\btime\s+management\b|\bdeadlines?\b", "Delivered the project in 6 weeks, on time"),
    "attention to detail": (r"\battention\s+to\s+detail\b|\baccura(?:te|cy)\b", "Checked 2,000 records for errors"),
    "presentation": (r"\bpresent(?:ation|ations|ed|ing)\b", "Presented findings to the head of department"),
    "stakeholders": (r"\bstakeholders?\b|\bclients?\b", "Gathered needs from 3 shop owners"),
    "analytical thinking": (r"\banalytical\b", "Analysed 6 months of sales data to find the best sellers"),
    "adaptability": (r"\badaptab\w*|\bfast[\s-]paced\b", "Learnt Flask in a week to ship the backend"),
}
SOFT_RX = {name: re.compile(rx, re.I) for name, (rx, _) in SOFT.items()}


def soft_skills(jd: str, cv: str) -> list[tuple[str, str | None, str]]:
    """(soft skill the job asks for, the CV line that shows it or None, an example line) for each."""
    out = []
    for name, rx in SOFT_RX.items():
        if rx.search(jd):
            line = next((x.strip() for x in cv.splitlines() if rx.search(x)), None)
            out.append((name, line, SOFT[name][1]))
    return out


CANON = [
    "JavaScript",
    "TypeScript",
    "GitHub",
    "GitLab",
    "PostgreSQL",
    "MySQL",
    "MongoDB",
    "Node.js",
    "React.js",
    "Next.js",
    "Vue.js",
    "Express.js",
    "NumPy",
    "Pandas",
    "scikit-learn",
    "TensorFlow",
    "PyTorch",
    "Keras",
    "OpenCV",
    "Matplotlib",
    "Power BI",
    "Tableau",
    "Excel",
    "LinkedIn",
    "Kubernetes",
    "Docker",
    "Django",
    "Flask",
    "FastAPI",
    "Spring Boot",
    "Kotlin",
    "Android",
    "iOS",
    "Firebase",
    "HTML",
    "CSS",
    "SQL",
    "AWS",
    "Azure",
    "Linux",
    "Git",
    "Java",
    "Python",
    "C++",
    "C#",
    ".NET",
    "Figma",
    "Jira",
    "REST API",
    "MS Office",
]
ALIASES = {
    "powerbi": "Power BI",
    "nodejs": "Node.js",
    "reactjs": "React.js",
    "sklearn": "scikit-learn",
    "postgres sql": "PostgreSQL",
    "mongo db": "MongoDB",
    "git hub": "GitHub",
    "java script": "JavaScript",
    "type script": "TypeScript",
    "my sql": "MySQL",
    "tensor flow": "TensorFlow",
    "num py": "NumPy",
}
_CANON_RX = re.compile(  # not inside links or emails: "linkedin.com/in/..." is fine as it is
    r"(?<![\w.+#/@])("
    + "|".join(re.escape(c).replace(r"\ ", r"\s?") for c in sorted(CANON, key=len, reverse=True))
    + r"|"
    + "|".join(re.escape(a).replace(r"\ ", r"\s") for a in ALIASES)
    + r")(?![\w+#@/]|\.\w)",
    re.I,
)
_CANON_BY_KEY = {re.sub(r"\s", "", c.lower()): c for c in CANON}
MISSPELT = {
    "experiance": "experience",
    "expirience": "experience",
    "responsiblity": "responsibility",
    "responsibilites": "responsibilities",
    "acheive": "achieve",
    "acheived": "achieved",
    "managment": "management",
    "developement": "development",
    "enviroment": "environment",
    "knowlege": "knowledge",
    "succesful": "successful",
    "successfull": "successful",
    "recieve": "receive",
    "recieved": "received",
    "seperate": "separate",
    "occured": "occurred",
    "comunication": "communication",
    "commmunication": "communication",
    "proffesional": "professional",
    "profesional": "professional",
    "techincal": "technical",
    "tecnical": "technical",
    "analysys": "analysis",
    "anaylsis": "analysis",
    "databse": "database",
    "programing": "programming",
    "langauge": "language",
    "langauges": "languages",
    "certifcate": "certificate",
    "certificaiton": "certification",
    "graduaction": "graduation",
    "colllege": "college",
    "univercity": "university",
    "achivement": "achievement",
    "achivements": "achievements",
    "intrested": "interested",
    "persuing": "pursuing",
    "excellant": "excellent",
    "maintainance": "maintenance",
    "accomodate": "accommodate",
    "begining": "beginning",
}
_MISSPELT_RX = re.compile(r"\b(" + "|".join(MISSPELT) + r")\b", re.I)
_REPEAT_RX = re.compile(r"\b([a-z]{2,})\s+\1\b", re.I)


def spelling(cv: str) -> list[tuple[str, str]]:
    """(as written, the usual spelling) for common CV misspellings, tool names written another way, and a word
    typed twice. At most 8."""
    out: dict[str, str] = {}
    for m in _MISSPELT_RX.finditer(cv):
        word = m.group(1)
        fix = MISSPELT[word.lower()]
        out[word] = fix.capitalize() if word[0].isupper() else fix
    for m in _CANON_RX.finditer(cv):
        written = m.group(1)
        key = re.sub(r"\s", "", written.lower())
        right = ALIASES.get(" ".join(written.lower().split())) or _CANON_BY_KEY.get(key)
        if right and written != right and not (written.isupper() and len(written) > 3):
            out[written] = right
    for m in _REPEAT_RX.finditer(cv):
        if m.group(1).lower() not in ("that", "had", "is", "do"):
            out[m.group(0)] = m.group(1)
    return list(out.items())[:8]


MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)"
DATE_STYLES = {
    "Jun 2024": re.compile(r"\b" + MONTH + r"\.?\s+'?\d{2,4}\b", re.I),
    "June 2024": re.compile(
        r"\b(?:january|february|march|april|june|july|august|september|october|november|december)\s+\d{4}\b", re.I
    ),
    "06/2024": re.compile(r"(?<![\d/])(?:0?[1-9]|1[0-2])[/-](?:20)?\d{2}(?![\d/])"),
}


def date_styles(lines: list[str]) -> dict[str, str]:
    """The date styles a CV uses, each with one line as an example; birth dates are left out."""
    found: dict[str, str] = {}
    for line in lines:
        if re.search(r"\bbirth|\bd\.?o\.?b\b", line, re.I):
            continue
        for style, rx in DATE_STYLES.items():
            if style not in found and rx.search(line):
                found[style] = line
    if "June 2024" in found and "Jun 2024" in found and found["June 2024"] == found["Jun 2024"]:
        del found["Jun 2024"]  # "June 2024" also matches the short pattern
    return found
