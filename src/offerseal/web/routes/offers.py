"""Students' pages: check an offer, share from the phone, verify a letter, check a recruiter, and the
check and verify API."""

from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from offerseal import engine
from offerseal.data import sample as find_sample
from offerseal.extract import NothingFound, email_from_paste, to_document
from offerseal.proof.domains import plain_domain
from offerseal.report import Contact, Document, Report
from offerseal.text import EMAIL, PHONE, normalise
from offerseal.web import hindi
from offerseal.web.common import MAX_TEXT, CheckIn, VerifyIn, ascii_domain, highlight, letter_words


def register(app, s) -> None:
    files, lookups, colleges, stats, page, show, read_upload, in_read_slot = (
        s.files,
        s.lookups,
        s.colleges,
        s.stats,
        s.page,
        s.show,
        s.read_upload,
        s.in_read_slot,
    )

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return page(request, "home.html", nav="check")

    @app.get("/hi", response_class=HTMLResponse)
    def home_hindi(request: Request):
        return page(request, "hi.html", nav="check", hi=True)

    @app.get("/check")
    def check_again():
        """Back or Forward onto a result: the result isn't kept (it held the offer), so start again."""
        return RedirectResponse("/", status_code=303)

    @app.post("/share", response_class=HTMLResponse)
    async def share_page(
        request: Request,
        title: str = Form(""),
        text: str = Form(""),
        url: str = Form(""),
        file: UploadFile | None = File(None),
    ):
        """Android's share sheet, once OfferSeal is installed: a screenshot or text shared from WhatsApp, Gmail or
        the gallery is checked straight away, with no saving and uploading."""
        has_file = file is not None and bool(file.filename)
        shared = "\n".join(part for part in (title, text, url) if part.strip())
        mode = "pdf" if has_file else "text"
        response = await check_page(
            request, text=shared[: MAX_TEXT + 1], company="", sample="", mode=mode, file=file, lang="", college=""
        )
        if response.status_code == 200:
            stats.add("checks.shared")
        return response

    @app.post("/check", response_class=HTMLResponse)
    async def check_page(
        request: Request,
        text: str = Form(""),
        company: str = Form(""),
        sample: str = Form(""),
        mode: str = Form(""),
        file: UploadFile | None = File(None),
        lang: str = Form(""),
        college: str = Form(""),
    ):
        error = None
        hi = lang == "hi"
        # The form's switch shows either the text box or the upload area; use only the one that was showing.
        if mode == "text":
            file = None
        elif mode == "pdf":
            text = ""
        example = find_sample(sample) if sample and not text.strip() else None
        if example:
            text = example["text"]
        extracted = None
        if file is not None and file.filename:
            extracted, problem = await read_upload(file)
            error = str(problem) if problem else None
        elif not error and len(text) > MAX_TEXT:
            error = "That is too long. Paste the offer itself (up to 100,000 characters)."
        elif text.strip():
            extracted = await run_in_threadpool(email_from_paste, text)  # pasted raw email source
        if not error and extracted is None and not text.strip():
            error = "Paste the offer's text, or upload a file."
        if error:
            kept = text if mode != "pdf" and len(text) <= MAX_TEXT else ""  # don't make them paste it again
            return page(
                request,
                "hi.html" if hi else "home.html",
                400,
                nav="check",
                error=error,
                company=company[:253],
                college_value=college[:253],
                mode=mode,
                text=kept,
                hi=hi,
            )
        company_domain = company or None
        doc = (
            to_document(extracted, company_domain) if extracted else Document(text=text, company_domain=company_domain)
        )
        doc.college_domain = ascii_domain(college.strip())[:253] or None
        # An uploaded PDF can make the checks re-stamp a sealed letter (several pypdf passes); gate that
        # heavy work under the read slots too, not just the reading above. Text-only checks stay ungated.
        try:
            if doc.file:
                report = await in_read_slot(engine.run, doc, files, None, lookups, colleges)
            else:
                report = await run_in_threadpool(engine.run, doc, files, None, lookups, colleges)
        except TimeoutError:
            raise HTTPException(503, "OfferSeal is busy right now. Please try again in a minute.") from None
        if not example:  # the built-in examples aren't real checks
            stats.record(report, "check")
        return page(
            request,
            "report.html",
            report=report,
            mode="check",
            hi=hi,
            hi_titles=hindi.TITLES,
            hi_headlines=hindi.HEADLINES,
            segments=highlight(normalise(doc.text), report),
            read_text=normalise(doc.text) if doc.ocr else None,
            sample_title=example["title"] if example else None,
        )

    @app.get("/v", response_class=HTMLResponse)
    def verify_page(request: Request):
        return page(request, "verify.html", nav="verify")

    @app.post("/v", response_class=HTMLResponse)
    async def verify_post(
        request: Request, code: str = Form(""), letter: str = Form(""), file: UploadFile | None = File(None)
    ):
        if not code.strip() and file is not None and file.filename:
            extracted, problem = await read_upload(file)
            if problem and not isinstance(problem, NothingFound):
                return page(request, "verify.html", 400, nav="verify", error=str(problem))
            if extracted is None or not extracted.code:
                return page(
                    request,
                    "verify.html",
                    400,
                    nav="verify",
                    error="No OfferSeal QR code was found in that file. Try a sharper screenshot of the QR code.",
                )
            code = extracted.code
            if not letter and letter_words(extracted.text, code) >= 12:
                letter = extracted.text  # a whole letter: compare it with what was signed; a bare QR code isn't one
        if not code.strip():
            return page(request, "verify.html", 400, nav="verify", error="Paste the code or the verify link.")
        if len(code) > 8192 or len(letter) > MAX_TEXT:
            return page(request, "verify.html", 400, nav="verify", error="That is too long to be a OfferSeal code.")
        report = await run_in_threadpool(
            engine.run, Document(text=letter, code=code, source="code"), files, None, lookups
        )
        return show(request, report, "verify")

    @app.get("/recruiter", response_class=HTMLResponse)
    def recruiter_page(request: Request):
        return page(request, "recruiter.html", nav="recruiter")

    @app.post("/recruiter", response_class=HTMLResponse)
    def recruiter_post(request: Request, company: str = Form(""), contact: str = Form(""), kind: str = Form("auto")):
        company, contact = company.strip()[:253], contact.strip()[:200]
        form = {"company": company, "contact": contact, "kind": kind}
        if not plain_domain(company.split("//")[-1].split("/")[0]):
            return page(
                request,
                "recruiter.html",
                400,
                nav="recruiter",
                error="Enter the company's website, for example example.com.",
                **form,
            )
        if not contact:
            return page(
                request,
                "recruiter.html",
                400,
                nav="recruiter",
                error="Enter the number, email address, agency or link that contacted you.",
                **form,
            )
        channel = None
        if kind == "auto":
            kind = (
                "email"
                if EMAIL.fullmatch(contact)
                else "phone"
                if PHONE.fullmatch(contact)
                else ("link" if "." in contact and " " not in contact else "agency")
            )
        elif kind == "whatsapp":
            kind, channel = "phone", "whatsapp"
        if kind not in {"email", "phone", "agency", "link"}:
            kind = "agency"
        doc = Document(
            company_domain=company, contacts=[Contact(kind=kind, value=contact, channel=channel)], source="recruiter"
        )
        return show(request, engine.run(doc, files, lookups=lookups), "recruiter")

    @app.post("/api/v1/check", response_model=Report)
    def api_check(body: CheckIn) -> Report | JSONResponse:
        if not (body.text.strip() or body.code or body.contacts or body.company_domain):
            return JSONResponse(
                {"error": "Nothing to check. Send the offer's text, a code, a contact or a company domain."},
                status_code=422,
            )
        doc = Document(
            text=body.text,
            company_domain=body.company_domain,
            code=body.code,
            contacts=body.contacts,
            source="api",
            college_domain=ascii_domain(body.college_domain or "") or None,
        )
        report = engine.run(doc, files, lookups=lookups, colleges=colleges)
        stats.record(report, "api")
        return report

    @app.post("/api/v1/verify", response_model=Report)
    def api_verify(body: VerifyIn) -> Report | JSONResponse:
        if not body.code.strip():
            return JSONResponse(
                {"error": "Send the code: the whole verify link, or the part after #."}, status_code=422
            )
        report = engine.run(Document(text=body.letter_text, code=body.code, source="code"), files, lookups=lookups)
        stats.record(report, "api")
        return report
