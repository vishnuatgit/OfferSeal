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

from offerseal import coach, jobpost
from offerseal import meaning as sense
from offerseal.jobpost import BULLET
from offerseal.screen import Requirements, Screened, known, parse_jd, screen_text, term_for
from offerseal.text import EMAIL, PHONE, normalise

TECHNICAL = [f for f in jobpost.FAMILIES if "Excel" not in f]  # skills that make a job a software one
TOP_LINES = 15  # the most lines a recruiter reads on a first look
MAX_QUOTES = 3  # example lines quoted for one suggestion

SECTIONS = {
    "Education": re.compile(r"^(?:education|academic|academics|qualifications?)\b", re.I),
    "Skills": re.compile(
        r"^(?:technical\s+|core\s+|key\s+|programming\s+|professional\s+)?(?:skills?|competenc(?:y|ies))\b|"
        r"^(?:tech(?:nical)?\s+)?(?:stack|tools)\b|^technologies\b",
        re.I,
    ),
    "Projects": re.compile(
        r"^(?:academic\s+|personal\s+|key\s+|selected\s+|major\s+|technical\s+|open[\s-]source\s+)?projects?\b", re.I
    ),
    "Experience": re.compile(
        r"^(?:work\s+|professional\s+|relevant\s+|industry\s+|internship\s+)?(?:experience|internships?|employment)\b",
        re.I,
    ),
}
LINK = re.compile(r"\b(?:linkedin\.com/in/|github\.com/)[\w-]+", re.I)
PROFILE = re.compile(r"\b(?:linkedin|github|gitlab|portfolio|behance|dribbble|kaggle|leetcode)\b", re.I)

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
ADDRESS = re.compile(
    r"^[ \t]*(?:permanent\s+|residential\s+|home\s+|present\s+|current\s+)?address\b|"
    r"^[^\n]*\b(?:street|road|nagar|colony|lane|sector|block|apartments?|flat|house|h\.?\s?no|d\.?\s?no|plot|floor|"
    r"village|mandal|district|dist|post|pin(?:\s?code)?)\b[^\n]*\b[1-9]\d{2} ?\d{3}[ \t]*$",
    re.I | re.M,
)
PHONE_ABROAD = re.compile(r"(?<![\d+])\+(?!91)\d{1,3}(?:[ .()-]{0,2}\d){7,12}(?!\d)")
HIGHER = re.compile(
    r"\bmaster['\u2019]?s?\b|\bm\.?\s?tech\b|\bm\.\s?s\.?c?\b|\bmsc\b|\bmca\b|\bph\.?\s?d\b|\bdoctora\w+|\bmba\b", re.I
)
PHD = re.compile(r"\bph\.?\s?d\b|\bdoctora\w+", re.I)
LOWER = re.compile(
    r"\bbachelor|\bundergrad|\bb\.?\s?tech\b|\bb\.\s?e\b|\bb\.?\s?sc\b|\bbca\b|\bbs\b|\bb\.s\b|\bpre-?final\b|"
    r"\bpenultimate\b|\bfinal[\s-]year\b|\b(?:any|a|an)\s+(?:\w+\s+)?degree\b|\bdiploma\b|\bhigh\s+school\b",
    re.I,
)
STUDYING = re.compile(r"\bpursu|\bdegree\b|\benrol|\bstudents?\b|\bgraduat|\bin\s+the\s+process\b|\bprogram\b", re.I)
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
VISA = re.compile(
    r"\b(?:visas?|work\s+authori[sz]ation|authori[sz]ed\s+to\s+work|right\s+to\s+work|work\s+permit)\b|"
    r"\bsponsorship\b(?!\s+for\s+an?\s+export)",
    re.I,
)
YEARS = re.compile(r"(?<!\d)(\d{1,2}) ?\+? ?(?:(?:-|\u2013|to) ?\d{1,2} ?\+? ?)?(?:years?|yrs?)\b", re.I)
EXPERIENCE = re.compile(r"\bexp(?:erience)?\b", re.I)
BATCH = re.compile(
    r"\b(?:batch|pass(?:ing)?[ -]?out|year\s+of\s+passing|yop|graduat\w*|class\s+of|full[\s-]time\s+start)\b", re.I
)
OR_LATER = re.compile(r"\b(?:or|and)\s+(?:later|after|beyond|above)\b|\bonwards?\b", re.I)
YEAR = re.compile(r"(?<!\d)20[1-4]\d(?!\d)")
SCHOOL = re.compile(
    r"\b(?:10th|12th|xth|xiith|class\s+(?:x|xii|10|12)|ssc|hsc|sslc|puc|intermediate|senior\s+secondary)\b", re.I
)
SHORT_DEGREE = re.compile(r"\b(?:B\.?\s?Tech|B\.?E\.|BCA|B\.?\s?Sc|M\.?\s?Tech|MCA|B\.?\s?Com|M\.?\s?Sc)(?!\w)")
SCALE = re.compile(r"(?:/|out\s+of\s+)10(?!\d)|10[ -]point", re.I)
CODE = re.compile(r"\+\d{1,3}")
# Work that a CV can show: "distributed systems", "recommendation", "latency"; not "various teams" or "our values".
SPECIFIC = re.compile(
    r"\b(?:distributed|scal(?:e|able|ability)|performance|latency|reliab\w+|security|databases?|recommend\w+|ranking|"
    r"prediction|experiments?|data|infrastructure|algorithms?|deploy\w*|monitor\w*|automat\w*|campaigns?|designs?|reports?|"
    r"sales|marketing|finance|research|testing|analytics|dashboards?|documentation)\b",
    re.I,
)
FITS = 0.34  # how close to the job's work a project must be to be called the closest
CLEAR = 0.03  # how far ahead of the runner-up it must be, to name one
CLOSER = 0.08  # how much closer to the job a project must be than the first one, to suggest moving it
REWORD = 0.32  # below this, "the same kind of work" is too often wrong to suggest rewording a line
# "Used React for the frontend", "Tech stack: ...": which tool, not what came of it.
NO_NUMBER = re.compile(r"^(?:us(?:ed|ing)|tech(?:nologies|nical|\s+stack)?|tools|stack|built\s+with)\b", re.I)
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
    ready: int = 0  # 0 to 100: how well an ATS can read the CV, whatever the job
    blockers: list[str] = Field(default_factory=list)  # why the company may turn the student down before reading the CV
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
    pages: int | None = None  # PDF: pages


SYMBOL_FONTS = re.compile(r"symbol|wingding|dingbat|fontawesome|icon|^(?:CM|LM)(?:SY|MI|EX|Math)|^MS[AB]M", re.I)
# LaTeX names one family in many ways: CMR10, CMBX12, SFRM1000 and LMRoman10 are all Computer Modern.
LATEX_FONTS = re.compile(
    r"^(?:CM(?:R|BX|TI|CSC|SL|SS|TT|U)|SF(?:RM|BX|TI|CC|SL|SS|TT|XC)|LM(?:Roman|Sans|Mono))\w*", re.I
)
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


def _font_family(name: str) -> str | None:
    """The family of a font as a PDF names it ("ABCDEF+Calibri-Bold" is Calibri); None for symbols and icons."""
    name = re.sub(r"-Identity-[HV]$", "", re.sub(r"^[A-Z]{6}\+", "", name))
    if not name or SYMBOL_FONTS.search(name):
        return None
    family = FONT_STYLE.sub("", name.split(",")[0]).rstrip("-,") or name
    return LATEX_FONTS.sub("Computer Modern", family)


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
            family = _font_family(name)
            if family:
                families.setdefault(family, None)
        contents = page.get_contents()
        if n == 0 and (contents is None or len(contents.get_data()) <= MAX_PAGE_STREAM):
            side_by_side = _rows_in_two_columns(page)
    return Layout(columns=side_by_side >= 5, fonts=list(families), pages=len(reader.pages))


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


BULLETED = re.compile(r"^\s*[•●▪◦\-–—*·>]\s*\S")


def _points(text: str) -> list[tuple[str, bool]]:
    """The CV's lines as their writer meant them: (line, whether it is a bullet point). A PDF breaks a long point
    into several lines; they are joined again, so a suggestion is about the whole point and quotes all of it."""
    raw = [line for line in text.splitlines() if line.strip()]
    full = max((len(line) for line in raw), default=0) * 0.75  # a line this long probably wrapped
    out: list[tuple[str, bool]] = []
    last = ""  # the last piece added
    for line in raw:
        bulleted = bool(BULLETED.match(line))
        clean = BULLET.sub("", line).strip()
        if not clean:
            continue
        wraps = (
            not bulleted
            and bool(out)
            and len(out[-1][0]) < 1200
            and not _heading(clean)
            and not _other_heading(clean)
            and not _entry_head(clean)
            and last[-1] not in ".!?:"
            and (
                (clean[0].islower() and len(last.split()) >= 8)
                or (out[-1][1] and len(last) >= full and not LINK.search(clean))
            )
        )
        if wraps:
            out[-1] = (out[-1][0] + " " + clean, out[-1][1])
        else:
            out.append((clean, bulleted))
        last = clean
    return out


DATES = re.compile(r"\b(?:20[0-4]\d|present|ongoing|current)\b", re.I)


def _entry_head(line: str) -> bool:
    """The first line of an entry, not a point about the work: "ICT Intern, Aug 2026 - Oct 2026", a repository link."""
    n = len(line.split())
    return (n <= 12 and bool(DATES.search(line)) and line[-1] not in ".;") or (n <= 16 and bool(LINK.search(line)))


def _phone(text: str) -> bool:
    return bool(PHONE.search(text) or PHONE_ABROAD.search(text))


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


def _under(points: list[tuple[str, bool]], *sections: str) -> list[str]:
    """Every line under these headings."""
    out, section = [], None
    for line, _ in points:
        heading = _heading(line)
        if heading or _other_heading(line):
            section = heading
        elif section in sections:
            out.append(line)
    return out


def _work_lines(points: list[tuple[str, bool]]) -> list[str]:
    """Lines about projects and internships: under those headings, or starting "Project:" or "Internship:". In a CV
    that uses bullet points, only those: the other lines are titles, places and dates."""
    bullets = {line for line, bulleted in points if bulleted}
    under = [
        line for line in _under(points, "Projects", "Experience") if len(line.split()) >= 6 and not _entry_head(line)
    ]
    in_points = [line for line in under if line in bullets]
    labelled = [line for line, _ in points if len(line.split()) >= 6 and WORK_LINE.match(line)]
    chosen = [*labelled, *(in_points if len(in_points) >= 2 else under)]
    return [line for line in dict.fromkeys(chosen) if not _junk(line)]


def _top(lines: list[str]) -> list[str]:
    return lines[: min(TOP_LINES, max(8, len(lines) // 3))]


def _first(rx: re.Pattern[str], lines: list[str]) -> str | None:
    return next((line for line in lines if rx.search(line)), None)


def _short(line: str, limit: int = 140) -> str:
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


# What the person should know or be like, not what they will do: "Have a foundation in data structures".
KNOWING = re.compile(
    r"(?:(?:have|has|having|you|a|an|with|strong|solid|good|deep|basic|proven|working|hands-on|excellent|some|prior)"
    r"\s){0,4}(?:foundations?|knowledge|understanding|familiar\w*|proficien\w+|fluen\w+|passion\w*|interest\w*|"
    r"experience\w*|background|abilit\w+|comfortable|eager|curious|curiosity|skills?|grasp|exposure)\b",
    re.I,
)
# The company talking about itself: "Our team is based in Singapore", "The APAC Payments team ensures ...".
ITS_STORY = frozenset(["our", "the", "we", "we're", "this", "at", "as"])
FOR_YOU = re.compile(r"\byou(?:'ll|\u2019ll)?\b|\b(?:interns?|candidate|person|trainee)s? will\b", re.I)


def _a_task(line: str) -> bool:
    """A line about work the person will do, not what they know or what the company is."""
    words = line.lower().replace("\u2019", "'").split()[:4]
    if KNOWING.match(line) or not words or words[0] == "as":
        return False
    story = words[0] in ITS_STORY or any(w.endswith("'s") for w in words) or "is" in words
    return not story or bool(FOR_YOU.search(line))


def _duties(jd: str) -> list[str]:
    """The job's lines about the work itself: the duties when the post has that part, else whatever is not the
    title, the requirements, pay or "about us". Short skill lists are left to the keyword match."""
    post = jobpost.lines(jd)
    has_part = any(x.part == "duties" and len(x.text.split()) >= 5 and not x.heading for x in post)
    parts = ("duties",) if has_part else ("intro", "must")
    out = []
    for part, line, heading in post:
        n = len(line.split())
        label = line.split(":", 1)[0] if ":" in line[:40] else ""
        if (
            part not in parts
            or heading
            or n < 4
            or line.endswith(":")
            or (not has_part and (STUDYING.search(line) or not _specific(line)))
            or (label and NOT_DUTIES.match(label))
            or NOT_DUTIES.match(line)
            or EMAIL.search(line)
            or CGPA_WORD.search(line)
            or (n <= 7 and _names_skill(line))
            or KNOWING.match(line)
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


def _sentences(text: str) -> list[str]:
    return [p for line in text.splitlines() for p in re.split(r"(?<=[.;!?])\s+", line) if p.strip()]


def batch_years(jd: str) -> set[str]:
    """Graduation years the job is open to ("2025 batch", "passing out in 2026", "graduating in 2028 or later")."""
    out: set[str] = set()
    for sentence in _sentences(jd):
        if BATCH.search(sentence) and (years := YEAR.findall(sentence)):
            out |= set(years)
            if OR_LATER.search(sentence):
                out |= {str(y) for y in range(int(min(years)), int(min(years)) + 5)}
    return out


def study_level(jd: str) -> str | None:
    """ "PhD" or "Master's or PhD" when the job is only for them; None when undergraduates can apply."""
    asks = [
        sentence
        for line in jobpost.lines(jd)
        if line.part != "skip"
        for sentence in _sentences(line.text)
        if line.part == "title" or STUDYING.search(sentence)
    ]
    higher = [x for x in asks if HIGHER.search(x)]
    if not higher or any(LOWER.search(x) for x in asks):
        return None
    return "PhD" if all(PHD.search(x) and not HIGHER.search(PHD.sub(" ", x)) for x in higher) else "Master's or PhD"


def _graduation_year(lines: list[str]) -> str | None:
    """The year the student finishes: from a line naming the degree, else one that says graduation, batch or
    passing out, else the last year under Education (leaving out school)."""
    degrees = [t for t in known() if t.kind == "degree" and t.name != "12th pass"]
    by_degree = [line for line in lines if any(t.pattern.search(line) for t in degrees)]
    by_word = [line for line in lines if BATCH.search(line)]
    under = [line for line in _under([(x, False) for x in lines], "Education") if not SCHOOL.search(line)]
    for found in (by_word, by_degree, under):
        years = [y for line in found for y in YEAR.findall(line)]
        if years:
            return max(years)
    return None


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


def _same_work(job_line: str, cv_line: str) -> bool:
    """Both lines name the same concrete thing ("deployed", "deployment"): the model's word alone is not enough."""
    said, shown = ({m.group(0)[:6].lower() for m in SPECIFIC.finditer(x)} for x in (job_line, cv_line))
    return _a_task(job_line) and bool(said & shown)


def _meaning(points: list[tuple[str, bool]], jd: str, encode) -> tuple[list[dict], list[Suggestion]]:
    """The job's lines, each with the CV line closest in meaning, and what to do about the weak ones."""
    job = _duties(jd)
    mine = [
        line
        for line, _ in points[1:]
        if len(line.split()) >= 4
        and not _heading(line)
        and not EMAIL.search(line)
        and not SKILL_LIST.match(line)
        and not _entry_head(line)
        and (line.count(",") < 4 or len(line.split()) >= 14)
    ]
    worked = set(_work_lines(points))
    pairs = sense.closest(job, mine, encode)
    out, related, missing = [], [], []
    for job_line, cv_line, score in pairs:
        band = "close" if score >= sense.CLOSE else "related" if score >= sense.RELATED else "none"
        out.append({"job": _short(job_line), "cv": _short(cv_line) if band != "none" else None, "band": band})
        if band == "related" and score >= REWORD and cv_line in worked and _same_work(job_line, cv_line):
            # Only words about the work itself ("deployment", "reports"): "smooth" or "rigorous" proves nothing.
            strong = coach.strong_words(job_line, cv_line, jd, limit=20)
            words = [w for w in strong if SPECIFIC.fullmatch(w) or _names_skill(w)][:3]
            if len(words) >= 2:
                related.append((score, job_line, cv_line, words))
        elif band == "none" and _specific(job_line):
            missing.append(job_line)
    tips = []
    related.sort(key=lambda r: -r[0])
    used: set[str] = set()
    for _, job_line, cv_line, words in related:
        if cv_line in used or len(used) == 1:
            continue
        used.add(cv_line)
        tips.append(
            Suggestion(
                kind="improve",
                title=f"Use the job's words for “{_short(job_line, 80)}”",
                priority=3,
                detail="This line of yours looks like the same kind of work. If it is, say it the way the job does, "
                "so an ATS and a recruiter see the match. Keep it true. Words to use: "
                + ", ".join(f"“{w}”" for w in words)
                + ".",
                quotes=[_short(cv_line)],
                source="meaning",
            )
        )
    if missing and len(missing) * 2 >= len(pairs):
        tips.append(
            Suggestion(
                kind="add",
                title="Show work like this job's",
                priority=3,
                detail="Nothing in your CV is close to "
                + ("this part" if len(missing) == 1 else "these parts")
                + " of the job: "
                + "; ".join(f"“{_short(line, 90)}”" for line in missing[:2])
                + ". If you've done it in a project, internship or course, add a line about it. If not, a small "
                "project on it would say more than any rewording.",
                source="meaning",
            )
        )
    return out, tips


def _specific(line: str) -> bool:
    """A duty about something that can be shown in a CV, not "work with various teams" or "present your project"."""
    return _names_skill(line) or bool(coach.THING.search(line)) or bool(SPECIFIC.search(line))


PROJECT_LINE = re.compile(r"^projects?\s*[:\-]", re.I)
SUMMARY = re.compile(r"^(?:professional\s+|career\s+)?(?:summary|profile|objective|about\s+me)\b", re.I)


def _projects(points: list[tuple[str, bool]]) -> list[str]:
    """The CV's projects, each as one text: its title line and the points under it. Without bullet points, each
    line is a project."""
    under = set(_under(points, "Projects"))
    rows = [(line, bulleted) for line, bulleted in points if line in under or PROJECT_LINE.match(line)]
    rows = [(line, bulleted) for line, bulleted in rows if not _junk(line)]
    if not any(bulleted for _, bulleted in rows):
        return [line for line, _ in rows if len(line.split()) >= 4 and not _entry_head(line)]
    out: list[str] = []
    after_point = True
    for line, bulleted in rows:
        if not bulleted and after_point:
            out.append(line)  # a title line starts the next project
        elif out:
            out[-1] += "\n" + line
        else:
            out.append(line)
        after_point = bulleted
    return out


def _places(names: list[str], jd: str, work: list[str], encode) -> dict[str, str]:
    """For each missing skill, the CV line where it was most likely used, by meaning: {skill: line}."""
    if not names or not work:
        return {}
    # The sentence that asks for the skill, a few words each side: a whole paragraph is about everything.
    contexts = []
    for name in names:
        term = term_for(name)
        sentence = next((x for x in _sentences(jd) if term and term.pattern.search(x)), name)
        m = term.pattern.search(sentence) if term else None
        before, after = (sentence[: m.start()].split(), sentence[m.start() :].split()) if m else ([], [sentence])
        contexts.append(" ".join([*before[-10:], *after[:14]]))
    sims = sense.matrix(contexts, work[: sense.MAX_CV_LINES], encode)
    out = {}
    for i, name in enumerate(names):
        best = int(sims[i].argmax())
        if sims[i, best] >= sense.PLACE:
            out[name] = work[best]
    return out


def _project_order(points: list[tuple[str, bool]], jd: str, encode) -> Suggestion | None:
    """Suggests putting the project closest to the job first, when it isn't."""
    projects, duties = _projects(points)[:8], [x for x in _duties(jd) if _specific(x) and _a_task(x)]
    if len(projects) < 2 or not duties:
        return None
    sims = sense.matrix(projects, duties, encode)
    # How well each project fits the job: its two best matches, so that one lucky line doesn't decide.
    fit = [sum(sorted((float(x) for x in row), reverse=True)[:2]) / min(2, len(duties)) for row in sims]
    best = max(range(len(fit)), key=fit.__getitem__)
    if best == 0 or fit[best] < FITS or fit[best] - fit[0] < CLOSER:
        return None
    if fit[best] - sorted(fit)[-2] < CLEAR:  # two projects fit about as well: no telling which is closer
        return None
    return Suggestion(
        kind="improve",
        title="Put your closest project first",
        detail="Of your projects, this one is the closest to the job's work, above all to "
        f"\u201c{_short(duties[int(sims[best].argmax())], 90)}\u201d. Recruiters read the first one most.",
        quotes=[_short(projects[best].split("\n")[0])],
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


def _join(names: list[str]) -> str:
    """ "A", "A and B", "A, B and C"."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _is_degree(name: str) -> bool:
    """A requirement that is a degree, or any one of several ("B.Tech / B.E. or BCA")."""
    terms = [term_for(option) for option in name.split(" or ")]
    return all(t is not None and t.kind == "degree" for t in terms)


def _is_tool(name: str) -> bool:
    """A requirement that is a skill or a tool: not a degree, and not a soft skill."""
    return term_for(name) is not None and not _is_degree(name) and name.lower() not in coach.SOFT


def _written_oddly(name: str, cv: str) -> str | None:
    """How the CV writes a skill an ATS would miss: "Postgre SQL", "Power-BI", "Pyhton". None if it isn't there."""
    for option in name.split(" or "):
        term = term_for(option)
        for spelling in [option, *([term.name] if term else [])]:
            parts = re.findall(r"[a-z]+|\d+", spelling.lower())
            if sum(map(len, parts)) < 5:
                continue
            loose = re.compile(r"(?<![a-z])" + r"[\s\-_.]{0,2}".join("".join(parts)) + r"(?![a-z])", re.I)
            m = loose.search(cv)
            if m and m.group(0).lower() != spelling.lower() and "\n" not in m.group(0):
                return m.group(0)
        if option in coach.CANON:
            for word in dict.fromkeys(re.findall(r"[A-Za-z]{5,20}", cv[:50_000])):
                if coach.one_slip(word, option):
                    return word
    return None


def _headline_tip(*, cv, job_level, lines, req, screened, title, title_line, top_text) -> Suggestion | None:
    """One line under the name that carries the job's title and the matching skills: both are what a recruiter and
    an ATS look for first. Made only from what the CV already says; None when it has it, or when it wouldn't fit."""
    skills: list[str] = []
    for f in [*screened.must, *[f for f in screened.nice if f.name not in req.mentioned]]:
        if f.found and not f.via and _is_tool(f.name) and f.name not in coach.NOT_SHOWN_IN_USE:
            # of an either-or requirement, the one the CV uses most
            option = max(f.name.split(" or "), key=lambda o: _use(o, cv))
            skills += [option] if option not in skills else []
    late = [n for n in skills if (t := term_for(n)) and not t.pattern.search(top_text)]
    share = screened.must_found / len(screened.must) if screened.must else None
    fits = job_level != "senior" and (share is None or share >= 0.5)
    now = coach.headline(lines)
    if title and not title_line and fits:
        # Filled up with the CV's own most-used tools, a language first; Excel and ML libraries for data jobs only.
        data_job = bool(re.search(r"\b(?:data|machine|ml|ai|scien\w+|research\w*|analy\w+)\b", title, re.I))
        families = [f for f in jobpost.FAMILIES if data_job or not f & {"TensorFlow", "Excel"}]
        tools = {n for family in families for n in family if _times(n, cv)}
        used = {n: times for n in tools if (times := _use(n, cv)) >= 2}
        mine = sorted(used, key=lambda n: (-(n in jobpost.FAMILIES[0]), -used[n], n))
        mine = [n for i, n in enumerate(mine) if i == 0 or n not in jobpost.FAMILIES[0]]
        best = list(dict.fromkeys([*[n for n in skills if n.lower() not in title.lower()][:3], *mine]))[:3]
        if not best:
            return None  # nothing in the CV to put beside the title yet
        after = " | ".join([coach.headline_title(title), ", ".join(best)])
        return Suggestion(
            kind="improve" if now else "add",
            title="Put the job's title in a headline under your name",
            detail=f"The job is “{coach.headline_title(title)}” and your CV never says it. Recruiters and ATS "
            "search for the title. One line with it and your matching skills also puts them in the part read first. "
            "Use it only if this is the work you want.",
            examples=[{"before": now, "after": after}],
            priority=2,
        )
    if len(late) >= 2 and len(late) * 2 > len(skills):
        lead = coach.headline_title(title) if title else None
        return Suggestion(
            kind="improve",
            title="Move " + _join(late[:4]) + " near the top",
            priority=2,
            detail="Your CV has them, but below the part a recruiter reads first. A short line under your name puts "
            "them in view.",
            examples=[{"before": now, "after": " | ".join([*([lead] if lead else []), ", ".join(skills[:4])])}],
        )
    return None


def _missing_tips(*, cv, encode, jd, screened, work) -> list[Suggestion]:
    """What to do about each skill the job asks for and the CV doesn't show. One tip, not one per skill: add the
    ones that are true; for the rest, the closest thing the CV has, which is the quickest to build on."""
    out = []
    missing = []
    for f in screened.must:
        if f.found or f.name.lower() in coach.SOFT:
            continue
        if _is_degree(f.name):
            out.append(
                Suggestion(
                    kind="add",
                    title="Name your degree the way the job does",
                    detail=f"The job asks for {f.name}, and no degree like that was found in your CV. If you have "
                    "or are studying for one, write its usual short name under Education. If yours is a different "
                    "degree, ask whether it counts before you apply.",
                    priority=1,
                )
            )
            continue
        written = _written_oddly(f.name, cv)
        if written:
            out.append(
                Suggestion(
                    kind="improve",
                    title=f"Write “{written}” as “{f.name}”",
                    detail="The job asks for it and you have it, but an ATS matches exact words, so it may be missed.",
                    quotes=[_quote_with(written, cv)],
                    priority=1,
                )
            )
        else:
            missing.append(f.name)
    if not missing:
        return out
    missing.sort(key=lambda n: -_times(n, jd))
    places: dict[str, str] = {}
    if encode is not None:
        try:
            places = _places(missing, jd, work, encode)
        except Exception:  # noqa: BLE001 - the meaning model is extra
            places = {}
    have = {t.name for t in known() if t.kind == "skill" and t.pattern.search(cv[:50_000])}
    for found in [*screened.must, *screened.nice]:
        have |= {found.name} if found.found else set()
    close = {n: other for n in missing if (other := coach.near(n, have))}
    shown, more = missing[:5], len(missing) - 5
    one = len(missing) == 1
    detail = (
        ("The job asks for it and your CV doesn't mention it. " if one else "The job asks for these and your CV ")
        + ("" if one else "doesn't mention them. ")
        + ("If you've used it" if one else "Add the ones you've used")
        + (", put it" if one else ":")
        + " in your skills and in the project or internship line where you used it. Never add a skill you don't "
        "have: interviews check."
    )
    if close:
        pairs = [f"{n} (you have {other})" for n, other in list(close.items())[:2]]
        detail += " Quickest to learn from what you already have: " + _join(pairs) + "."
    if places:
        detail += " Did you use " + ("it" if one else "any of them") + " here?"
    out.append(
        Suggestion(
            kind="add",
            title=f"Add {_join(shown)}"
            + (f" and {more} more" if more > 0 else "")
            + ", if you have "
            + ("it" if one else "them"),
            priority=1,
            detail=detail,
            quotes=[_short(q) for q in list(dict.fromkeys(places.values()))[:2]],
            source="meaning" if places else "rules",
        )
    )
    return out


def _quote_with(words: str, text: str) -> str:
    """The line of `text` that has these words."""
    return _short(next((line.strip() for line in text.splitlines() if words in line), words))


def _times(name: str, text: str) -> int:
    term = term_for(name)
    return len(term.pattern.findall(text)) if term else 0


def _use(name: str, cv: str) -> int:
    """How much a CV uses a skill: by its name, and by tools that need it (each FastAPI counts for Python)."""
    term = term_for(name)
    return _times(name, cv) + sum(_times(n, cv) for n in term.implied_by) if term else 0


def _the_match(*, cv, encode, jd, job_level, lines, points, req, screened, suggestions, title, title_line, top_text):
    """Part of the CV check: the match: must-haves count twice, nice-to-haves and the job's title once."""
    weight = 2 * len(screened.must) + len(screened.nice) + (1 if title else 0)
    got = 2 * screened.must_found + screened.nice_found + (1 if title_line else 0)
    match = round(100 * got / weight) if weight and (screened.must or screened.nice) else None
    counts = {
        f.name: [_times(f.name, jd[:20_000]), _times(f.name, cv[:50_000])] for f in [*screened.must, *screened.nice]
    }
    headline = _headline_tip(
        cv=cv,
        job_level=job_level,
        lines=lines,
        req=req,
        screened=screened,
        title=title,
        title_line=title_line,
        top_text=top_text,
    )
    if headline:
        suggestions.append(headline)
    school = bool(SCHOOL.search(jd)) and not SCHOOL.search(cv)
    work = _work_lines(points)
    if work:
        # Skills the job wants that the CV lists but no project or internship uses: show them in use. The ones the
        # job repeats most come first.
        shown = "\n".join([*work, *_under(points, "Projects", "Experience")])
        unused = [
            f
            for f in [*screened.must, *screened.nice]
            if f.found
            and not f.via
            and f.name not in req.mentioned
            and _is_tool(f.name)
            and not set(f.name.split(" or ")) & coach.NOT_SHOWN_IN_USE
            and (t := term_for(f.name)) is not None
            and not _shown_in(t, shown)
        ]
        unused.sort(key=lambda f: -counts[f.name][0])
        if unused:
            names = _join([_the_option(f.name, cv) for f in unused[:3]])
            suggestions.append(
                Suggestion(
                    kind="improve",
                    title=f"Show {names} in a project or internship",
                    priority=3,
                    detail=f"Your CV lists {names}, but none of your project or internship lines uses "
                    + ("it" if len(unused) == 1 else "them")
                    + ". Screeners trust a skill they can see in use: name it in the line about the work where "
                    "you used it.",
                    quotes=[unused[0].quote] if unused[0].quote else [],
                )
            )
    missing = [t for t in _missing_tips(cv=cv, encode=encode, jd=jd, screened=screened, work=work)]
    if school:  # "Add your 10th and 12th marks" says it better
        missing = [t for t in missing if not SCHOOL.search(t.title + t.detail)]
    suggestions.extend(missing)
    for f in screened.must:
        if f.found and f.via:
            suggestions.append(
                Suggestion(
                    kind="improve",
                    title=f"Write “{f.name}” as well as “{f.via}”",
                    priority=2,
                    detail=f"The job says {f.name}; your CV says {f.via}. Many ATS match the exact words.",
                    quotes=[f.quote] if f.quote else [],
                )
            )
    wishes = [f.name for f in screened.nice if not f.found and f.name not in req.mentioned and _is_tool(f.name)]
    if wishes:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Nice to have: " + _join(wishes[:4]),
                priority=4,
                detail="The job would like "
                + ("it" if len(wishes) == 1 else "these")
                + " too, but doesn't require "
                + ("it" if len(wishes) == 1 else "them")
                + ". Add any you've really used.",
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
    return counts, got, match, school, weight, work


def _the_option(name: str, cv: str) -> str:
    """The part of an either-or requirement the CV shows most: "Python" for "Java or Python or Go"."""
    return max(name.split(" or "), key=lambda o: _use(o, cv))


def _shown_in(term, text: str) -> bool:
    """Whether the text shows a skill, by name or through one that needs it (FastAPI shows Python)."""
    needs = [t for t in (term_for(n) for n in term.implied_by) if t]
    return bool(term.pattern.search(text)) or any(t.pattern.search(text) for t in needs)


def _skim(*, asks_degree, lines, points, screened, suggestions, top, top_text):
    """Part of the CV check: the 7-second view."""
    first = lines[0] if lines else ""
    asked = [*screened.must, *screened.nice]
    tools = [f.name for f in asked if f.found and _is_tool(f.name)]
    musts = {f.name for f in screened.must}
    # What can be seen at a glance: a language or a tool, before "data structures".
    plain = [n for n in tools if n not in coach.NOT_SHOWN_IN_USE]
    names = [n for n in plain if n in musts] or plain or tools
    top_found = [n for n in names if (t := term_for(n)) and t.pattern.search(top_text)]
    degree = next((t for t in known() if t.kind == "degree" and t.pattern.search(top_text)), None)
    skim = [
        Item(
            name="Your name first",
            ok=bool(first) and len(first.split()) <= 6 and not EMAIL.search(first) and not _heading(first),
            quote=first or None,
        ),
        Item(
            name="Email or phone",
            ok=bool(EMAIL.search(top_text) or _phone(top_text)),
            quote=_first(EMAIL, top) or _first(PHONE, top),
        ),
        Item(name="Your degree", ok=degree is not None, quote=_first(degree.pattern, top) if degree else None),
        Item(
            name="The job's skills",
            ok=bool(names) and len(top_found) * 2 >= len(names),
            quote=", ".join(top_found) or None,
        ),
    ]
    where = next((i for i, line in enumerate(lines) if _heading(line) == "Education"), None)
    if degree is None and where is not None and where > len(lines) / 2:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Put your education higher",
                detail="For a fresher, the degree, college, year and CGPA are among the first things recruiters "
                "look for"
                + (", and this job asks about them" if asks_degree else "")
                + ". Yours start in the lower half of the CV.",
                priority=2 if asks_degree else 3,
            )
        )
    return skim


def _readable(*, abroad, cv, headings, images, lines, ocr, suggestions, technical, title, title_line, top_text, words):
    """Part of the CV check: what an ATS can read."""
    readable = [
        Item(name="Text an ATS can read", ok=not ocr and words >= 30),
        Item(name="Length", ok=150 <= words <= 900, quote=f"{words} words"),
        Item(name="Email", ok=bool(EMAIL.search(cv)), quote=_first(EMAIL, lines)),
        Item(name="Phone number", ok=_phone(cv), quote=_first(PHONE, lines) or _first(PHONE_ABROAD, lines)),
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
                detail=f"Your CV has {words} words; one page holds 400 to 700. Give each project and internship two or "
                "three lines: what you made, with what, and what came of it.",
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
    unnamed = [name for name in ("Education", "Skills") if name not in headings]
    if unnamed:
        one = len(unnamed) == 1
        suggestions.append(
            Suggestion(
                kind="add",
                title=f"Add {'a heading' if one else 'headings'} called {_join([f'“{n}”' for n in unnamed])}",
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
    lost = [what for what, there in (("email", EMAIL.search(cv)), ("phone number", _phone(cv))) if not there]
    if lost:
        suggestions.append(
            Suggestion(
                kind="add",
                title="Add your " + _join(lost) + " at the top",
                priority=1,
                detail="A recruiter who likes your CV needs a way to reach you, and an ATS files you under "
                + ("it." if len(lost) == 1 else "them."),
            )
        )
    elif not LINK.search(cv) and not PROFILE.search(top_text):
        suggestions.append(
            Suggestion(
                kind="add",
                title="Add your LinkedIn or GitHub link" if technical else "Add your LinkedIn link",
                priority=4,
                detail="Recruiters often check "
                + ("them for technical roles" if technical else "it for freshers")
                + ". Write the address out (linkedin.com/in/…), so it also works on paper.",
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


def _writing(*, suggestions, points, work):
    """Part of the CV check: how the lines are written."""
    body = [line for line, _ in points[1:] if len(line.split()) >= 6 and not _heading(line)]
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
    plain = [line for line in work if not DIGIT.search(line) and not NO_NUMBER.match(line)]
    # Not every line needs a number: this is for a CV where most have none.
    if len(plain) >= 2 and len(plain) * 2 >= len(work):
        asks = [(line, coach.number_for(line)) for line in plain]
        best = sorted(asks, key=lambda a: a[1] is None)[:MAX_QUOTES]
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Add numbers to show results",
                detail=f"{len(plain)} of your {len(work)} project and internship lines have no number. A number makes "
                "a line easy to remember and to believe. Use only real ones; the question after each line says which "
                "number would help.",
                quotes=[_short(line) + (f" → {ask}" if ask else "") for line, ask in best],
                priority=2 if len(plain) == len(work) else 3,
            )
        )
    long = [line for line in body if len(line.split()) > 60]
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


def _content(*, cv, file_kind, file_layout, jd, lines, readable, suggestions, work):
    """Part of the CV check: content: measurable results, spelling, dates, soft skills."""
    with_numbers = [line for line in work if DIGIT.search(line)]
    readable.append(
        Item(
            name="Measurable results",
            ok=len(with_numbers) >= 2,
            quote=f"{len(with_numbers)} of {len(work)} project and internship lines have a number" if work else None,
        )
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
    asked = coach.soft_skills(jd[:20_000], cv[:50_000])
    soft = [Item(name=name, ok=line is not None, quote=_short(line) if line else None) for name, line, _ in asked]
    unshown = [(name, example) for name, line, example in asked if not line and name in coach.WORTH_SHOWING][:2]
    if unshown:
        names = _join([n for n, _ in unshown])
        suggestions.append(
            Suggestion(
                kind="add",
                title=f"Show {names} with an example",
                detail=f"The job asks for {names}. Don't just list "
                + ("it: show it" if len(unshown) == 1 else "them: show them")
                + " in a project or internship line, like \u201c"
                + unshown[0][1]
                + "\u201d. Use your own real example.",
                priority=3,
            )
        )
    for item, tip in _layout_items(file_layout or Layout()):
        readable.append(item)
        if tip:
            suggestions.append(tip)
    pages = (file_layout or Layout()).pages
    if pages and pages > 1:
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Cut it to one page",
                detail=f"Your CV is {pages} pages. For a student or fresher one page is the norm: keep what matches "
                "this job and drop the rest.",
                priority=3 if pages == 2 else 2,
            )
        )
    if file_kind is not None:
        readable.insert(
            0,
            Item(
                name="A file type an ATS reads (PDF or Word)", ok=file_kind in ("pdf", "docx", "text"), quote=file_kind
            ),
        )
    return soft


def _years_text(years: set[str]) -> str:
    """ "2028", "2027 or 2028", "2028 to 2031"."""
    found = sorted(years)
    if len(found) >= 3 and int(found[-1]) - int(found[0]) == len(found) - 1:
        return f"{found[0]} to {found[-1]}"
    return " or ".join(found)


def _fit(*, cv, jd, lines, req, school, screened, suggestions, title, job_level):
    """Part of the CV check: can the student apply, and does the job suit a fresher. Returns the checklist, the
    notes, and the notes that say a company may turn the student down whatever the CV says."""
    fit = [
        Item(
            name="The job's level",
            ok=job_level != "senior",
            quote={"senior": "a senior role", "entry": "open to freshers"}.get(job_level or "", "not stated"),
        )
    ]
    if job_level == "senior":
        suggestions.append(
            Suggestion(
                kind="improve",
                title="Look for junior or graduate roles too",
                detail=f"“{title}” is a senior role, and freshers are rarely shortlisted for it. Apply "
                "if you like, and also search for the same work with junior, trainee or graduate in the title.",
                priority=2,
            )
        )
    notes: list[str] = []
    blockers: list[str] = []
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
    study = study_level(jd)
    if study:
        ok = bool(HIGHER.search(cv))
        fit.append(Item(name="Level of study", ok=ok, quote=f"the job is for {study} students"))
        if not ok:
            blockers.append(
                f"This job is for {study} students, and your CV doesn't show one. Look for the same company's "
                "role for undergraduates."
            )
    batches = batch_years(jd)
    year = _graduation_year(lines)
    if batches:
        wants = _years_text(batches)
        fit.append(
            Item(
                name="Your batch",
                ok=bool(year) and year in batches,
                quote=f"the job wants {wants}; your CV says {year or 'no year'}",
            )
        )
        if year and year not in batches:
            blockers.append(
                f"This job is for the {wants} batch, and your CV says {year}. "
                "Check that you can apply before you spend time on it."
            )
    if req.min_cgpa is not None and screened.cgpa is not None:
        ok = screened.cgpa >= req.min_cgpa
        fit.append(
            Item(name="Your CGPA", ok=ok, quote=f"the job asks for {req.min_cgpa:g}; your CV says {screened.cgpa:g}")
        )
        if not ok:
            blockers.append(
                f"This job asks for a CGPA of {req.min_cgpa:g} or more, and your CV says {screened.cgpa:g}. Many "
                "companies filter on this before a person reads the CV. Ask the recruiter or your placement cell "
                "whether it's strict."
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
    return fit, notes, blockers


def _abroad(*, abroad, cv, jd, lines, screened, suggestions):
    """Part of the CV check: applying abroad."""
    if abroad:
        phone = _first(PHONE, lines)
        if phone and not CODE.search(phone) and not PHONE_ABROAD.search(cv):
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
        if VISA.search(jd) and not VISA.search(cv):
            suggestions.append(
                Suggestion(
                    kind="add",
                    title="Say whether you need a visa",
                    detail="The job mentions visas or the right to work. One line near your contact details, such "
                    "as “Indian citizen; will need visa sponsorship”, answers it before it's asked.",
                    priority=2,
                )
            )


MAX_TIPS = 10  # things to add or improve; more is a list nobody finishes. Removing a line is quick, so those all stay.
# Among the things that matter most: an ID number on show, then a way to reach the student.
FIRST = ("Remove your ", "Add your email", "Add your phone", "Upload your CV")


def _second_look(tips: list[Suggestion]) -> list[Suggestion]:
    """Every suggestion is looked at again beside the others before it is shown. Out go: the same advice twice,
    advice on rewording a line that another tip says to remove, a third tip about the same line, and small points
    when there are bigger ones to fix first."""
    tips = sorted(tips, key=lambda t: (t.priority, not t.title.startswith(FIRST)))
    going = {q for t in tips if t.kind == "remove" for q in t.quotes}
    seen: set[str] = set()
    used: dict[str, int] = {}
    out: list[Suggestion] = []
    for tip in tips:
        if tip.title in seen:
            continue
        if tip.kind == "improve" and (tip.quotes or tip.examples):
            quotes = [q for q in tip.quotes if q not in going and used.get(q, 0) < 2]
            examples = [e for e in tip.examples if not e.get("before") or _short(e["before"]) not in going]
            if not quotes and not examples:
                continue  # every line it was about is going, or has enough advice already
            tip = tip.model_copy(update={"quotes": quotes, "examples": examples})
        seen.add(tip.title)
        for q in tip.quotes:
            used[q] = used.get(q, 0) + 1
        out.append(tip)
    work = [t for t in out if t.kind != "remove"]
    big = [t for t in work if t.priority <= 3][:MAX_TIPS]
    small = [t for t in work if t.priority > 3][: min(3, MAX_TIPS - len(big))]
    return [t for t in out if t.kind == "remove" or t in big or t in small]


# What an ATS needs, and how much each one matters: unreadable text loses everything, a missing heading some.
READY_WEIGHT = {
    "Text an ATS can read": 5,
    "A file type an ATS reads (PDF or Word)": 3,
    "Email": 3,
    "Phone number": 3,
    "A “Education” section": 2,
    "A “Skills” section": 2,
    "A projects or experience section": 2,
    "Contact details in the main text": 2,
    "One column": 2,
    "No tables or text boxes": 2,
}


def _ready(readable: list[Item]) -> int:
    """0 to 100: how well an ATS can read this CV, whatever the job. The job's title belongs to the match."""
    items = [i for i in readable if i.name != "The job's title"]
    total = sum(READY_WEIGHT.get(i.name, 1) for i in items)
    return round(100 * sum(READY_WEIGHT.get(i.name, 1) for i in items if i.ok) / total) if total else 0


def _for_a_student(req: Requirements, cv: str) -> Requirements:
    """The requirements without soft skills, which are looked for by what shows them (coach.SOFT), and without
    "12th pass" when the CV names a degree: nobody studies for one without it."""
    degrees = [t for t in known() if t.kind == "degree" and t.name != "12th pass"]
    has_degree = any(t.pattern.search(cv[:50_000]) for t in degrees)

    def keep(name: str) -> bool:
        return name.lower() not in coach.SOFT and not (has_degree and name == "12th pass")

    return req.model_copy(update={k: [n for n in getattr(req, k) if keep(n)] for k in ("must", "nice", "mentioned")})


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
    cv, post = normalise(cv), normalise(jd)
    jd = jobpost.wanted(post)  # what the job says, without the company's story, benefits and legal text
    found_region, region_found = region_of(post)
    if region == "auto":
        region = found_region
    else:
        region_found = False
    abroad = region == "abroad"
    req = _for_a_student(parse_jd(post), cv)
    screened = screen_text(cv, req, "Your CV", ocr=ocr)
    lines, points = _lines(cv), _points(cv)
    top = _top(lines)
    top_text = "\n".join(top)
    words = len(WORDS.findall(cv))
    headings = {
        h for h in (_heading(line) or (":" in line[:30] and _heading(line.split(":", 1)[0])) for line in lines) if h
    }
    title = coach.job_title(post)
    title_line = coach.title_in(cv, title)
    job_level = coach.level(jd, title)
    suggestions: list[Suggestion] = []

    # ---- the match: must-haves count twice, nice-to-haves and the job's title once ----
    counts, got, match, school, weight, work = _the_match(
        cv=cv,
        encode=encode,
        jd=jd,
        job_level=job_level,
        lines=lines,
        points=points,
        req=req,
        screened=screened,
        suggestions=suggestions,
        title=title,
        title_line=title_line,
        top_text=top_text,
    )

    # ---- the 7-second view ----
    skim = _skim(
        asks_degree=req.min_cgpa is not None or bool(batch_years(jd)),
        lines=lines,
        points=points,
        screened=screened,
        suggestions=suggestions,
        top=top,
        top_text=top_text,
    )

    # ---- what an ATS can read ----
    readable = _readable(
        abroad=abroad,
        cv=cv,
        headings=headings,
        images=images,
        lines=lines,
        ocr=ocr,
        suggestions=suggestions,
        technical=any(o in family for n in [*req.must, *req.nice] for o in n.split(" or ") for family in TECHNICAL),
        title=title,
        title_line=title_line,
        top_text=top_text,
        words=words,
    )

    # ---- what doesn't belong ----
    _not_belonging(abroad=abroad, lines=lines, suggestions=suggestions)

    # ---- how the lines are written ----
    plain, weak = _writing(points=points, suggestions=suggestions, work=work)

    # ---- content: measurable results, spelling, dates, soft skills ----
    soft = _content(
        cv=cv,
        file_kind=file_kind,
        file_layout=file_layout,
        jd=jd,
        lines=lines,
        readable=readable,
        suggestions=suggestions,
        work=work,
    )

    # ---- the fit: can the student apply, and does the job suit a fresher ----
    fit, notes, blockers = _fit(
        cv=cv,
        jd=jd,
        job_level=job_level,
        lines=lines,
        req=req,
        school=school,
        screened=screened,
        suggestions=suggestions,
        title=title,
    )

    # ---- applying abroad ----
    _abroad(abroad=abroad, cv=cv, jd=post, lines=lines, screened=screened, suggestions=suggestions)

    matched: list[dict] = []
    if encode is not None:
        try:
            matched, more = _meaning(points, post, encode)
            suggestions.extend(more)
            # Which project leads matters when the rest fits: not for a job asking for skills the CV doesn't have.
            fits = not screened.must or screened.must_found * 2 >= len(screened.must)
            order = _project_order(points, post, encode) if fits else None
            if order:
                suggestions.append(order)
        except Exception:  # noqa: BLE001 - the meaning model is extra; the rest of the check stands
            matched = []
    if match is None:
        notes.append(
            "The job description doesn't name skills or degrees OfferSeal knows, so there is no match score. "
            "Paste the full description, with its requirements."
        )
    must_share = screened.must_found / len(screened.must) if screened.must else None
    if must_share is not None and len(screened.must) >= 4 and must_share < 0.4:
        notes.append(
            f"Your CV shows {screened.must_found} of this job's {len(screened.must)} must-haves. Jobs closer to what "
            "you can already show are a better use of today; come back to this one once you've built something with "
            + _join([n for n in screened.missing if _is_tool(n)][:2] or ["those skills"])
            + "."
        )
    elif match is not None and len(screened.must) + len(screened.nice) <= 2:
        notes.append(
            "This post names very few skills, so the match says little either way. Your projects and the first lines "
            "of your CV matter more here."
        )
    suggestions = _second_look(suggestions)
    skim_ok = sum(item.ok for item in skim)
    read_ok = sum(item.ok for item in readable)
    outlook: Literal["strong", "fair", "weak"] | None = None
    if must_share is not None:
        if ocr or words < 30 or must_share < 0.5 or blockers:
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
        notes=[*blockers, *notes],
        blockers=blockers,
        ready=_ready(readable),
        rewrite=[line for line in dict.fromkeys([*weak, *plain]) if not _junk(line)][:5],
        facts={
            "title": _short(_lines(post)[0], 80) if post.strip() else "",
            "duties": [_short(line, 160) for line in _duties(post)[:8]],
            "job_skills": [f.name for f in [*screened.must, *screened.nice]][:15],
            "cv_skills": [t.name for t in known() if t.kind != "degree" and t.pattern.search(cv[:20_000])][:20],
            "degree": [t.name for t in known() if t.kind == "degree" and t.pattern.search(cv[:20_000])][:3],
            "projects": [_short(text.replace("\n", ": ", 1).split("\n")[0], 120) for text in _projects(points)[:4]],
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
        job_warnings=job_warnings(post) if check_job and post.strip() else [],
    )
