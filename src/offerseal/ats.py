"""The ATS check for students: one CV against one job description, the way a screener and a busy recruiter see it.

Three views, each with the CV's own lines quoted:
- the match: which of the job's skills and degrees the CV shows (the same reading as the employer's screener);
- the 7-second view: what a recruiter sees in the top of the CV on a first look;
- what an ATS can read: sections, contact details, length, and personal details that don't belong.

Then suggestions: what to add (only if true), what to remove, and what to improve. Pure: no network, no files.
The CV is read in memory and never stored or logged.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from offerseal import coach
from offerseal import meaning as sense
from offerseal.screen import BULLET, Requirements, Screened, known, parse_jd, screen_text, term_for
from offerseal.text import EMAIL, PHONE, normalise

TOP_LINES = 15  # the most lines a recruiter reads on a first look
MAX_QUOTES = 3  # example lines quoted for one suggestion

SECTIONS = {
    "Education": re.compile(r"^(?:education|academic|academics|qualifications?)\b", re.I),
    "Skills": re.compile(r"^(?:technical\s+)?skills?\b|^(?:tech(?:nical)?\s+)?(?:stack|tools)\b", re.I),
    "Projects": re.compile(r"^(?:academic\s+|personal\s+|key\s+)?projects?\b", re.I),
    "Experience": re.compile(r"^(?:work\s+|professional\s+)?(?:experience|internships?|employment)\b", re.I),
}
LINK = re.compile(r"\b(?:linkedin\.com/in/|github\.com/)[\w-]+", re.I)

PERSONAL = [
    ("date of birth", re.compile(r"\b(?:date\s+of\s+birth|d\.?o\.?b\.?)\b", re.I)),
    ("gender", re.compile(r"\b(?:gender|sex)\s*[:\-]", re.I)),
    ("marital status", re.compile(r"\bmarital\s+status\b", re.I)),
    ("religion or caste", re.compile(r"\b(?:religion|caste)\s*[:\-]|^[ \t]*category[ \t]*[:\-]", re.I | re.M)),
    ("parents' names", re.compile(r"\b(?:father|mother)'?s\s+name\b", re.I)),
    ("nationality", re.compile(r"\bnationality\s*[:\-]", re.I)),
]
ID_NUMBERS = [
    ("Aadhaar number", re.compile(r"\baadha+r\b[^\n\d]{0,20}\d{4}\s?\d{4}\s?\d{4}\b", re.I)),
    ("PAN", re.compile(r"\bPAN\b[^\n]{0,15}\b[A-Z]{5}\d{4}[A-Z]\b")),
]
DECLARATION = re.compile(r"\bi\s+(?:hereby\s+)?declare\b|^[ \t]*declaration[ \t]*:?[ \t]*$", re.I | re.M)
DECLARE_LINE = re.compile(r"\bi\s+(?:hereby\s+)?declare\b", re.I)
REFERENCES = re.compile(r"\breferences?\s+(?:are\s+)?(?:available|furnished)\s+(?:on|upon)\s+request\b", re.I)
CLICHES = re.compile(
    r"\b(?:hard[\s-]?working|team\s+player|quick\s+learner|go[\s-]getter|self[\s-]motivated|"
    r"challenging\s+(?:position|role|environment|career)|reputed\s+(?:organi[sz]ation|company|firm)|"
    r"esteemed\s+(?:organi[sz]ation|company)|growth\s+of\s+the\s+organi[sz]ation)\b",
    re.I,
)
ADDRESS = re.compile(r"^[ \t]*(?:permanent\s+|residential\s+|home\s+)?address\b|\b\d{3} ?\d{3}[ \t]*$", re.I | re.M)
WEAK_START = re.compile(
    r"^(?:responsible\s+for|worked\s+on|helped(?:\s+in)?|involved\s+in|assisted(?:\s+in)?|participated\s+in|"
    r"was\s+part\s+of|tasks\s+included|duties\s+included)\b",
    re.I,
)
INDIA = re.compile(
    r"\b(?:india|bengaluru|bangalore|mumbai|pune|hyderabad|chennai|delhi|ncr|gurugram|gurgaon|noida|kolkata|"
    r"ahmedabad|kochi|jaipur|chandigarh|indore|coimbatore|bhubaneswar|lpa|lakhs?|crores?|ctc|inr|rs)\b|\u20b9",
    re.I,
)
ABROAD = re.compile(
    r"\b(?:usa|united\s+states|uk|united\s+kingdom|london|berlin|munich|germany|france|paris|singapore|dubai|uae|"
    r"canada|toronto|australia|sydney|melbourne|netherlands|amsterdam|ireland|dublin|europe|japan|tokyo|"
    r"visa\s+sponsorship|work\s+authori[sz]ation|right\s+to\s+work|usd|eur|gbp)\b|[$\u20ac\u00a3]",
    re.I,
)
VISA = re.compile(r"\b(?:visa|sponsorship|work\s+authori[sz]ation|right\s+to\s+work|work\s+permit)\b", re.I)
YEARS = re.compile(r"(?<!\d)(\d{1,2}) ?\+? ?(?:(?:-|\u2013|to) ?\d{1,2} ?\+? ?)?(?:years?|yrs?)\b", re.I)
EXPERIENCE = re.compile(r"\bexp(?:erience)?\b", re.I)
BATCH = re.compile(r"\b(?:batch|pass(?:ing)?[ -]?out|year\s+of\s+passing|yop|graduat\w*)\b", re.I)
YEAR = re.compile(r"(?<!\d)20[1-4]\d(?!\d)")
SCHOOL = re.compile(
    r"\b(?:10th|12th|xth|xiith|class\s+(?:x|xii|10|12)|ssc|hsc|sslc|puc|intermediate|senior\s+secondary)\b", re.I
)
SHORT_DEGREE = re.compile(r"\b(?:B\.?\s?Tech|B\.?E\.|BCA|B\.?\s?Sc|M\.?\s?Tech|MCA|B\.?\s?Com|M\.?\s?Sc)(?!\w)")
SCALE = re.compile(r"(?:/|out\s+of\s+)10(?!\d)|10[ -]point", re.I)
CODE = re.compile(r"\+\d{1,3}")
NOT_DUTIES = re.compile(
    r"^(?:(?:good|nice)\s+to\s+have|preferred|bonus|requirements?|qualifications?|eligibility|(?:key\s+|technical\s+)?"
    r"skills?|must[ -]haves?|who\s+can\s+apply|location|stipend|salary|ctc|compensation|duration|perks|benefits|"
    r"how\s+to\s+apply|about\b|what\s+we\s+offer|why\s+join)",
    re.I,
)
DIGIT = re.compile(r"\d")
WORDS = re.compile(r"\w+")


class Suggestion(BaseModel):
    kind: Literal["add", "remove", "improve"]
    title: str
    detail: str
    quotes: list[str] = Field(default_factory=list)  # the CV's own lines this is about
    source: Literal["rules", "meaning", "ai"] = "rules"
    priority: int = 3  # 1 matters most: a must-have skill, contact details, an ID number on show
    examples: list[dict] = Field(default_factory=list)  # {"before": a CV line or None, "after": a suggested line}


class Item(BaseModel):
    """One thing looked for: found or not, and the line that shows it."""

    name: str
    ok: bool
    quote: str | None = None


class AtsReport(BaseModel):
    match: int | None  # 0 to 100: the job's skills and degrees the CV shows; None if the JD names none we know
    requirements: Requirements
    screened: Screened
    top: list[str]  # the lines a recruiter sees first
    skim: list[Item]  # what those lines show
    readable: list[Item]  # what an ATS needs
    suggestions: list[Suggestion]
    words: int
    meaning: list[dict] = Field(default_factory=list)  # the job's lines and the CV line closest in meaning
    notes: list[str] = Field(default_factory=list)
    region: Literal["india", "abroad"] = "india"
    region_found: bool = False  # True when the job description said where the job is
    outlook: Literal["strong", "fair", "weak"] | None = None  # against a typical keyword screen, as it stands
    good: list[str] = Field(default_factory=list)  # what the CV already does well
    title: str | None = None  # the job's title, as the job description gives it
    fit: list[Item] = Field(default_factory=list)  # does the job suit a fresher: level, years, batch
    soft: list[Item] = Field(default_factory=list)  # soft skills the job asks for, and the CV line that shows each
    counts: dict[str, list[int]] = Field(default_factory=dict)  # skill -> [times in the job, times in the CV]
    points: list[int] | None = None  # [points the CV got, points possible], behind the match %
    job_warnings: list[dict] = Field(default_factory=list)  # scam signs in the job description itself
    rewrite: list[str] = Field(default_factory=list, exclude=True)  # weak lines an AI rewrite could help
    facts: dict = Field(default_factory=dict, exclude=True)  # what an AI summary may use: the CV's own facts


DOCX_PICTURE = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".emf", ".wmf", ".svg", ".webp")


def docx_pictures(docx: bytes) -> int:
    """How many pictures a Word file holds (word/media), counted from the zip's file list without opening them."""
    import io
    import zipfile

    try:
        with zipfile.ZipFile(io.BytesIO(docx)) as z:
            return sum(
                1 for n in z.namelist()[:2000] if n.startswith("word/media/") and n.lower().endswith(DOCX_PICTURE)
            )
    except Exception:  # noqa: BLE001 - a picture count is a hint, never a reason to fail
        return 0


def pictures(pdf: bytes) -> int:
    """How many pictures the first two pages of a PDF hold (photos, logos, icons), without decoding them."""
    import io

    from pypdf import PdfReader

    try:
        count = 0
        for page in PdfReader(io.BytesIO(pdf)).pages[:2]:
            objects = page.get("/Resources", {}).get_object().get("/XObject", {}).get_object()
            count += sum(1 for ref in objects.values() if ref.get_object().get("/Subtype") == "/Image")
        return count
    except Exception:  # noqa: BLE001 - a picture count is a hint, never a reason to fail
        return 0


class Layout(BaseModel):
    """How a CV file is laid out, where that trips up an ATS. None means not known for this kind of file."""

    contact_only_in_header: bool | None = None  # Word: email or phone only in a header or footer
    tables: int | None = None  # Word: tables
    text_boxes: int | None = None  # Word: text boxes
    columns: bool | None = None  # PDF: text set in two columns side by side
    fonts: list[str] | None = None  # PDF: font families on the first two pages


SYMBOL_FONTS = re.compile(r"symbol|wingding|dingbat|fontawesome|icon", re.I)
FONT_STYLE = re.compile(
    r"(?:[-,]?(?:bold|italic|oblique|regular|light|medium|semibold|black|heavy|condensed|book)|(?:ps)?mt)+$",
    re.I,
)
WORD_PART = re.compile(r"^word/(header|footer)\d*\.xml$")
XML_TAG = re.compile(r"<[^>]{0,2000}>")
MAX_XML = 8_000_000


def layout(data: bytes, kind: str) -> Layout:
    """The layout facts an ATS cares about, read without changing anything. Never raises: a layout fact is a
    hint, never a reason to fail."""
    try:
        if kind == "docx":
            return _docx_layout(data)
        if kind == "pdf":
            return _pdf_layout(data)
    except Exception:  # noqa: BLE001 - see the docstring
        return Layout()
    return Layout()


def _docx_layout(data: bytes) -> Layout:
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = {i.filename: i for i in z.infolist()[:1000]}

        def read(name: str) -> str:
            info = infos.get(name)
            if info is None or info.file_size > MAX_XML:
                return ""
            return z.read(name).decode("utf-8", "replace")

        body = read("word/document.xml")
        edges = " ".join(XML_TAG.sub(" ", read(n)) for n in infos if WORD_PART.match(n))
    body_text = XML_TAG.sub(" ", body)
    contact_rx = (EMAIL, PHONE)
    in_edges = any(rx.search(edges) for rx in contact_rx)
    in_body = any(rx.search(body_text) for rx in contact_rx)
    return Layout(
        contact_only_in_header=in_edges and not in_body,
        tables=body.count("<w:tbl>") + body.count("<w:tbl "),
        text_boxes=body.count("<w:txbxContent"),
    )


def _pdf_layout(data: bytes) -> Layout:
    import io

    from pypdf import PdfReader

    from offerseal.extract import MAX_PAGE_STREAM

    reader = PdfReader(io.BytesIO(data))
    families: dict[str, None] = {}
    side_by_side = 0
    for n, page in enumerate(reader.pages[:2]):
        fonts = page.get("/Resources", {}).get_object().get("/Font", {}).get_object()
        for ref in list(fonts.values())[:40]:
            name = str(ref.get_object().get("/BaseFont", "")).lstrip("/")
            name = re.sub(r"^[A-Z]{6}\+", "", name)
            family = FONT_STYLE.sub("", name.split(",")[0]).rstrip("-,") or name
            if family and not SYMBOL_FONTS.search(family):
                families.setdefault(family, None)
        contents = page.get_contents()
        if n == 0 and (contents is None or len(contents.get_data()) <= MAX_PAGE_STREAM):
            side_by_side = _rows_in_two_columns(page)
    return Layout(columns=side_by_side >= 5, fonts=list(families))


def _rows_in_two_columns(page) -> int:
    """Rows of the page where text of 3 or more words starts in both its left and its right part: a CV laid out
    in two columns has many, a one-column CV with dates on the right has none (dates are short)."""
    width = float(page.mediabox.width) or 1.0
    starts: dict[int, list[float]] = {}

    def visit(text, cm, tm, font, size):
        if len(text.split()) >= 3:
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            starts.setdefault(round(y / 4), []).append(x / width)

    page.extract_text(visitor_text=visit)
    return sum(1 for xs in starts.values() if min(xs) < 0.35 and max(xs) > 0.45)


def read_cv(data: bytes, filename: str = "") -> tuple[str, int, bool, str, Layout]:
    """A CV file's text, how many pictures it has, whether it was read with OCR, its kind (pdf, docx, text,
    image...) and its layout. Raises ExtractError."""
    from offerseal.extract import sniff
    from offerseal.screen import cv_text

    out = cv_text(data, filename)
    kind = sniff(data, filename)
    count = pictures(data) if kind == "pdf" else docx_pictures(data) if kind == "docx" else 0
    return out.text, count, out.ocr, kind, layout(data, kind)


def _lines(text: str) -> list[str]:
    return [BULLET.sub("", line).strip() for line in text.splitlines() if line.strip()]


def _heading(line: str) -> str | None:
    if len(line.split()) > 4:
        return None
    clean = line.strip(" :-|").strip()
    return next((name for name, rx in SECTIONS.items() if rx.match(clean)), None)


OTHER_SECTION = re.compile(
    r"^(?:declaration|personal\s+(?:details|information|profile|data)|references|hobbies|interests|languages(?:\s+known)?|"
    r"extra[\s-]?curricular(?:\s+activities)?|activities|achievements|certifications?|awards|"
    r"(?:career\s+)?objective|summary|profile|strengths|contact(?:\s+details)?)\b",
    re.I,
)


def _other_heading(line: str) -> bool:
    """A heading that ends the projects or experience part, such as "Declaration" or "Personal Details"."""
    return len(line.split()) <= 4 and bool(OTHER_SECTION.match(line.strip(" :-|")))


def _junk(line: str) -> bool:
    """A line to remove, not to rewrite: a declaration, a cliche, personal details, an address or an ID."""
    rxs = [DECLARATION, CLICHES, REFERENCES, ADDRESS, *(rx for _, rx in PERSONAL), *(rx for _, rx in ID_NUMBERS)]
    return bool(re.match(r"i\s", line, re.I)) or any(rx.search(line) for rx in rxs)


WORK_LINE = re.compile(r"^(?:project|internship|intern|experience)s?\b\s*[:\-]", re.I)


def _work_lines(lines: list[str]) -> list[str]:
    """Lines about projects and internships: under those headings, or starting "Project:" or "Internship:"."""
    out, section = [], None
    for line in lines:
        heading = _heading(line)
        if heading or _other_heading(line):
            section = heading
            continue
        if len(line.split()) >= 6 and (section in ("Projects", "Experience") or WORK_LINE.match(line)):
            out.append(line)
    return out


def _top(lines: list[str]) -> list[str]:
    return lines[: min(TOP_LINES, max(8, len(lines) // 3))]


def _first(rx: re.Pattern[str], lines: list[str]) -> str | None:
    return next((line for line in lines if rx.search(line)), None)


def _short(line: str, limit: int = 140) -> str:
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def _duties(jd: str) -> list[str]:
    """The job's lines about the work itself: after the title and company lines, outside the requirements, pay
    and "about us" parts, and not short skill lists, which the keyword match already covers."""
    lines = [line for line in (BULLET.sub("", raw).strip() for raw in jd.splitlines()) if line]
    starts = [i for i, line in enumerate(lines) if line.endswith(":")]
    body = lines[starts[0] :] if starts else lines[1:]
    out, skip = [], False
    for line in body:
        if line.endswith(":") and len(line.split()) <= 6:
            skip = bool(NOT_DUTIES.match(line))
            continue
        n = len(line.split())
        label = line.split(":", 1)[0] if ":" in line[:40] else ""
        if (
            skip
            or n < 4
            or (label and NOT_DUTIES.match(label))
            or EMAIL.search(line)
            or CGPA_WORD.search(line)
            or (n <= 7 and _names_skill(line))
        ):
            continue
        out.append(line)
    return out


def duties_of(jd: str) -> list[str]:
    """The job description's lines about the work itself (for the screener's meaning match)."""
    return _duties(normalise(jd))


def region_of(jd: str) -> tuple[Literal["india", "abroad"], bool]:
    """Where the job is, from the job description: India unless it points abroad. And whether it said at all."""
    india, abroad = len(INDIA.findall(jd)), len(ABROAD.findall(jd))
    if abroad > india:
        return "abroad", True
    return "india", india > 0


def years_asked(jd: str) -> int | None:
    """The fewest years of experience the job asks for, from lines that mention experience."""
    found = [int(m.group(1)) for line in jd.splitlines() if EXPERIENCE.search(line) for m in YEARS.finditer(line)]
    return min(found) if found else None


def batch_years(jd: str) -> set[str]:
    """Graduation years the job is open to ("2025 batch", "passing out in 2026")."""
    return {y for line in jd.splitlines() if BATCH.search(line) for y in YEAR.findall(line)}


def _graduation_year(lines: list[str]) -> str | None:
    degrees = [t for t in known() if t.kind == "degree"]
    years = [y for line in lines if any(t.pattern.search(line) for t in degrees) for y in YEAR.findall(line)]
    return max(years) if years else None


def job_warnings(jd: str) -> list[dict]:
    """Serious scam signs in the job description, from OfferSeal's offer checks run offline: [{title, quote}]."""
    from offerseal import engine
    from offerseal.api import read_document
    from offerseal.proof.company import StaticCompanyFiles

    try:
        report = engine.run(read_document(jd.encode("utf-8")), StaticCompanyFiles({}))
    except Exception:  # noqa: BLE001 - an extra; the CV check stands without it
        return []
    return [
        {"title": c.title, "quote": _short(c.evidence[0].quote).rstrip(" .") if c.evidence else ""}
        for c in report.checks
        if c.status == "warning" and c.severity == "serious"
    ][:3]


CGPA_WORD = re.compile(r"\b(?:c\.?g\.?p\.?a|gpa|percentage|marks)\b|(?<!\d)\d+ ?%", re.I)
SKILL_LIST = re.compile(r"^(?:technical\s+)?(?:skills?|tools|technologies|languages)\b", re.I)


def _names_skill(line: str) -> bool:
    return any(t.pattern.search(line) for t in known())


def _meaning(cv_lines: list[str], jd: str, encode) -> tuple[list[dict], list[Suggestion]]:
    """The job's lines, each with the CV line closest in meaning, and what to do about the weak ones."""
    job = _duties(jd)
    mine = [
        line
        for line in cv_lines[1:]
        if len(line.split()) >= 4
        and not _heading(line)
        and not EMAIL.search(line)
        and not SKILL_LIST.match(line)
        and line.count(",") < 4
    ]
    pairs = sense.closest(job, mine, encode)
    out, related, missing = [], [], []
    for job_line, cv_line, score in pairs:
        band = "close" if score >= sense.CLOSE else "related" if score >= sense.RELATED else "none"
        out.append({"job": _short(job_line), "cv": _short(cv_line) if band != "none" else None, "band": band})
        if band == "related":
            words = coach.job_words(job_line, cv_line, jd)
            said = " Words to use: " + ", ".join(f"\u201c{w}\u201d" for w in words) + "." if words else ""
            related.append(
                Suggestion(
                    kind="improve",
                    title=f"Use the job's words for \u201c{_short(job_line, 80)}\u201d",
                    priority=3,
                    detail="This line of yours looks like the same kind of work. If it is, say it the way the "
                    "job does, so an ATS and a recruiter see the match. Keep it true." + said,
                    quotes=[_short(cv_line)],
                    source="meaning",
                )
            )
        elif band == "none":
            missing.append(
                Suggestion(
                    kind="add",
                    title=f"Nothing in your CV matches \u201c{_short(job_line, 80)}\u201d",
                    priority=3,
                    detail="If you've done this work in a project, internship or course, add a line about it. If "
                    "not, that's fine: no CV matches every line.",
                    source="meaning",
                )
            )
    return out, related[:3] + missing[:3]


PROJECT_LINE = re.compile(r"^projects?\s*[:\-]", re.I)
SUMMARY = re.compile(r"^(?:professional\s+|career\s+)?(?:summary|profile|objective|about\s+me)\b", re.I)


def _projects(lines: list[str]) -> list[str]:
    """The CV's project lines: under a Projects heading, or starting "Project:"."""
    out, section = [], None
    for line in lines:
        heading = _heading(line)
        if heading or _other_heading(line):
            section = heading
            continue
        if len(line.split()) >= 4 and (section == "Projects" or PROJECT_LINE.match(line)) and not _junk(line):
            out.append(line)
    return out


def _places(names: list[str], jd: str, work: list[str], encode) -> dict[str, str]:
    """For each missing skill, the CV line where it was most likely used, by meaning: {skill: line}."""
    if not names or not work:
        return {}
    jd_lines = _lines(jd)
    contexts = []
    for name in names:
        term = term_for(name)
        contexts.append(next((line for line in jd_lines if term and term.pattern.search(line)), name))
    sims = sense.matrix(contexts, work[: sense.MAX_CV_LINES], encode)
    out = {}
    for i, name in enumerate(names):
        best = int(sims[i].argmax())
        if sims[i, best] >= sense.PLACE:
            out[name] = work[best]
    return out


def _project_order(lines: list[str], jd: str, encode) -> Suggestion | None:
    """Suggests putting the project closest to the job first, when it isn't."""
    projects, duties = _projects(lines)[:8], _duties(jd)
    if len(projects) < 2 or not duties:
        return None
    best_fit = sense.matrix(projects, duties, encode).max(axis=1)
    best = int(best_fit.argmax())
    if best == 0 or best_fit[best] < sense.RELATED or best_fit[best] - best_fit[0] < 0.08:
        return None
    return Suggestion(
        kind="improve",
        title="Put your closest project first",
        detail="Of your projects, this one is the closest to the job's work. Recruiters read the first one most.",
        quotes=[_short(projects[best])],
        source="meaning",
        priority=3,
    )


def _layout_items(lay: Layout) -> list[tuple[Item, Suggestion | None]]:
    """Checklist items, and a tip for each one that fails, for the layout facts that are known."""
    out: list[tuple[Item, Suggestion | None]] = []
    if lay.contact_only_in_header is not None:
        out.append(
            (
                Item(name="Contact details in the main text", ok=not lay.contact_only_in_header),
                Suggestion(
                    kind="improve",
                    title="Move your email and phone out of the header",
                    detail="They are only in the Word header or footer, which many ATS skip. Put them in the "
                    "first line of the page itself.",
                    priority=1,
                )
                if lay.contact_only_in_header
                else None,
            )
        )
    if lay.tables is not None:
        boxes = (lay.tables or 0) + (lay.text_boxes or 0)
        parts = [f"{lay.tables} table{'s' * (lay.tables != 1)}"] if lay.tables else []
        parts += [f"{lay.text_boxes} text box{'es' * (lay.text_boxes != 1)}"] if lay.text_boxes else []
        out.append(
            (
                Item(name="No tables or text boxes", ok=boxes == 0, quote=", ".join(parts) or None),
                Suggestion(
                    kind="improve",
                    title="Write it as plain lines, not tables or text boxes",
                    detail="Your CV has " + " and ".join(parts) + ". Many ATS read tables and text boxes out of "
                    "order or skip them. Plain headings and lines read the same everywhere.",
                    priority=2,
                )
                if boxes
                else None,
            )
        )
    if lay.columns is not None:
        out.append(
            (
                Item(name="One column", ok=not lay.columns, quote="two columns side by side" if lay.columns else None),
                Suggestion(
                    kind="improve",
                    title="Use one column",
                    detail="Your CV is set in two columns side by side. An ATS reads across the page, so lines "
                    "from both columns can get mixed together. One column reads the same everywhere.",
                    priority=2,
                )
                if lay.columns
                else None,
            )
        )
    if lay.fonts is not None and lay.fonts:
        many = len(lay.fonts) > 3
        out.append(
            (
                Item(name="2 or 3 fonts at most", ok=not many, quote=", ".join(lay.fonts[:6])),
                Suggestion(
                    kind="improve",
                    title="Use fewer fonts",
                    detail=f"Your CV uses {len(lay.fonts)} fonts ({', '.join(lay.fonts[:6])}). One or two common "
                    "fonts, such as Calibri or Arial, look cleaner and read reliably.",
                    priority=4,
                )
                if many
                else None,
            )
        )
    return out


def _owner(lines: list[str]) -> str:
    """The CV owner's name: its first line, when that looks like a name (2 to 5 words, no digits or @)."""
    first = re.sub(r"\([^)]*\)", " ", lines[0] if lines else "").strip(" |,-")
    words = first.split()
    if (
        1 <= len(words) <= 5
        and not re.search(r"[\d@/:]", first)
        and all(w[0].isupper() for w in words if w[0].isalpha())
    ):
        return first
    return ""


def apply_ai(report: AtsReport, pairs: list[tuple[str, str]], summary: str | None) -> None:
    """Adds AI rewrites and a summary to a report, replacing the server's own rewrites of the same lines."""
    done = {old for old, _ in pairs}
    for s in report.suggestions:
        s.examples = [e for e in s.examples if e.get("before") not in done]
    if pairs:
        report.suggestions.append(
            Suggestion(
                kind="improve",
                title="AI rewrites of your weak lines",
                detail="Rewritten from your own lines for this job. Check that every word is true, and replace "
                "[number] with a real number or remove it.",
                examples=[{"before": old, "after": new} for old, new in pairs],
                source="ai",
                priority=2,
            )
        )
    if summary:
        report.suggestions.append(
            Suggestion(
                kind="improve" if report.facts.get("has_summary") else "add",
                title="A two-line summary for this job",
                detail="Made only from what your CV already says. Put it under your name and contact details, "
                "and change it into your own words.",
                examples=[{"before": None, "after": summary}],
                source="ai",
                priority=3,
            )
        )
    report.suggestions.sort(key=lambda x: x.priority)


def _the_match(*, cv, encode, jd, lines, req, screened, suggestions):
    """Part of the CV check: the match: must-haves count twice, nice-to-haves and the job's title once."""
    title = coach.job_title(jd)
    title_line = coach.title_in(cv, title)
    weight = 2 * len(screened.must) + len(screened.nice) + (1 if title else 0)
    got = 2 * screened.must_found + screened.nice_found + (1 if title_line else 0)
    match = round(100 * got / weight) if weight and (screened.must or screened.nice) else None
    counts = {}
    for f in [*screened.must, *screened.nice]:
        term = term_for(f.name)
        if term:
            counts[f.name] = [len(term.pattern.findall(jd[:20_000])), len(term.pattern.findall(cv[:50_000]))]
    if title and not title_line:
        suggestions.append(
            Suggestion(
                kind="add",
                title=f"Add the job's title, \u201c{coach.core_title(title)}\u201d, if it fits",
                detail="Recruiters and ATS search for the title. If it's the work you want and can do, put it in a "
                "one-line headline under your name, like \u201c"
                + coach.core_title(title)
                + " | your top 3 skills\u201d.",
                priority=2,
            )
        )
    repeated = [n for n, (j, c) in counts.items() if j >= 3 and c == 1]
    if repeated:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Show " + ", ".join(repeated[:3]) + " where you used it",
                detail="The job mentions "
                + ", ".join(f"{n} {counts[n][0]} times" for n in repeated[:3])
                + ", and your CV once. If you used it in a project or internship, say so in that line too.",
                priority=3,
            )
        )
    school = bool(SCHOOL.search(jd)) and not SCHOOL.search(cv)
    work = _work_lines(lines)
    if work:
        # Skills the job wants that the CV lists but no project or internship line uses: show them in use.
        shown = "\n".join(work)
        listed_only = [
            f
            for f in [*screened.must, *screened.nice]
            if f.found
            and not f.via
            and f.name not in repeated
            and f.name.lower() not in coach.SOFT
            and (t := term_for(f.name)) is not None
            and t.kind != "degree"
            and not t.pattern.search(shown)
        ]
        if listed_only:
            names = ", ".join(f.name for f in listed_only[:4])
            suggestions.append(
                Suggestion(
                    kind="improve",
                    title=f"Show {names} in a project or internship",
                    priority=3,
                    detail=f"Your CV lists {names}, but none of your project or internship lines uses "
                    + ("it" if len(listed_only) == 1 else "them")
                    + ". Screeners trust a skill they can see in use: name it in the line about the work where "
                    "you used it.",
                    quotes=[listed_only[0].quote] if listed_only[0].quote else [],
                )
            )
    places: dict[str, str] = {}
    if encode is not None:
        missing = [f.name for f in screened.must if not f.found and (t := term_for(f.name)) and t.kind != "degree"]
        try:
            places = _places(missing, jd, work, encode)
        except Exception:  # noqa: BLE001 - the meaning model is extra
            places = {}
    for f in screened.must:
        if not f.found and school and SCHOOL.search(f.name):
            continue  # "Add your 10th and 12th marks" below says it better
        if not f.found and f.name.lower() in coach.SOFT:
            continue  # "Show communication with an example" below says it better
        if not f.found:
            suggestions.append(
                Suggestion(
                    kind="add",
                    title=f"Add {f.name}, if you have it",
                    priority=1,
                    detail="The job asks for it and your CV doesn't mention it. Put it in your skills and in the "
                    "project or internship where you used it. Never add a skill you don't have: interviews check."
                    + (" If you used it, this line looks like the place:" if f.name in places else ""),
                    quotes=[_short(places[f.name])] if f.name in places else [],
                    source="meaning" if f.name in places else "rules",
                )
            )
        elif f.via:
            suggestions.append(
                Suggestion(
                    kind="improve",
                    title=f"Write “{f.name}” as well as “{f.via}”",
                    priority=2,
                    detail=f"The job says {f.name}; your CV says {f.via}. Many ATS match the exact words.",
                    quotes=[f.quote] if f.quote else [],
                )
            )
    missing_nice = [f.name for f in screened.nice if not f.found]
    if missing_nice:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Nice to have: " + ", ".join(missing_nice[:6]),
                priority=4,
                detail="The job would like these too. Add any you really have.",
            )
        )
    if req.min_cgpa is not None and screened.cgpa is None:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Add your CGPA",
                priority=2,
                detail=f"The job asks for a CGPA of {req.min_cgpa:g} or more, and screeners look for the number.",
            )
        )
    return counts, got, match, school, title, title_line, weight, work


def _skim(*, headings, lines, screened, suggestions, top, top_text):
    """Part of the CV check: the 7-second view."""
    first = lines[0] if lines else ""
    must_names = [f.name for f in screened.must if f.found and (t := term_for(f.name)) and t.kind != "degree"]
    top_found = [n for n in must_names if (t := term_for(n)) and t.pattern.search(top_text)]
    late = [n for n in must_names if n not in top_found]
    degree = next((t for t in known() if t.kind == "degree" and t.pattern.search(top_text)), None)
    skim = [
        Item(
            name="Your name first",
            ok=bool(first) and len(first.split()) <= 5 and not EMAIL.search(first),
            quote=first or None,
        ),
        Item(
            name="Email or phone",
            ok=bool(EMAIL.search(top_text) or PHONE.search(top_text)),
            quote=_first(EMAIL, top) or _first(PHONE, top),
        ),
        Item(name="Your degree", ok=degree is not None, quote=_first(degree.pattern, top) if degree else None),
        Item(
            name="The job's skills",
            ok=bool(must_names) and len(top_found) * 2 >= len(must_names),
            quote=", ".join(top_found) or None,
        ),
    ]
    if late:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Move " + ", ".join(late[:5]) + " near the top",
                priority=2,
                detail="Your CV has them, but below the part a recruiter reads first. A skills line under your "
                "name and contact details puts them in view.",
            )
        )
    if degree is None and "Education" in headings:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Put your education higher",
                detail="For a fresher, the degree, college, year and CGPA are among the first things recruiters "
                "look for. Keep them in the top third of the page.",
            )
        )
    return skim


def _readable(*, abroad, cv, headings, images, lines, ocr, suggestions, title, title_line, words):
    """Part of the CV check: what an ATS can read."""
    readable = [
        Item(name="Text an ATS can read", ok=not ocr and words >= 30),
        Item(name="Length", ok=150 <= words <= 900, quote=f"{words} words"),
        Item(name="Email", ok=bool(EMAIL.search(cv)), quote=_first(EMAIL, lines)),
        Item(name="Phone number", ok=bool(PHONE.search(cv)), quote=_first(PHONE, lines)),
        *[Item(name=f"A “{name}” section", ok=name in headings) for name in ("Education", "Skills")],
        Item(name="A projects or experience section", ok=bool(headings & {"Projects", "Experience"})),
        Item(name="No pictures", ok=images == 0, quote=f"{images} pictures in the file" if images else None),
        *(
            [Item(name="The job's title", ok=bool(title_line), quote=_short(title_line) if title_line else None)]
            if title
            else []
        ),
    ]
    if ocr:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Upload your CV as a PDF made from Word or Google Docs",
                priority=1,
                detail="This one was read from a photo or scan. Many ATS can't read text inside images, so your CV "
                "may look empty to them.",
            )
        )
    if words < 150:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Say more about what you've done",
                priority=2,
                detail=f"Your CV has {words} words. Add your projects, internships and skills, with what you "
                "built and the result.",
            )
        )
    elif words > 900:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Cut it to one page",
                detail=f"Your CV has {words} words. For a fresher, one page (about 400 to 700 words) is easier to "
                "read quickly. Keep what matches this job.",
            )
        )
    for name in ("Education", "Skills"):
        if name not in headings:
            suggestions.append(
                Suggestion(
                    kind="add",
                    title=f"Add a heading called “{name}”",
                    priority=2,
                    detail="ATS sort a CV by its headings. Plain, standard headings are read best.",
                )
            )
    if not headings & {"Projects", "Experience"}:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Add a “Projects” or “Internships” section",
                priority=2,
                detail="For a fresher, projects show what you can do. Two or three that match this job are enough.",
            )
        )
    if not EMAIL.search(cv) or not PHONE.search(cv):
        suggestions.append(
            Suggestion(
                kind="add",
                title="Add your email and phone number at the top",
                priority=1,
                detail="A recruiter who likes your CV needs a way to call you.",
            )
        )
    elif not LINK.search(cv):
        suggestions.append(
            Suggestion(
                kind="add",
                title="Add your LinkedIn or GitHub link",
                priority=4,
                detail="Recruiters often check them for freshers, especially for technical roles.",
            )
        )
    if images:
        suggestions.append(
            Suggestion(
                kind="remove",
                title="Remove the photo and pictures",
                detail="ATS can't read pictures, and a photo isn't needed. Logos and icons can hide text from them."
                + (" CVs for jobs abroad almost never have a photo." if abroad else ""),
                priority=2,
            )
        )
    return readable


def _not_belonging(*, abroad, lines, suggestions):
    """Part of the CV check: what doesn't belong."""
    for what, rx in ID_NUMBERS:
        line = _first(rx, lines)
        if line:
            suggestions.append(
                Suggestion(
                    kind="remove",
                    title=f"Remove your {what}",
                    priority=1,
                    detail="Anyone who gets your CV could misuse it. Employers ask for it later, through HR.",
                    quotes=[_short(line)],
                )
            )
    personal = [(what, line) for what, rx in PERSONAL if (line := _first(rx, lines))]
    if personal:
        suggestions.append(
            Suggestion(
                kind="remove",
                title="Remove " + ", ".join(what for what, _ in personal),
                detail="These don't help anyone judge your work, and they can lead to unfair bias. Use the space "
                "for skills and projects." + (" CVs for jobs abroad almost never include them." if abroad else ""),
                priority=2 if abroad else 3,
                quotes=list(dict.fromkeys(_short(line) for _, line in personal))[:MAX_QUOTES],
            )
        )
    for rx, heading, detail in (
        (DECLARATION, "Remove the declaration", "“I hereby declare…” adds nothing a recruiter needs."),
        (REFERENCES, "Remove “references available on request”", "Recruiters assume it."),
    ):
        line = (rx is DECLARATION and _first(DECLARE_LINE, lines)) or _first(rx, lines)
        if line:
            suggestions.append(
                Suggestion(kind="remove", title=heading, detail=detail, quotes=[_short(line)], priority=4)
            )
    cliches = [line for line in lines if CLICHES.search(line)]
    if cliches:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Replace general phrases with facts",
                detail="Words like “hard-working” or “a challenging position” are on most CVs. Two "
                "lines on what you've built and what you want to do in this role say more.",
                quotes=[_short(line) for line in cliches[:MAX_QUOTES]],
            )
        )
    address = [line for line in lines if ADDRESS.search(line)]
    if address:
        suggestions.append(
            Suggestion(
                kind="remove",
                title="Shorten your address to your city",
                detail="A full home address isn't needed and is personal. "
                + (
                    "Your city and country, like “Pune, India”, is enough."
                    if abroad
                    else "“Pune, Maharashtra” is enough."
                ),
                priority=3,
                quotes=[_short(address[0])],
            )
        )


def _writing(*, lines, suggestions, work):
    """Part of the CV check: how the lines are written."""
    body = [line for line in lines[1:] if len(line.split()) >= 6 and not _heading(line)]
    weak = [line for line in body if WEAK_START.match(line)]
    tries = {line: new for line in weak if (new := coach.strengthen(line))}
    if weak:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Start lines with what you did",
                detail="“Responsible for” or “worked on” hides your part. Start with a verb like "
                "Built, Designed, Cleaned, Automated or Led."
                + (" Stronger starts for your lines are below. Check that each is still true." if tries else ""),
                quotes=[_short(line) for line in weak if line not in tries][:MAX_QUOTES],
                examples=[{"before": line, "after": new} for line, new in list(tries.items())[:MAX_QUOTES]],
            )
        )
    plain = [line for line in work if not DIGIT.search(line)]
    if len(plain) >= 2:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Add numbers to show results",
                detail="Users, accuracy, time saved, size of the data: a number makes a line easy to remember. Use "
                "only real numbers.",
                quotes=[_short(line) for line in plain[:MAX_QUOTES]],
            )
        )
    long = [line for line in lines if len(line.split()) > 40]
    if long:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Break long paragraphs into short lines",
                priority=4,
                detail="Recruiters skim. One idea per line, one or two lines each.",
                quotes=[_short(line) for line in long[:2]],
            )
        )
    return plain, weak


def _content(*, cv, file_kind, file_layout, jd, lines, readable, suggestions):
    """Part of the CV check: content: measurable results, spelling, dates, soft skills."""
    with_numbers = [line for line in _work_lines(lines) if DIGIT.search(line)]
    readable.append(
        Item(name="Measurable results", ok=len(with_numbers) >= 2, quote=f"{len(with_numbers)} lines with numbers")
    )
    typos = coach.spelling(cv[:50_000])
    readable.append(Item(name="Spelling of common words and tools", ok=not typos))
    if typos:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Fix the spelling",
                detail="Recruiters notice typos, and an ATS may miss a skill that is spelt another way.",
                quotes=[f"{wrong} \u2192 {right}" for wrong, right in typos],
                priority=2,
            )
        )
    styles = coach.date_styles(lines)
    if len(styles) >= 2:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Use one date format",
                detail="Your CV writes dates as " + " and ".join(f"\u201c{s}\u201d" for s in styles) + ". Pick one, "
                "like \u201cJun 2024\u201d, so an ATS reads every date the same way.",
                quotes=[_short(line) for line in list(dict.fromkeys(styles.values()))[:MAX_QUOTES]],
                priority=4,
            )
        )
    soft = [
        Item(name=name, ok=line is not None, quote=_short(line) if line else None)
        for name, line, _ in coach.soft_skills(jd[:20_000], cv[:50_000])
    ]
    unshown = [(name, example) for name, line, example in coach.soft_skills(jd[:20_000], cv[:50_000]) if not line]
    if unshown:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Show " + ", ".join(n for n, _ in unshown[:3]) + " with an example",
                detail="The job asks for "
                + ", ".join(n for n, _ in unshown[:3])
                + ". Don't just list them: show them in a project or internship line, like \u201c"
                + unshown[0][1]
                + "\u201d. Use your own real example.",
                priority=3,
            )
        )
    for item, tip in _layout_items(file_layout or Layout()):
        readable.append(item)
        if tip:
            suggestions.append(tip)
    if file_kind is not None:
        readable.insert(
            0,
            Item(
                name="A file type an ATS reads (PDF or Word)", ok=file_kind in ("pdf", "docx", "text"), quote=file_kind
            ),
        )
    return soft


def _fit(*, jd, lines, req, school, suggestions, title):
    """Part of the CV check: the fit: does the job suit a fresher."""
    fit = []
    job_level = coach.level(jd, title)
    fit.append(
        Item(
            name="The job's level",
            ok=job_level != "senior",
            quote={"senior": "a senior role", "entry": "open to freshers"}.get(job_level or "", "not stated"),
        )
    )
    if job_level == "senior":
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Look for junior or graduate roles too",
                detail=f"\u201c{title}\u201d is a senior role, and freshers are rarely shortlisted for it. Apply "
                "if you like, and also search for the same work with junior, trainee or graduate in the title.",
                priority=2,
            )
        )
    notes = []
    asked = years_asked(jd)
    fit.append(
        Item(
            name="Years of experience asked",
            ok=not asked or asked < 2,
            quote="none stated" if asked is None else f"{asked}+ years",
        )
    )
    if asked and asked >= 2:
        notes.append(
            f"This job asks for {asked}+ years of experience. As a fresher you can still apply, but many screeners "
            "filter on years, so lead with internships and projects that match."
        )
    batches = batch_years(jd)
    year = _graduation_year(lines)
    if batches:
        fit.append(
            Item(
                name="Your batch",
                ok=bool(year) and year in batches,
                quote=f"the job wants {' or '.join(sorted(batches))}; your CV says {year or 'no year'}",
            )
        )
    if batches and year and year not in batches:
        notes.append(
            f"This job is for the {' or '.join(sorted(batches))} batch, and your CV says {year}. "
            "Check that you can apply before you spend time on it."
        )
    if (batches or req.min_cgpa is not None) and not year:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Add your graduation year",
                detail="Campus and fresher screeners filter by batch. Put the year next to your degree.",
                priority=2,
            )
        )
    if school:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Add your 10th and 12th marks",
                detail="The job asks about school marks, so screeners look for them. Add the board, year and "
                "percentage for each under Education.",
                priority=1,
            )
        )
    return fit, notes


def _abroad(*, abroad, cv, jd, lines, screened, suggestions):
    """Part of the CV check: applying abroad."""
    if abroad:
        phone = _first(PHONE, lines)
        if phone and not CODE.search(phone):
            suggestions.append(
                Suggestion(
                    kind="improve",
                    title="Write your phone number with +91",
                    detail="A recruiter abroad needs the country code to call you.",
                    quotes=[_short(phone)],
                    priority=2,
                )
            )
        short = _first(SHORT_DEGREE, lines)
        if short and not re.search(r"\b(?:bachelor|master)", cv, re.I):
            suggestions.append(
                Suggestion(
                    kind="improve",
                    title="Write your degree in full once",
                    detail="Recruiters abroad may not know B.Tech or BCA. Write it once in full, like “Bachelor of "
                    "Technology (B.Tech) in Computer Science”.",
                    quotes=[_short(short)],
                    priority=3,
                )
            )
        if screened.cgpa is not None and not SCALE.search(cv):
            suggestions.append(
                Suggestion(
                    kind="improve",
                    title="Show the scale of your CGPA",
                    detail="Grading differs between countries. Write it like “CGPA 8.1/10”.",
                    priority=3,
                )
            )
        if VISA.search(jd):
            suggestions.append(
                Suggestion(
                    kind="add",
                    title="Say whether you need a visa",
                    detail="The job mentions visas or the right to work. One line near your contact details, such "
                    "as “Indian citizen; will need visa sponsorship”, answers it before it's asked.",
                    priority=2,
                )
            )


def scan(
    cv: str,
    jd: str,
    *,
    images: int = 0,
    ocr: bool = False,
    encode=None,
    region: Literal["auto", "india", "abroad"] = "auto",
    check_job: bool = True,
    file_kind: str | None = None,
    file_layout: Layout | None = None,
) -> AtsReport:
    """`cv` and `jd` are plain text. `images` is how many pictures the CV's PDF has; `ocr` says the text was read
    from a photo or scan. `encode` is the meaning model's encode function (meaning.encoder()), if there is one.
    `region` is where the job is; "auto" reads it from the job description. `check_job` also looks for scam signs
    in the job description."""
    cv, jd = normalise(cv), normalise(jd)
    found_region, region_found = region_of(jd)
    if region == "auto":
        region = found_region
    else:
        region_found = False
    abroad = region == "abroad"
    req = parse_jd(jd)
    screened = screen_text(cv, req, "Your CV", ocr=ocr)
    lines = _lines(cv)
    top = _top(lines)
    top_text = "\n".join(top)
    words = len(WORDS.findall(cv))
    headings = {
        h for h in (_heading(line) or (":" in line[:30] and _heading(line.split(":", 1)[0])) for line in lines) if h
    }
    suggestions: list[Suggestion] = []

    # ---- the match: must-haves count twice, nice-to-haves and the job's title once ----
    counts, got, match, school, title, title_line, weight, work = _the_match(
        cv=cv, encode=encode, jd=jd, lines=lines, req=req, screened=screened, suggestions=suggestions
    )

    # ---- the 7-second view ----
    skim = _skim(headings=headings, lines=lines, screened=screened, suggestions=suggestions, top=top, top_text=top_text)

    # ---- what an ATS can read ----
    readable = _readable(
        abroad=abroad,
        cv=cv,
        headings=headings,
        images=images,
        lines=lines,
        ocr=ocr,
        suggestions=suggestions,
        title=title,
        title_line=title_line,
        words=words,
    )

    # ---- what doesn't belong ----
    _not_belonging(abroad=abroad, lines=lines, suggestions=suggestions)

    # ---- how the lines are written ----
    plain, weak = _writing(lines=lines, suggestions=suggestions, work=work)

    # ---- content: measurable results, spelling, dates, soft skills ----
    soft = _content(
        cv=cv,
        file_kind=file_kind,
        file_layout=file_layout,
        jd=jd,
        lines=lines,
        readable=readable,
        suggestions=suggestions,
    )

    # ---- the fit: does the job suit a fresher ----
    fit, notes = _fit(jd=jd, lines=lines, req=req, school=school, suggestions=suggestions, title=title)

    # ---- applying abroad ----
    _abroad(abroad=abroad, cv=cv, jd=jd, lines=lines, screened=screened, suggestions=suggestions)

    matched: list[dict] = []
    if encode is not None:
        try:
            matched, more = _meaning(lines, jd, encode)
            suggestions.extend(more)
            order = _project_order(lines, jd, encode)
            if order:
                suggestions.append(order)
        except Exception:  # noqa: BLE001 - the meaning model is extra; the rest of the check stands
            matched = []
    if match is None:
        notes.append(
            "The job description doesn't name skills or degrees OfferSeal knows, so there is no match score. "
            "Paste the full description, with its requirements."
        )
    suggestions.sort(key=lambda x: x.priority)
    must_share = screened.must_found / len(screened.must) if screened.must else None
    skim_ok = sum(item.ok for item in skim)
    read_ok = sum(item.ok for item in readable)
    outlook: Literal["strong", "fair", "weak"] | None = None
    if must_share is not None:
        if ocr or words < 30 or must_share < 0.5:
            outlook = "weak"
        elif must_share >= 0.8 and skim_ok >= 3 and read_ok >= len(readable) - 2:
            outlook = "strong"
        else:
            outlook = "fair"
    good = [item.name for item in skim if item.ok and item.name != "Your name first"]
    good = [f"Shows {n.lower()} in the part read first" for n in good]
    if must_share:
        good.insert(0, f"Has {screened.must_found} of the job's {len(screened.must)} must-haves")
    if not [x for x in suggestions if x.kind == "remove"]:
        good.append("Nothing that shouldn't be there")
    return AtsReport(
        match=match,
        requirements=req,
        screened=screened,
        top=[_short(line, 160) for line in top],
        skim=skim,
        readable=readable,
        suggestions=suggestions,
        words=words,
        meaning=matched,
        notes=notes,
        rewrite=[line for line in dict.fromkeys([*weak, *plain]) if not _junk(line)][:5],
        facts={
            "title": _short(_lines(jd)[0], 80) if jd.strip() else "",
            "duties": [_short(line, 160) for line in _duties(jd)[:8]],
            "job_skills": [f.name for f in [*screened.must, *screened.nice]][:15],
            "cv_skills": [t.name for t in known() if t.kind != "degree" and t.pattern.search(cv[:20_000])][:20],
            "degree": [t.name for t in known() if t.kind == "degree" and t.pattern.search(cv[:20_000])][:3],
            "projects": [_short(line, 120) for line in _projects(lines)[:4]],
            "has_summary": any(SUMMARY.match(line) for line in lines[:12]),
            "owner": _owner(lines),  # only so the AI request can take the name out
        },
        region=region,
        region_found=region_found,
        title=title,
        fit=fit,
        soft=soft,
        counts=counts,
        points=[got, weight] if match is not None else None,
        outlook=outlook,
        good=good[:4],
        job_warnings=job_warnings(jd) if check_job and jd.strip() else [],
    )
