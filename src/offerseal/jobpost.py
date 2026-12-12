"""Reading a job post: which part of it each line belongs to, and which words are only about the employer.

Real posts are mostly not requirements: they open with the company's story and end with benefits, privacy and equal
opportunity text. A skill named there ("MongoDB is built for change") is not a skill the job asks for. So every line
gets a part: title, intro, duties, must, nice or skip. Pure: no network, no files.
"""

from __future__ import annotations

import re
from typing import NamedTuple

BULLET = re.compile(r"^[\s•●▪◦\-–—*·>]+")
MAX_HEADING_WORDS = 11
S = r"['’]?"  # "you'll", "you’ll" and "youll"

THIS_JOB = (
    r"(?:(?:the|this|our|your)\s+)?(?:roles?|jobs?|positions?|internships?|opportunity|program(?:me)?|work)\b"
    r"|(?:the|this|your)\s+team\b"
)
# The company's own story, what it offers, and the legal text: nothing here is asked of the candidate.
SKIP = re.compile(
    r"^(?:about\s+(?!" + THIS_JOB + r"|you\b|yourself\b|the\s+candidate)\S|who\s+we\s+are\b|"
    r"our\s+(?:company|mission|vision|story|values|culture|technology|commitment|communit|benefits|offices?|locations?)|"
    r"why\s+\S|life\s+at\b|working\s+at\b|inclusion\b|diversity\b|compliance\b|"
    r"what\s+(?:we\s+(?:offer|provide|can\s+offer)|makes\b|you"
    + S
    + r"(?:\s+wi)?(?:ll)?\s+(?:get|find|receive|gain|enjoy)\b)|"
    r"what"
    + S
    + r"s\s+in\s+it\b|(?:perks|benefits)\b|compensation\b|(?:hourly|base|monthly)?\s*(?:salary|pay|stipend)\b|"
    r"(?:equal|eeo)\b|[\w\s]{0,30}accommodations?\b|privacy\b|data\s+privacy\b|disclaimer\b|legal\b|please\s+note\b|important\s+note|"
    r"additional\s+information\b|how\s+to\s+apply\b|(?:the\s+)?(?:application|hiring|interview|selection)\s+(?:process|limits?)\b|"
    r"(?:available\s+)?(?:locations?|terms)\b|follow\s+us\b|connect\s+with\s+us\b|relocation\b|in-?office\b|notification\b)",
    re.I,
)
DUTIES = re.compile(
    r"^(?:(?:key|your|main|core|job|role|primary)?\s*(?:responsibilities|duties|accountabilities)\b|job\s+(?:description|summary)\b|"
    r"role\s+(?:overview|summary|description)\b|overview\b|about\s+(?:"
    + THIS_JOB
    + r")|the\s+(?:role|work|opportunity|impact)\b|"
    r"what\s+(?:you"
    + S
    + r"(?:\s+wi)?(?:ll)?|the\s+\w+\s+will|interns)\s+(?:do|be\s+doing|work|build|own|learn|contribute|help|take)\b|"
    r"(?:your|day[\s-]to[\s-]day)\b|in\s+this\s+(?:role|internship)\b|you\s+(?:will|" + S + r"ll)\s*:?$|"
    r"as\s+an?\s+[\w\s/-]{3,50},?\s+you"
    + S
    + r"(?:\s+wi)?(?:ll)\b|(?:some\s+)?(?:past|sample|example)\s+(?:intern\s+)?projects?\b|"
    r"(?:[\w\s]{0,20}\s)?responsibilities\b)",
    re.I,
)
NICE = re.compile(
    r"nice[\s-]to[\s-]have|good[\s-]to[\s-]have|\bpreferred\b|\bpreferabl[ey]\b|\bdesirable\b|\bbonus\b|"
    r"\bplus\b|added advantage|\badvantageous\b|\boptional\b|\bwould be great\b|\bextra credit\b|\bideally\b|"
    r"\bpossibly\b",
    re.I,
)
MUST = re.compile(
    r"\brequire(?:d|ments?)\b|must[\s-]have|\bmandatory\b|\bqualifications?\b|\beligib(?:ility|le)\b|\bskills?\b|"
    r"\bwhat (?:you|we)\b|\bwho you are\b|\byou(?:['’]ll)? (?:have|bring|will need|need)\b|\babout you\b|"
    r"\btech(?:nical)? stack\b|"
    r"\bwe(?:['’]re| are)? look(?:ing)? for\b|\bwho can apply\b|\bideal candidate\b|\bexperience\b",
    re.I,
)
# Single lines of company or legal text, wherever they are.
BOILERPLATE = re.compile(
    r"\bequal\s+(?:employment\s+)?opportunit|\bwithout\s+regard\s+to\b|\breasonable\s+accommodation|\bprivacy\s+(?:notice|policy)\b|"
    r"\bour\s+(?:customers|mission|clients|investors)\b|\bheadquartered\b|\btrusted\s+by\b|\bfounded\s+in\b|"
    r"\b(?:is|are)\s+(?:an?|the)\s+(?:[\w-]+\s+){0,4}(?:compan(?:y|ies)|startup|start-up|leader|platform|firm|provider|agency)\b|"
    r"\bwe\s+help\b|^at\s+(?-i:[A-Z])[\w.&]*(?:\s+(?-i:[A-Z])[\w.&]*)?,\s|\bfollow\b[^.\n]{0,60}\b(?:linkedin|youtube|instagram|twitter)\b|"
    r"\blinkedin\b[^.\n]{0,40}\b(?:instagram|twitter|youtube|facebook)\b|\bfortune\s+\d+|"
    r"\b(?:due\s+to\s+the\s+)?(?:high\s+)?volume\s+of\s+applications\b",
    re.I,
)

# Employers whose name is also a skill people list. In their own posts the name is the employer, not a requirement.
EMPLOYERS = [
    "Figma",
    "MongoDB",
    "SAP",
    "Salesforce",
    "GitHub",
    "GitLab",
    "Docker",
    "Redis",
    "Tableau",
    "Canva",
    "HubSpot",
    "Zoho",
    "Tally",
    "Postman",
    "Oracle",
    "ARM",
    "Arm",
    "Red Hat",
    "Adobe",
    "Google",
    "Microsoft",
    "Amazon Web Services",
    "AWS",
    "Cypress",
    "Elastic",
    "Confluent",
    "Databricks",
    "Snowflake",
]


class Line(NamedTuple):
    part: str  # title, intro, duties, must, nice or skip
    text: str
    heading: bool = False


def _heading_part(text: str) -> str | None:
    """The part a heading starts, or None when it isn't one OfferSeal knows."""
    if SKIP.search(text):
        return "skip"
    if DUTIES.search(text):
        return "duties"
    if NICE.search(text):
        return "nice"
    return "must" if MUST.search(text) else None


def _is_heading(text: str, bulleted: bool) -> bool:
    words = len(text.split())
    if text.endswith(":"):
        return words <= MAX_HEADING_WORDS + 4
    if bulleted or ":" in text or text[-1] in ".,;!" or not text[0].isupper() and not text[0].isdigit():
        return False
    return words <= 5 or (words <= MAX_HEADING_WORDS and bool(SKIP.search(text) or DUTIES.search(text)))


def is_employer(name: str, text: str) -> bool:
    """Whether the post is by this company: "About Figma", "At Figma, we", "Figma is an equal opportunity..."."""
    n = re.escape(name)
    return bool(
        re.search(
            rf"\b(?:about|join(?:ing)?|at|life at|why|inside|welcome to)\s+{n}\b(?!\s+(?:skills?|experience|knowledge))"
            rf"(?!\s*(?:,|/|and|or)\s*[A-Z])|"
            rf"\b{n}(?:['’]s)?\s+(?:is|was)\s+(?:an?\s+(?!plus|must|bonus|requirement|big\s+plus|added|advantage)|"
            rf"the\s+(?!main|primary)|proud|committed|built|growing|looking|hiring)|"
            rf"\b{n},?\s+(?:Inc|Labs|Ltd|Limited|Pvt|Corporation)\b",
            text,
            re.I if len(name) > 3 else 0,
        )
    )


# GitHub named as a place or a product, not as the skill: "GitHub Copilot", "your GitHub profile".
GITHUB_PLACE = re.compile(
    r"\bGit(?:Hub|Lab)\b(?=\s+(?:Copilot|repositor|profile|links?\b|account|portfolio|pages?\b|stars?\b))"
)


def _without_employer(text: str) -> str:
    """The post with the employer's own name blanked out, unless a line asks for experience with it."""
    text = GITHUB_PLACE.sub(" ", text)
    for name in EMPLOYERS:
        if name in text and is_employer(name, text):
            asked = re.compile(
                rf"(?:experience|knowledge|familiar\w*|proficien\w*|skills?|hands[\s-]on)\b[^.\n]{{0,40}}\b{re.escape(name)}\b",
                re.I,
            )
            text = "\n".join(
                line if asked.search(line) else re.sub(rf"\b{re.escape(name)}\b", " ", line)
                for line in text.split("\n")
            )
    return text


def lines(text: str) -> list[Line]:
    """Every line of a job post with its part. `text` is already normalised."""
    out: list[Line] = []
    part = "intro"
    for raw in _without_employer(text).split("\n"):
        line = BULLET.sub("", raw).strip()
        if not line:
            continue
        bulleted = bool(re.match(r"\s*[•●▪◦\-–—*·>]", raw))
        if not out:
            out.append(Line("title" if len(line.split()) <= 14 and not line.endswith(".") else "intro", line))
            part = _heading_part(line) or "intro" if line.endswith(":") else part
            continue
        if _is_heading(line, bulleted):
            found = _heading_part(line)
            if found:
                part = found
            elif line.endswith(":") and part == "skip":
                part = "duties"  # a new heading ends the company's part
            out.append(Line(part, line, True))
            continue
        label, colon, rest = line.partition(":")
        own = _heading_part(label) if colon and rest.strip() and len(label.split()) <= 5 else None
        if BOILERPLATE.search(line):
            own = "skip"
        out.append(Line(own or part, line))
    if not any(x.part in ("must", "nice", "duties", "intro", "title") and len(x.text.split()) > 1 for x in out[1:]):
        return [x._replace(part="must") if x.part == "skip" else x for x in out]  # nothing else to read
    return out


def wanted(text: str) -> str:
    """The post without the company's story, benefits and legal text: what the job itself says."""
    return "\n".join(x.text for x in lines(text) if x.part != "skip")


# ---- one of several ---------------------------------------------------------------------------------------------

FAMILIES = [
    frozenset(
        [
            "Python",
            "Java",
            "JavaScript",
            "TypeScript",
            "C",
            "C++",
            "C#",
            "Go",
            "Rust",
            "Kotlin",
            "Swift",
            "PHP",
            "Ruby",
            "R",
            "MATLAB",
            "Scala",
            "Bash",
            "Node.js",
        ]
    ),
    frozenset(["AWS", "Azure", "Google Cloud"]),
    frozenset(["MySQL", "PostgreSQL", "Oracle Database", "SQL Server", "SQLite", "MongoDB"]),
    frozenset(["Power BI", "Tableau", "Excel"]),
    frozenset(["TensorFlow", "PyTorch", "scikit-learn"]),
    frozenset(["React", "Angular", "Vue", "Next.js"]),
    frozenset(["Django", "Flask", "FastAPI", "Spring Boot", "Express", ".NET", "Node.js"]),
    frozenset(["Android", "iOS", "Flutter", "React Native"]),
]
# "any one of", "at least one", "one or more": whatever the list, one of it is enough.
ANY_ONE = re.compile(
    r"\b(?:any\s+(?:one\s+)?of|one\s+(?:[\w-]+\s+){0,3}(?:language|framework|cloud|database|tool)|any\s+(?:one|two|programming|modern|major|object)|at\s+least\s+(?:one|1|two|2)|one\s+(?:or\s+more|of)|"
    r"either|an?\s+(?:[\w-]+\s+){0,3}(?:language|framework|cloud|database|tool)\b)",
    re.I,
)
# "such as", "e.g.", "etc.": examples, so one of them is enough when they are the same kind of thing.
EXAMPLES = re.compile(
    r"\b(?:such\s+as|e\.?\s?g\b|for\s+example|like|including)|\betc\b|\bor\s+(?:similar|equivalent|comparable|others?)\b",
    re.I,
)
# What the company uses, not what it asks for.
OUR_STACK = re.compile(
    r"\bwe\s+(?:(?:mostly|mainly|primarily|currently)\s+)?(?:use|work|build|write|code|develop)\b[^.]{0,30}\b(?:in|with|on|use)\b|"
    r"\bwe\s+use\b|\b(?:our|the)\s+(?:tech(?:nology)?\s+)?stack\b|\btechnologies\s+include\b|"
    r"\bwe\s+(?:also\s+)?have\s+teams\b|\bour\s+(?:\w+\s+)?(?:platform|teams?|systems?|products?)\s+(?:is|are|run|runs|build|builds|use|uses)\b",
    re.I,
)
# Teams named as people to work with ("Product, Customer Success, Sales"), not as skills.
WITH_TEAMS = re.compile(
    r"\b(?:work(?:ing)?|partner|collaborat\w*|liais\w*|interact\w*)\b[^.]{0,60}\b(?:with|across)\b|\bstakeholders?\b|"
    r"\bcross[\s-]functional|\bteams?\s*\(|\b(?:recruitment|recruiting|talent|hiring)\s+(?:team|process|agenc|fraud|drive|partner)",
    re.I,
)
TEAM_NAMES = frozenset(("Sales", "Customer Support", "Recruitment", "Accounting", "Digital Marketing", "CRM"))
# "a degree in Computer Science, Statistics or a related field": subjects, not skills.
STUDY = re.compile(
    r"\b(?:degrees?|bachelor\S*|master\S*|ph\.?\s?d\.?|program|majoring|studying|background)\b[^.;\n]{0,60}?\bin\b"
    r"(?P<fields>[^.;\n]*?)(?=\bwith\b|\bplus\b|\band\s+(?:strong|good|solid|experience|knowledge|proficien)|\bor\s+(?:an?\s+)?"
    r"(?:closely\s+)?(?:related|relevant|equivalent|similar)|c\.?g\.?p\.?a|[.;\n]|$)",
    re.I,
)


def family(names) -> bool:
    """Whether all these skills are the same kind of thing: all languages, all clouds, and so on."""
    group = set(names)
    return any(group <= f for f in FAMILIES)
