"""Screening CVs against a job description: which of the employer's requirements each CV shows, with quotes.

It sorts CVs by the requirements the employer chose, and nothing else. It never reads or uses a person's name,
gender, age, photo, religion, caste, marital status or address, and it never rejects anyone: people decide.
CVs are read in memory and never stored or logged.
"""

from __future__ import annotations

import csv
import io
import json
import re
import time
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from pydantic import BaseModel, Field, computed_field
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from offerseal import followup, jobpost
from offerseal.extract import ExtractError, OcrUnavailable, extract, page_text, read_docx, read_text, sniff
from offerseal.jobpost import BULLET
from offerseal.text import normalise

MAX_CVS = 20
MAX_CV_BYTES = 2 * 1024 * 1024
MAX_CV_PAGES = 10
MAX_OCR_CVS = 5  # photos and scans are read with OCR, a few seconds each
BUDGET_SECONDS = 60.0  # one screening stops reading new CVs after this; the rest are listed to screen again
MAX_TERMS = 40
MAX_TERM_LEN = 60
MAX_OPTIONS = 12  # in one either-or requirement

CGPA_AFTER = re.compile(r"\b(?:c\.?g\.?p\.?a|cpi|gpa|sgpa)\b[^\d\n]{0,25}?(\d{1,2}(?:\.\d{1,2})?)", re.IGNORECASE)
CGPA_BEFORE = re.compile(
    r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:/\s*10(?:\.0)?\s*)?\+?\s*(?:c\.?g\.?p\.?a|cpi|gpa)\b", re.IGNORECASE
)


@dataclass(frozen=True)
class Term:
    name: str
    pattern: re.Pattern[str]
    kind: str  # skill, degree, custom or any (one of several)
    implied_by: tuple[str, ...] = ()
    body: str = ""


def _rx(aliases: list[str], exact: bool) -> str:
    parts = sorted({re.escape(a).replace(r"\ ", r"\s+") for a in aliases}, key=len, reverse=True)
    return ("(?:" if exact else "(?i:") + "|".join(parts) + ")"


LANGUAGE = (
    r"(?:C\+\+|C#|Java\b|[Pp]ython|Go\b|Golang|Rust|Java[Ss]cript|Type[Ss]cript|Scala|Kotlin|Swift|Ruby|PHP|SQL|R\b|MATLAB|"
    r"Perl|Julia|Bash|HTML|Node)"
)


def _listed(name: str) -> str:
    """C, Go and R are too short to look for anywhere, so they count only in a list: before another language, or
    after a comma, a slash, "and" or "or" and at the end of an item."""
    glue = r"\s*(?:,|/|\||&|\bor\b|\band\b)\s*(?:(?:and|or)\s+)?"
    after = r"(?=\s*(?:[,;/|)(•]|\n|\Z|\.(?:\s|\Z)|\bor\b|\band\b(?!\s+D\b)))"
    return rf"(?:{name}(?={glue}{LANGUAGE})|(?:(?<=[,/|] )|(?<=[,/|])|(?<=\bor )|(?<=\band )){name}{after})"


def _pattern(aliases: list[str], exact: bool) -> re.Pattern[str]:
    return _compile(_rx(aliases, exact))


def _compile(body: str) -> re.Pattern[str]:
    return re.compile(r"(?<![\w+#])" + body + r"(?![\w+#]|\.\w)")


@cache
def vocabulary() -> dict[str, Term]:
    """Every skill and degree, keyed by its name and each of its spellings in lower case."""
    data = json.loads(files("offerseal.data").joinpath("skills.json").read_text(encoding="utf-8"))
    implied: dict[str, list[str]] = {}
    for entry in data["skills"]:
        for target in entry.get("implies", []):
            implied.setdefault(target, []).append(entry["name"])
    out: dict[str, Term] = {}
    for kind, entries in (("skill", data["skills"]), ("degree", data["degrees"])):
        for entry in entries:
            body = _rx(entry["aliases"], entry.get("exact", False))
            if "capitals" in entry:
                body = f"(?:{body}|{_rx(entry['capitals'], exact=True)})"
            if "listed" in entry:
                body = f"(?:{body}|{_listed(entry['listed'])})"
            term = Term(entry["name"], _compile(body), kind, tuple(implied.get(entry["name"], ())), body)
            for spelling in [entry["name"], *entry["aliases"]]:
                out.setdefault(spelling.lower(), term)
    return out


def known() -> list[Term]:
    return list({t.name: t for t in vocabulary().values()}.values())


def term_for(text: str) -> Term | None:
    """A requirement typed by the employer: a known skill if it is one, else the words themselves."""
    text = " ".join(text.split()).strip(" ,;")
    parts = [p for p in re.split(r"\s+or\s+", text[: MAX_TERM_LEN * 4], flags=re.IGNORECASE) if p.strip()][:MAX_OPTIONS]
    text = " or ".join(p[:MAX_TERM_LEN] for p in parts)
    if not text or not any(c.isalnum() for c in text):
        return None
    hit = vocabulary().get(text.lower()) or vocabulary().get(text.lower().rstrip("."))
    if hit:
        return hit
    if len(parts) > 1:  # "B.Tech / B.E. or BCA": any one of them will do
        terms = [term_for(p) for p in parts]
        bodies = [t.body or _rx([t.name], exact=False) for t in terms if t]
        implied = tuple(n for t in terms if t for n in t.implied_by)
        return Term(text, _compile("(?:" + "|".join(bodies) + ")"), "any", implied)
    return Term(text, _pattern([text], exact=False), "custom", body=_rx([text], exact=False))


# ---- the job description -----------------------------------------------------------------------


class Requirements(BaseModel):
    must: list[str] = Field(default_factory=list)
    nice: list[str] = Field(default_factory=list)
    min_cgpa: float | None = None
    duties: list[str] = Field(default_factory=list)  # the job's work, matched with CV lines by meaning (optional)
    mentioned: list[str] = Field(default_factory=list)  # nice-to-haves the post only names in passing, not as a wish
    left_out: list[str] = Field(default_factory=list)  # requirements refused: about a person, not the job


def _min_cgpa(text: str) -> float | None:
    for rx in (CGPA_AFTER, CGPA_BEFORE):
        for m in rx.finditer(text):
            value = float(m.group(1))
            if 4 <= value <= 10:
                return value
    return None


JOINERS = {"/", "|", "or", "either", "or either"}
LIST_GLUE = {"", ",", "/", "|", "or", "and", "&", ", or", ", and", "and/or", "("}
LISTED_WORD = re.compile(r"^\s*,\s*[\w.+#-]{1,20}\s*,\s*(?:(?:and|or)\s+)?$")  # ", Perl, ": a skill we don't know


def _joined(gap: str) -> bool:
    """The words between two skills say either will do: "/", "|" or "or". Plain string work: no regex to stall."""
    return len(gap) <= 24 and " ".join(gap.replace(",", " ").split()).lower() in JOINERS


def _same_list(gap: str) -> bool:
    """The words between two skills are only commas, slashes and joining words: they are items of one list."""
    return len(gap) <= 28 and (" ".join(gap.lower().split()) in LIST_GLUE or bool(LISTED_WORD.match(gap)))


def _one_of(line: str, run: list[tuple[int, int, list[Term]]]) -> bool:
    """Whether a list of skills asks for any one of them: "at least one language (C++, Python, Java)", or
    "Java, Python or Go". A list of unlike things ("JavaScript, React, SQL") asks for each, unless it says any."""
    names = [t.name for _, _, terms in run for t in terms]
    before, after = line[max(0, run[0][0] - 70) : run[0][0]], line[run[-1][1] : run[-1][1] + 25]
    if re.search(
        r"\b(?:any|at\s+least)\s+(?:one|1|two|2)\b|\bone\s+(?:or\s+more|of)\b|\bany\s+of\b|\beither\b", before, re.I
    ):
        return True
    if not jobpost.family(names):
        return False
    either = any(_joined(line[a[1] : b[0]]) or " or " in line[a[1] : b[0]] for a, b in zip(run, run[1:], strict=False))
    said = jobpost.ANY_ONE.search(before) or jobpost.EXAMPLES.search(before) or jobpost.EXAMPLES.search(after)
    return either or bool(said) or bool(jobpost.OUR_STACK.search(line))


def _line_terms(line: str, terms: list[Term]) -> list[str]:
    """The requirements in one line. Skills joined by "or" or "/" are one either-or requirement ("Power BI or
    Tableau"), and so are a list the line asks one of ("any one of Java, Python, Go") and degrees named together
    ("B.Tech, BCA or MCA"). Subjects of a degree ("in Computer Science or Statistics") aren't skills."""
    fields = [m.span("fields") for m in jobpost.STUDY.finditer(line)]
    teams = bool(jobpost.WITH_TEAMS.search(line))
    hits = sorted(
        (
            (m.start(), m.end(), t)
            for t in terms
            if (m := t.pattern.search(line))
            and not (t.kind == "skill" and any(a <= m.start() < b for a, b in fields))
            and not (teams and t.name in jobpost.TEAM_NAMES)
            and not (t.name == "OOP" and re.match(r"\s*(?:programming\s+)?languages?\b", line[m.end() :], re.I))
        ),
        key=lambda h: h[0],
    )
    groups: list[tuple[int, int, list[Term]]] = []
    for start, end, term in hits:
        if groups and start < groups[-1][1]:  # the same words as the previous match: "C/C++" is C or C++
            first, last, found = groups[-1]
            groups[-1] = (first, max(last, end), [*found, term])
        else:
            groups.append((start, end, [term]))
    runs: list[list[tuple[int, int, list[Term]]]] = []
    for group in groups:
        if runs and _same_list(line[runs[-1][-1][1] : group[0]]):
            runs[-1].append(group)
        else:
            runs.append([group])
    options: list[list[Term]] = []
    for run in runs:
        if len(run) > 1 and all(t.kind == "skill" for _, _, ts in run for t in ts) and _one_of(line, run):
            options.append([t for _, _, ts in run for t in ts])
            continue
        for i, (start, _, found) in enumerate(run):
            if i and _joined(line[run[i - 1][1] : start]):
                options[-1].extend(found)
            else:
                options.append(list(found))
    degrees = [t for g in options for t in g if t.kind == "degree"]
    out = []
    for group_terms in options:
        if len(degrees) > 1 and all(t.kind == "degree" for t in group_terms):
            continue
        out.append(" or ".join(dict.fromkeys(t.name for t in group_terms[:MAX_OPTIONS])))
    if len(degrees) > 1:
        out.append(" or ".join(dict.fromkeys(t.name for t in degrees)))
    return out


def _options(name: str) -> set[str]:
    return set(name.split(" or "))


def _tidy(names: list[str], have: list[str]) -> list[str]:
    """Each requirement once. "Python or Java" goes when Python is asked for by itself anyway."""
    names = [n for n in dict.fromkeys(names) if n not in have]
    alone = {n for n in [*names, *have] if " or " not in n}
    sets = [_options(h) for h in have]
    return [n for n in names if not (" or " in n and _options(n) & alone) and not any(_options(n) <= h for h in sets)]


def parse_jd(text: str) -> Requirements:
    """The skills and degrees a job description asks for, split into must-haves and nice-to-haves.

    Each line belongs to a part of the post (jobpost.py). The title and the requirements are must-haves. "Nice to
    have:", "preferred" and "a plus" are nice-to-haves. When the post lists its requirements, a skill named only in
    the duties or the introduction is a nice-to-have too. The company's story, benefits and legal text are left out."""
    post = jobpost.lines(normalise(text))
    terms = known()
    found: list[tuple[str, str]] = []  # (part, requirement)
    for part, line, _ in post:
        if part == "skip":
            continue
        for sentence in re.split(r"(?<=[.;!?])\s+", line):
            where = part
            if jobpost.NICE.search(sentence):
                where = "nice"
            elif part != "title" and jobpost.OUR_STACK.search(sentence):
                where = "stack"
            found.extend((where, name) for name in _line_terms(sentence, terms))
    listed = any(part == "must" for part, _ in found)
    musts = ("title", "must") if listed else ("title", "must", "duties", "intro")
    must = _tidy([name for part, name in found if part in musts], [])[:MAX_TERMS]
    wished = [name for part, name in found if part == "nice"]
    passing = [n for part, n in found if part not in musts and part != "nice" and n not in jobpost.TEAM_NAMES]
    nice = _tidy([*wished, *passing], must)[:MAX_TERMS]
    asked = "\n".join(line for part, line, _ in post if part != "skip")
    return Requirements(
        must=must, nice=nice, min_cgpa=_min_cgpa(asked), mentioned=[n for n in nice if n not in set(wished)]
    )


# Who a person is, not what they can do: never something to rank CVs on (India's laws and plain fairness).
PERSONAL_TRAIT = re.compile(
    r"\b(?:male|female|gender|boys?|girls?|men|women|man|woman|ladies|gents|age[ds]?|years?\s+old|below\s+\d\d|"
    r"under\s+\d\d|young|married|unmarried|marital|religion|hindu|muslim|christian|sikh|jain|buddhist|"
    r"caste|brahmin|photo(?:graph)?s?|height|weight|complexion|good[\s-]looking|looks|pregnan\w*|"
    r"mother\s+tongue|native\s+of|date\s+of\s+birth|d\.?o\.?b)\b",
    re.IGNORECASE,
)


def requirements_from(must: str, nice: str, min_cgpa: str | float | None) -> Requirements:
    """Requirements as the employer edited them: one per line or separated by commas. Requirements about who a
    person is (gender, age, religion, caste, marital status, looks) are left out and listed in `left_out`."""
    left_out: list[str] = []

    def split(value: str) -> list[str]:
        items = [" ".join(i.split()) for i in re.split(r"[\n,;]+", value or "")]
        for item in items:
            if item and PERSONAL_TRAIT.search(item) and not vocabulary().get(item.lower()):
                left_out.append(item[:60])
        kept = [i for i in items if not (PERSONAL_TRAIT.search(i) and not vocabulary().get(i.lower()))]
        out = [t.name for t in (term_for(i) for i in kept) if t]
        return list(dict.fromkeys(out))[:MAX_TERMS]

    musts = split(must)
    cgpa: float | None
    try:
        cgpa = float(min_cgpa) if min_cgpa not in (None, "") else None
    except (TypeError, ValueError):
        cgpa = None
    if cgpa is not None and not 0 < cgpa <= 10:
        cgpa = None
    nices = [n for n in split(nice) if n not in musts]
    return Requirements(must=musts, nice=nices, min_cgpa=cgpa, left_out=list(dict.fromkeys(left_out))[:10])


# ---- reading a CV ------------------------------------------------------------------------------


@dataclass
class CvText:
    text: str
    ocr: bool = False


def _pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractError("The PDF is password-protected.")
        return "\n".join(page_text(page) for page in reader.pages[:MAX_CV_PAGES])
    except ExtractError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, AttributeError, RecursionError, OSError) as exc:
        raise ExtractError("The PDF could not be read.") from exc


def cv_text(data: bytes, filename: str = "", *, ocr: bool = True) -> CvText:
    """A CV's text: PDF, Word, text, or a photo or scan read with OCR (only when `ocr` is allowed)."""
    if len(data) > MAX_CV_BYTES:
        raise ExtractError("The file is over 2 MB.")
    kind = sniff(data, filename)
    if kind == "docx":
        return CvText(normalise(read_docx(data).text))
    if kind == "text":
        return CvText(normalise(read_text(data).text))
    if kind == "pdf":
        text = _pdf_text(data)
        if text.strip():
            return CvText(normalise(text))
    elif kind != "image":
        raise ExtractError("Upload CVs as PDF, Word (.docx), text files, or photos or screenshots of them.")
    if not ocr:
        raise ExtractError(f"Only {MAX_OCR_CVS} photos or scanned CVs are read at a time. Upload this one again.")
    try:
        out = extract(data, filename)
    except OcrUnavailable as exc:
        raise ExtractError("This server can't read photos or scans. Upload a PDF saved from Word instead.") from exc
    if not out.text.strip():
        raise ExtractError("No text could be read from this file.")
    return CvText(normalise(out.text), ocr=True)


# ---- screening ---------------------------------------------------------------------------------


class Found(BaseModel):
    name: str
    found: bool
    quote: str | None = None
    via: str | None = None  # the skill that implies it, when the CV names that instead ("MySQL" for SQL)


class Screened(BaseModel):
    label: str
    file: str | None = None
    words: int = 0
    must: list[Found] = Field(default_factory=list)
    nice: list[Found] = Field(default_factory=list)
    cgpa: float | None = None
    cgpa_quote: str | None = None
    cgpa_ok: bool | None = None
    ocr: bool = False  # read from a photo or scan, so small mistakes are possible
    error: str | None = None
    email: str | None = None  # contact details, only when names are shown (not in blind review)
    phone: str | None = None
    same_as: str | None = None  # the label of an earlier CV with the same text: sent twice
    similar_to: str | None = None  # an earlier CV with nearly the same words: the same CV saved again, or edited
    work: list[dict] = Field(default_factory=list)  # each duty with the CV line closest in meaning; not ranked on

    @computed_field  # type: ignore[prop-decorator]  # pydantic's documented pattern
    @property
    def must_found(self) -> int:
        return sum(f.found for f in self.must)

    @computed_field  # type: ignore[prop-decorator]  # pydantic's documented pattern
    @property
    def nice_found(self) -> int:
        return sum(f.found for f in self.nice)

    @computed_field  # type: ignore[prop-decorator]  # pydantic's documented pattern
    @property
    def missing(self) -> list[str]:
        return [f.name for f in self.must if not f.found]


class Screening(BaseModel):
    requirements: Requirements
    results: list[Screened]
    note: str = (
        "Sorted by how many of your requirements each CV mentions, with quotes. It doesn't judge people: a CV can "
        "list a skill someone lacks, or miss one they have. Read the CVs before you decide, and never reject "
        "anyone on this list alone. OfferSeal ignores names, gender, age, photos, religion, caste, marital status "
        "and addresses."
    )


def _quote(text: str, start: int, end: int) -> str:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line = text[line_start : line_end if line_end != -1 else len(text)].strip()
    if len(line) <= 160:
        return line
    left = max(0, start - line_start - 70)
    return ("…" if left else "") + line[left : left + 160].strip() + "…"


def _find(term: Term, text: str) -> Found:
    m = term.pattern.search(text)
    if m:
        return Found(name=term.name, found=True, quote=_quote(text, m.start(), m.end()))
    for name in term.implied_by:
        other = vocabulary().get(name.lower())
        if other and (m := other.pattern.search(text)):
            return Found(name=term.name, found=True, quote=_quote(text, m.start(), m.end()), via=other.name)
    return Found(name=term.name, found=False)


def _cv_cgpa(text: str) -> tuple[float | None, str | None]:
    for rx in (CGPA_AFTER, CGPA_BEFORE):
        for m in rx.finditer(text):
            value = float(m.group(1))
            if 0 < value <= 10:
                return value, _quote(text, m.start(), m.end())
    return None, None


def screen_text(text: str, req: Requirements, label: str, file: str | None = None, *, ocr: bool = False) -> Screened:
    terms = {t.name: t for t in (term_for(n) for n in [*req.must, *req.nice]) if t}
    out = Screened(label=label, file=file, words=len(re.findall(r"\w+", text)), ocr=ocr)
    out.must = [_find(terms[n], text) for n in req.must if n in terms]
    out.nice = [_find(terms[n], text) for n in req.nice if n in terms]
    if req.min_cgpa is not None:
        out.cgpa, out.cgpa_quote = _cv_cgpa(text)
        out.cgpa_ok = None if out.cgpa is None else out.cgpa >= req.min_cgpa
    return out


def rank(results: list[Screened]) -> list[Screened]:
    """Most must-haves first, then most nice-to-haves; CVs that couldn't be read go last. Ties keep upload order."""
    return sorted(results, key=lambda r: (r.error is not None, -r.must_found, -r.nice_found, r.cgpa_ok is False))


def duties_from(text: str) -> list[str]:
    """The job's work as edited on the form: one duty a line, at most 10."""
    out = [" ".join(line.split())[:200] for line in text.splitlines() if len(line.split()) >= 3]
    return list(dict.fromkeys(out))[:10]


def _work(text: str, duties: list[str], encode) -> list[dict]:
    """Each duty with the CV line closest in meaning: {"duty", "line" or None, "band": close/related/none}."""
    from offerseal import meaning

    lines = [line for line in (BULLET.sub("", raw).strip() for raw in text.splitlines()) if len(line.split()) >= 4]
    out = []
    for duty, line, score in meaning.closest(duties, lines, encode):
        band = "close" if score >= meaning.CLOSE else "related" if score >= meaning.RELATED else "none"
        out.append({"duty": duty, "line": line[:200] if band != "none" else None, "band": band})
    return out


NEARLY_SAME = 0.9  # share of words in common (of either CV's words) that marks the same CV saved again
MIN_WORDS_TO_COMPARE = 40  # short CVs share too many words by chance


def _word_set(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+(?:[.+#][a-z0-9]+)*", text))


def _nearly_same(text: str, earlier: list[tuple[str, frozenset[str]]]) -> str | None:
    """The first earlier CV sharing nearly all its words with this one (a PDF and a Word copy, or a small edit)."""
    words = _word_set(text)
    if len(words) < MIN_WORDS_TO_COMPARE:
        return None
    for label, other in earlier:
        if len(other) >= MIN_WORDS_TO_COMPARE and len(words & other) / max(len(words), len(other)) >= NEARLY_SAME:
            return label
    return None


def screen(
    cvs: list[tuple[str, bytes]],
    req: Requirements,
    *,
    blind: bool = False,
    encode=None,
    budget: float = BUDGET_SECONDS,
    clock=time.monotonic,
) -> Screening:
    """Screen CVs given as (file name, bytes). With blind, file names are replaced by "CV 1", "CV 2"...
    `encode` (meaning.encoder()) also matches the job's duties with each CV's lines by meaning, shown but not
    used for the order, which stays on the stated requirements only."""
    results = []
    scans = 0
    seen: dict[str, str] = {}
    near: list[tuple[str, frozenset[str]]] = []  # each CV's words, to spot the same CV saved again
    started = clock()
    for i, (name, data) in enumerate(cvs[:MAX_CVS], start=1):
        label = f"CV {i}" if blind else (name or f"CV {i}")
        if clock() - started > budget:  # partial results beat a timed-out page
            results.append(
                Screened(
                    label=label,
                    file=None if blind else name,
                    error="Not read: this screening reached its time limit. Screen this CV again with fewer files.",
                )
            )
            continue
        try:
            read = cv_text(data, name, ocr=scans < MAX_OCR_CVS)
            scans += read.ocr
            result = screen_text(read.text, req, label, None if blind else name, ocr=read.ocr)
            key = " ".join(read.text.lower().split())
            if key and key in seen:
                result.same_as = seen[key]
            else:
                result.similar_to = _nearly_same(key, near)
            seen.setdefault(key, label)
            near.append((label, _word_set(key)))
            if encode is not None and req.duties:
                try:
                    result.work = _work(read.text, req.duties, encode)
                except Exception:  # noqa: BLE001 - the meaning model is extra
                    result.work = []
            if not blind:
                found = followup.contacts(read.text)
                result.email = next(iter(found["Email"]), None)
                result.phone = next(iter(found["Phone"]), None)
            results.append(result)
        except ExtractError as exc:
            results.append(Screened(label=label, file=None if blind else name, error=str(exc)))
    return Screening(requirements=req, results=rank(results))


def csv_rows(screening: Screening) -> list[list[str]]:
    """The shortlist as rows for a spreadsheet, first row the headings."""
    req = screening.requirements
    rows = [
        [
            "Rank",
            "CV",
            "Must-haves",
            "Nice-to-haves",
            "CGPA",
            "Missing must-haves",
            "Email",
            "Phone",
            "Note",
            "Your decision",
            "Your notes",
        ]
    ]
    for i, r in enumerate(screening.results, start=1):
        rows.append(
            [
                str(i),
                r.label,
                f"{r.must_found}/{len(req.must)}" if not r.error else "",
                f"{r.nice_found}/{len(req.nice)}" if not r.error else "",
                "" if r.cgpa is None else f"{r.cgpa:g}",
                "; ".join(r.missing),
                r.email or "",
                r.phone or "",
                r.error
                or (f"Same text as {r.same_as}" if r.same_as else "")
                or (f"Nearly the same text as {r.similar_to}" if r.similar_to else "")
                or ("Read from a photo or scan" if r.ocr else ""),
                "",  # filled in the browser from the page's decision and notes fields; never sent
                "",
            ]
        )
    return rows


def _cell(value: str) -> str:
    """A spreadsheet cell that can't run as a formula (a file named "=HYPERLINK(...)" stays text)."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def csv_text(screening: Screening) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    for row in csv_rows(screening):
        writer.writerow([_cell(c) for c in row])
    return out.getvalue()


@cache
def samples() -> dict:
    """A synthetic job description and CVs, for trying the screener without real files."""
    return json.loads(files("offerseal.data").joinpath("screen_samples.json").read_text(encoding="utf-8"))


def sample_cvs() -> list[tuple[str, bytes]]:
    return [(c["file"], c["text"].encode("utf-8")) for c in samples()["cvs"]]
