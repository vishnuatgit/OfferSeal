"""Suggestions worded for the student, made on the server without any AI service.

- strengthen(): a weak CV line rewritten to start with what the student did. It only changes the opening
  ("Responsible for making a website" -> "Created a website"); it never adds a fact, number or skill.
- job_words(): the job's words that a related CV line doesn't use yet, most important first.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import NamedTuple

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
    "fixing": "Fixed",
    "debugging": "Debugged",
    "adding": "Added",
    "updating": "Updated",
    "promoting": "Promoted",
    "editing": "Edited",
    "drafting": "Drafted",
    "scheduling": "Scheduled",
    "monitoring": "Monitored",
    "installing": "Installed",
    "configuring": "Configured",
    "supporting": "Supported",
    "selling": "Sold",
    "presenting": "Presented",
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
    r"dashboard|pipeline|script|model|classifier|page|feature|module|screen)s?\b",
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


# Words in every job post: using them in a CV line says nothing about the work.
GENERIC_WORDS = """
about across alongside amazing become best build builds building code coding collaborate collaborative company
complete contribute contributing create creating culture currently deliver delivering develop developing
development engineer engineering engineers environment every feature features feedback findings first from
full good great grow growing growth handle high impact improve including interest interns intern internship
join keen large learn learning like maintain maintaining manager meaningful mentor month months more need
needs network opportunity other over part participate passion passionate people present problem problems
process product products program project projects pursuing quality quickly real recommendations related review
share ship software solution solutions solve solving start starting study support take task tasks technical
technologies technology teammates things through time together tool tools truly understand various week weeks
while world write writing year years january february march april may june july august september october
november december qualifications what when where which end ends directly guidance senior within
"""
GENERIC = frozenset(GENERIC_WORDS.split())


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


# Words that make a line a job's title: "Software Engineer Intern", "SDE", "Data Analyst".
ROLE = re.compile(
    r"\b(?:engineers?|engineering|developers?|analysts?|scientists?|designers?|managers?|researchers?|administrators?|"
    r"architects?|testers?|consultants?|associates?|executives?|writers?|marketers?|specialists?|technicians?|accountants?|"
    r"recruiters?|programmers?|assistants?|coordinators?|officers?|editors?|interns?|internships?|trainees?|apprentices?|"
    r"sde|sdet|swe|sre|devops)\b",
    re.I,
)
# When, where and for whom: not part of the title. "2027 - Summer Software Engineer Intern, Dublin".
NOT_TITLE = re.compile(
    r"\b(?:20[1-4]\d|summer|winter|spring|fall|autumn|batch|start|immediate|remote|hybrid|on-?site|wfh|"
    r"(?:full|part)[\s-]?time|\d+\s*(?:months?|weeks?)|ph\.?d|master['\u2019]?s|bachelor['\u2019]?s|high\s+school|hiring|"
    r"urgent(?:ly)?|opening|vacancy)\b",
    re.I,
)
INTERN = re.compile(r"\bintern(?:ship)?s?\b", re.I)


def job_title(jd: str) -> str | None:
    """The job's title: a "Role:" line, or the first line of the job description when it reads like one."""
    lines = [line.strip() for line in jd.splitlines() if line.strip()][:6]
    for line in lines:
        m = TITLE_LABEL.match(line)
        if m:
            return _clean_title(m.group(1))
    if not lines or len(lines[0].split()) > 16 or lines[0].endswith(".") or "@" in lines[0]:
        return None
    first = _clean_title(lines[0])
    if 1 <= len(first.split()) <= 7 and (":" not in lines[0] or ROLE.search(first)) and not first.endswith("."):
        return first
    return None


def _clean_title(text: str) -> str:
    """The title alone: the part that names a role, without years, seasons, places and team names."""
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", text)
    parts = [
        " ".join(NOT_TITLE.sub(" ", p).split()).strip(" -\u2013\u2014:&/") for p in re.split(r"\s[-–—|@]\s|,|:", text)
    ]
    parts = [p for p in parts if p]
    for part in parts:
        if ROLE.search(part) and (_core(part) or len(parts) == 1):
            intern = any(INTERN.search(p) for p in parts) and not INTERN.search(part)
            return part + " Intern" if intern else part
    other = next((p for p in parts if _core(p) and not INTERN.search(p)), None)
    if other and any(INTERN.search(p) for p in parts):
        return other + " Intern"  # "PhD Intern, Data Science"
    return parts[0] if parts else ""


def _core(title: str) -> str:
    return " ".join(SENIORITY.sub(" ", title).split()).strip(" -/")


def core_title(title: str) -> str:
    """The title without seniority words: "Junior Data Analyst" -> "Data Analyst"."""
    return _core(title) or title


def headline_title(title: str) -> str:
    """The title as a fresher would write it under their name: "Software Engineering Intern", "Data Analyst"."""
    return core_title(title) + (" Intern" if INTERN.search(title) and _core(title) else "")


SAME_WORD = {
    **dict.fromkeys(("engineer", "engineering"), r"engineer(?:ing)?"),
    **dict.fromkeys(("developer", "development"), r"develop(?:er|ment)"),
    **dict.fromkeys(("analyst", "analysis", "analytics"), r"analy(?:st|sis|tics)"),
    **dict.fromkeys(("scientist", "science"), r"scien(?:tist|ce)"),
    **dict.fromkeys(("backend", "back-end"), r"back[\s-]?end"),
    **dict.fromkeys(("frontend", "front-end"), r"front[\s-]?end"),
    "ml": r"(?:ml|machine\s+learning)",
}


def strong_words(job_line: str, cv_line: str, jd: str, limit: int = 3) -> list[str]:
    """job_words() without names ("Stripe") and the words every job post has: what is left is worth using."""
    out = []
    for word in job_words(job_line, cv_line, jd, limit=20):
        written = re.findall(rf"(?<=[a-z,] ){re.escape(word)}", jd, re.I)
        name = bool(written) and all(w[0].isupper() for w in written)
        if word not in GENERIC and _stem(word) not in GENERIC and not name:
            out.append(word)
    return out[:limit]


def title_in(cv: str, title: str | None) -> str | None:
    """The CV line that names the job's title (without seniority words), if one does. "Software Engineering" and
    "Software Engineer" are the same title."""
    if not title:
        return None
    text = re.sub(r"\bmachine\s+learning\b", "ML", core_title(title), flags=re.I)
    words = [SAME_WORD.get(w.lower(), re.escape(w)) for w in text.split()]
    if not words:
        return None
    # A season or year may stand between them: "CERN openlab Summer Student".
    gap = r"[\s-]+(?:(?:summer|winter|spring|autumn|fall|20\d\d)[\s-]+)?"
    rx = re.compile(r"\b" + gap.join(words) + r"s?\b", re.I)
    return next((line.strip() for line in cv.splitlines() if rx.search(line)), None)


def headline(lines: list[str]) -> str | None:
    """The one-line headline under the CV's name ("Python Developer | Django, SQL"), if it has one."""
    for line in lines[1:5]:
        if re.match(r"(?:professional\s+|career\s+)?(?:summary|profile|objective|about)\b", line, re.I):
            return None  # a paragraph follows, not a headline
        if 2 <= len(line.split()) <= 14 and ROLE.search(line) and not re.search(r"[@\d.;:]|\bseeking\b", line):
            return line
    return None


def level(jd: str, title: str | None) -> str | None:
    """ "senior" or "entry" when the title or the job says so; None otherwise."""
    head = title or ""
    if ENTRY_ROLE.search(head):
        return "entry"  # "Product Manager Intern" is not a senior role
    if SENIOR_ROLE.search(head):
        return "senior"
    return "entry" if ENTRY_ROLE.search(jd[:3000]) else None


class Soft(NamedTuple):
    """A soft skill: how a job asks for it, what in a CV shows it (not only the word itself), and an example."""

    asked: str
    shown: str
    example: str


SOFT = {
    "communication": Soft(
        r"\bcommunicat(?:ion|or|e)\b",
        r"\bcommunicat\w*|\bpresented\b|\bdocumented\b|\bwrote\s+(?:\w+\s+){0,2}(?:docs|documentation|reports?|articles?|"
        r"guides?|posts?)\b|\bblog(?:ged|s)?\b|\btaught\b|\bmentored\b|\bdemonstrated\b|\bdemoed\b",
        "Presented the project to 40 people and wrote its user guide",
    ),
    "teamwork": Soft(
        r"\bteam\s*work\b|\bteam[\s-]player\b|\bcollaborat\w*|\bcross[\s-]functional",
        r"\bteam\s*work|\bcollaborat\w*|\bcross[\s-]functional|\b(?:team|group)\s+of\s+\w+|\bteam\s+(?:lead|project|member)|"
        r"\bled\s+(?:the|a)\s+team|\bwith\s+(?:\w+\s+)?(?:teammates|classmates|developers|engineers)\b",
        "Built the app with a team of 4",
    ),
    "leadership": Soft(
        r"\bleadership\s+(?:skills?|qualit\w+|experience|abilit\w+)|\b(?:demonstrated|strong|proven)\s+leadership|"
        r"\bability\s+to\s+lead\b",
        r"\bleadership\b|\bled\b|\bteam\s+lead|\bheaded\b|\bcaptain\b|\bcoordinator\b|\borgani[sz]ed\b|\bmentored\b",
        "Led a team of 5 for the college fest",
    ),
    "problem solving": Soft(
        r"\bproblem[\s-]solv\w+",
        r"\bproblem[\s-]solving\b|\bsolv(?:e|ed|ing)\b|\bfixed\b|\bdebugg\w+|\breduced\b|\bcut\b|\boptimi[sz]ed\b|"
        r"\bhackathon|\bleetcode\b|\bcodeforces\b",
        "Fixed a slow query, cutting load time to 2 s",
    ),
    "time management": Soft(
        r"\btime\s+management\b|\b(?:meet|tight|manage)\s+deadlines\b",
        r"\btime\s+management\b|\bdeadlines?\b|\bon\s+time\b|\bin\s+\d+\s+(?:days|weeks|months)\b",
        "Delivered the project in 6 weeks, on time",
    ),
    "attention to detail": Soft(
        r"\battention\s+to\s+detail\b|\bdetail[\s-]oriented\b",
        r"\battention\s+to\s+detail\b|\baccura(?:te|cy)\b|\bprecision\b|\btests?\b|\bchecked\b|\bvalidat\w+",
        "Checked 2,000 records for errors",
    ),
    "presentation": Soft(
        r"\bpresentation\s+skills?\b|\bpresent\s+(?:your\s+)?(?:findings|results|insights|work)\b",
        r"\bpresent(?:ation|ations|ed|ing)\b|\bdemonstrated\b|\bdemoed\b",
        "Presented findings to the head of department",
    ),
    "stakeholders": Soft(
        r"\bstakeholder\s+management\b|\bwork\w*\s+(?:\w+\s+)?with\s+(?:clients|stakeholders)\b",
        r"\bstakeholders?\b|\bclients?\b|\bgathered\b",
        "Gathered needs from 3 shop owners",
    ),
    "analytical thinking": Soft(
        r"\banalytical\b",
        r"\banalytical\b|\banaly[sz]\w*|\bevaluated\b|\bcompar(?:ed|ing)\b",
        "Analysed 6 months of sales data to find the best sellers",
    ),
    "adaptability": Soft(
        r"\badaptab\w*|\bfast[\s-]paced\b",
        r"\badaptab\w*|\bfast[\s-]paced\b|\b(?:learnt|learned)\b",
        "Learnt Flask in a week to ship the backend",
    ),
}
# Worth a line in a CV when the job asks; the others are said in every post and show in the work itself.
WORTH_SHOWING = frozenset(
    ("communication", "teamwork", "leadership", "presentation", "stakeholders", "problem solving")
)
SOFT_ASKED = {name: re.compile(soft.asked, re.I) for name, soft in SOFT.items()}
SOFT_SHOWN = {name: re.compile(soft.shown, re.I) for name, soft in SOFT.items()}


def soft_skills(jd: str, cv: str) -> list[tuple[str, str | None, str]]:
    """(soft skill the job asks for, the CV line that shows it or None, an example line) for each."""
    out = []
    for name, rx in SOFT_ASKED.items():
        if rx.search(jd):
            line = next((x.strip() for x in cv.splitlines() if SOFT_SHOWN[name].search(x)), None)
            out.append((name, line, SOFT[name].example))
    return out


# ---- a missing skill, and what the student has that is close to it ----------------------------------------------

# Skills that make another one quick to learn: an honest way to close a gap, instead of "add it".
NEAR = {
    "TypeScript": ["JavaScript"],
    "React": ["JavaScript"],
    "Next.js": ["React", "JavaScript"],
    "Angular": ["TypeScript", "JavaScript"],
    "Vue": ["JavaScript"],
    "Node.js": ["JavaScript"],
    "Express": ["Node.js", "JavaScript"],
    "Django": ["FastAPI", "Flask", "Python"],
    "Flask": ["FastAPI", "Django", "Python"],
    "FastAPI": ["Flask", "Django", "Python"],
    "Spring Boot": ["Java"],
    "Kotlin": ["Java"],
    "Android": ["Kotlin", "Java"],
    "Flutter": ["React Native", "Android"],
    "React Native": ["React", "JavaScript"],
    "C++": ["C"],
    "C#": ["Java", "C++"],
    "R": ["Statistics", "Python"],
    "Pandas": ["Python"],
    "NumPy": ["Python"],
    "scikit-learn": ["Pandas", "Python"],
    "Machine Learning": ["Statistics", "Pandas", "Python"],
    "Deep Learning": ["Machine Learning", "scikit-learn"],
    "PyTorch": ["TensorFlow", "scikit-learn", "NumPy"],
    "TensorFlow": ["PyTorch", "scikit-learn", "NumPy"],
    "NLP": ["Machine Learning", "scikit-learn"],
    "Computer Vision": ["Machine Learning", "scikit-learn"],
    "Generative AI": ["Machine Learning", "REST APIs", "Python"],
    "MySQL": ["PostgreSQL", "SQLite", "SQL"],
    "PostgreSQL": ["MySQL", "SQLite", "SQL"],
    "SQL": ["Excel"],
    "MongoDB": ["PostgreSQL", "MySQL", "SQL"],
    "Redis": ["PostgreSQL", "MySQL"],
    "Power BI": ["Tableau", "Excel"],
    "Tableau": ["Power BI", "Excel"],
    "Excel": ["SQL"],
    "Data Visualization": ["Power BI", "Excel", "Pandas"],
    "ETL": ["SQL", "Pandas"],
    "Big Data": ["SQL", "Pandas"],
    "AWS": ["Google Cloud", "Azure", "Docker", "Linux"],
    "Azure": ["AWS", "Google Cloud", "Docker"],
    "Google Cloud": ["AWS", "Azure", "Docker"],
    "Docker": ["Linux"],
    "Kubernetes": ["Docker"],
    "Terraform": ["AWS", "Docker"],
    "CI/CD": ["Git"],
    "GraphQL": ["REST APIs"],
    "REST APIs": ["FastAPI", "Flask", "Django", "Node.js"],
    "Microservices": ["REST APIs", "Docker"],
    "Automation Testing": ["Python", "Java", "Manual Testing"],
    "UI/UX Design": ["Figma"],
}
# Known by everyone in the field, or shown by a test or an interview: "use it in a project" would be silly advice.
NOT_SHOWN_IN_USE = frozenset(
    [
        "Git",
        "Data Structures and Algorithms",
        "OOP",
        "Operating Systems",
        "Computer Networks",
        "DBMS",
        "System Design",
        "Agile",
        "MS Office",
        "Communication",
        "Hindi",
        "Kannada",
        "Tamil",
        "Telugu",
        "Marathi",
        "Bengali",
        "Malayalam",
        "Driving Licence",
        "Linux",
        "Statistics",
    ]
)


def near(missing: str, have: set[str]) -> str | None:
    """The skill the student has that is closest to a missing one, if any."""
    for name in missing.split(" or "):
        for other in NEAR.get(name, []):
            if other in have:
                return other
    return None


# Which number would make this line stronger, from what the line is about. First match wins.
NUMBERS = [
    (
        r"\b(?:model|classif\w*|predict\w*|detect\w*|forecast\w*|recommend\w*|accuracy)\b",
        "how accurate, and on how many rows?",
    ),
    (r"\b(?:tests?|testing|bugs?|qa)\b", "how many tests or bugs?"),
    (
        r"\b(?:api|apis|backend|server|database|endpoint|microservice)s?\b",
        "how many endpoints or requests, and how fast?",
    ),
    (r"\b(?:dashboards?|reports?|excel|power bi|tableau)\b", "how many reports, and how many people used them?"),
    (r"\b(?:data|dataset|scrap\w*|clean\w*|records|analys\w*)\b", "how many rows or files?"),
    (r"\b(?:automat\w*|script\w*|bot|pipeline)s?\b", "how many hours did it save?"),
    (r"\b(?:website|web app|app|portal|platform|site|game|extension|system)s?\b", "how many users or pages?"),
    (r"\b(?:team|led|organi[sz]ed|event|fest|club|volunteer\w*|taught|mentored)\b", "how many people?"),
    (r"\b(?:sales|marketing|campaign|leads?|customers?|posts?|followers?)\b", "how many, and by how much did it grow?"),
]
_NUMBERS_RX = [(re.compile(rx, re.I), ask) for rx, ask in NUMBERS]


def number_for(line: str) -> str | None:
    """A question whose answer is the number this line needs; None when none fits."""
    return next((ask for rx, ask in _NUMBERS_RX if rx.search(line)), None)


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
_REPEAT_RX = re.compile(r"\b([a-z]{2,})[ \t]+\1\b", re.I)
_SMALL_WORDS = frozenset(
    ["the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "with", "by", "at", "from", "is", "was", "my", "i"]
)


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
        first, second = m.group(0).split()
        # "Sri Sri University" and "Bora Bora" are names; "The the" is a slip.
        name = first[0].isupper() and second[0].isupper() and first.lower() not in _SMALL_WORDS
        if not name and m.group(1).lower() not in ("that", "had", "is", "do"):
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


def one_slip(written: str, right: str) -> bool:
    """Whether a word is a tool's name with one slip: two letters swapped, or one letter wrong, extra or missing."""
    a, b = written.lower(), right.lower()
    if a == b or len(b) < 6 or a[0] != b[0] or abs(len(a) - len(b)) > 1 or not a.isalpha():
        return False
    if sorted(a) == sorted(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 2
    i = next((k for k, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    return len(b) >= 7 and (a[i + 1 :] == b[i + 1 :] or a[i:] == b[i + 1 :] or a[i + 1 :] == b[i:])
