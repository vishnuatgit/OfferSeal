"""The Python library: check an offer, or verify a signed letter, from your own code.

    import offerseal

    report = offerseal.check_text("Pay the registration fee of Rs 1,500 to confirm your seat.")
    report.warnings.kind      # "serious", "caution" or "none"
    report.proof.kind         # "signed", "mismatch", "caution" (past its end date), "unverified", "not_signed"

    report = offerseal.check_file("offer.pdf")           # PDF, screenshot, photo or .eml
    report = offerseal.verify("https://…/v#eyJ…", letter_text=open("letter.txt").read())

A OfferSeal QR code is always checked against the company's hiring.json, which means one HTTPS request
to the company's website. `online=True` also looks up the domain's age and the company's website.
Nothing is stored. The report is a list of signals with quoted evidence, never a verdict.
"""

from __future__ import annotations

from pathlib import Path

from offerseal import engine
from offerseal.proof.company import CompanyFiles, OnlineCompanyFiles
from offerseal.report import Document, Report


def _lookups(online: bool):
    if not online:
        return None
    from offerseal.lookups import OnlineLookups

    return OnlineLookups()


def _colleges(college_domain: str | None):
    if not college_domain:
        return None
    from offerseal.proof.college import college_files

    return college_files()


def read_document(data: bytes, filename: str = "", company_domain: str | None = None) -> Document:
    """The offer in a file's bytes: PDF, image, email file, or plain text (including pasted email source)."""
    from offerseal.extract import email_from_paste, extract, sniff, to_document

    if sniff(data, filename) in ("pdf", "image", "email"):
        return to_document(extract(data, filename), company_domain)
    text = data.decode("utf-8", "replace")
    pasted = email_from_paste(text)
    return to_document(pasted, company_domain) if pasted else Document(text=text, company_domain=company_domain)


def check_text(
    text: str,
    *,
    company_domain: str | None = None,
    code: str | None = None,
    online: bool = False,
    files: CompanyFiles | None = None,
    college_domain: str | None = None,
) -> Report:
    """Check an offer's text. `company_domain` is the website you know is the company's (optional);
    `college_domain` is your college's website, to compare the offer with its recruiter list (placements.json)."""
    doc = read_document(text.encode("utf-8"), "", company_domain)
    if code:
        doc.code = code
    doc.college_domain = college_domain
    return engine.run(doc, files or OnlineCompanyFiles(), lookups=_lookups(online), colleges=_colleges(college_domain))


def check_file(
    file: str | Path | bytes,
    *,
    filename: str = "",
    company_domain: str | None = None,
    online: bool = False,
    files: CompanyFiles | None = None,
    college_domain: str | None = None,
) -> Report:
    """Check an offer in a file: a path, or the file's bytes (then pass `filename` if you know it).
    Raises offerseal.extract.ExtractError when the file can't be read."""
    if isinstance(file, bytes):
        data = file
    else:
        path = Path(file)
        data, filename = path.read_bytes(), filename or path.name
    doc = read_document(data, filename, company_domain)
    doc.college_domain = college_domain
    return engine.run(doc, files or OnlineCompanyFiles(), lookups=_lookups(online), colleges=_colleges(college_domain))


def verify(
    code: str,
    *,
    letter_text: str = "",
    online: bool = False,
    files: CompanyFiles | None = None,
) -> Report:
    """Verify a signed code or verify link. With `letter_text`, also compare the letter with what was signed."""
    doc = Document(text=letter_text, code=code, source="code")
    return engine.run(doc, files or OnlineCompanyFiles(), lookups=_lookups(online))


def screen_cvs(
    cvs: list[str | Path | tuple[str, bytes]],
    *,
    jd: str | None = None,
    must: list[str] | str | None = None,
    nice: list[str] | str | None = None,
    min_cgpa: float | None = None,
    blind: bool = False,
):
    """Screen CVs (paths, or (file name, bytes) pairs) against a job description, or against requirements you
    give yourself. Returns offerseal.screen.Screening: CVs sorted by how many requirements each mentions, with
    quotes. It never judges people; read the CVs before you decide."""
    from offerseal import screen

    if must is None and nice is None and jd:
        req = screen.parse_jd(jd)
        if min_cgpa is not None:
            req.min_cgpa = min_cgpa
    else:
        join = lambda v: "\n".join(v) if isinstance(v, list) else (v or "")  # noqa: E731
        req = screen.requirements_from(join(must), join(nice), min_cgpa)
    files = []
    for cv in cvs:
        if isinstance(cv, tuple):
            files.append(cv)
        else:
            path = Path(cv)
            files.append((path.name, path.read_bytes()))
    return screen.screen(files, req, blind=blind)
