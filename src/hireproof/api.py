"""The Python library: check an offer, or verify a signed letter, from your own code.

    import hireproof

    report = hireproof.check_text("Pay the registration fee of Rs 1,500 to confirm your seat.")
    report.warnings.kind      # "serious", "caution" or "none"
    report.proof.kind         # "signed", "mismatch", "unverified" or "not_signed"

    report = hireproof.check_file("offer.pdf")           # PDF, screenshot, photo or .eml
    report = hireproof.verify("https://…/v#eyJ…", letter_text=open("letter.txt").read())

A HireProof QR code is always checked against the company's hiring.json, which means one HTTPS request
to the company's website. `online=True` also looks up the domain's age and the company's website.
Nothing is stored. The report is a list of signals with quoted evidence, never a verdict.
"""

from __future__ import annotations

from pathlib import Path

from hireproof import engine
from hireproof.proof.company import CompanyFiles, OnlineCompanyFiles
from hireproof.report import Document, Report


def _lookups(online: bool):
    if not online:
        return None
    from hireproof.lookups import OnlineLookups

    return OnlineLookups()


def read_document(data: bytes, filename: str = "", company_domain: str | None = None) -> Document:
    """The offer in a file's bytes: PDF, image, email file, or plain text (including pasted email source)."""
    from hireproof.extract import email_from_paste, extract, sniff, to_document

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
) -> Report:
    """Check an offer's text. `company_domain` is the website you know is the company's (optional)."""
    doc = read_document(text.encode("utf-8"), "", company_domain)
    if code:
        doc.code = code
    return engine.run(doc, files or OnlineCompanyFiles(), lookups=_lookups(online))


def check_file(
    file: str | Path | bytes,
    *,
    filename: str = "",
    company_domain: str | None = None,
    online: bool = False,
    files: CompanyFiles | None = None,
) -> Report:
    """Check an offer in a file: a path, or the file's bytes (then pass `filename` if you know it).
    Raises hireproof.extract.ExtractError when the file can't be read."""
    if isinstance(file, bytes):
        data = file
    else:
        path = Path(file)
        data, filename = path.read_bytes(), filename or path.name
    return engine.run(
        read_document(data, filename, company_domain), files or OnlineCompanyFiles(), lookups=_lookups(online)
    )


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
