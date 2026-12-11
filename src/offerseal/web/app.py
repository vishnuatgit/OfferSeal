"""The web app: pages, the JSON API and the demo issuer. Nothing a user sends is stored or logged."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
from collections import Counter, OrderedDict
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile as StarletteUpload
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.middleware.gzip import GZipMiddleware

from offerseal import __version__, ats, engine, meaning, rewrite, screen
from offerseal.data import sample as find_sample
from offerseal.data import samples as all_samples
from offerseal.extract import ExtractError, NothingFound, email_from_paste, extract, to_document
from offerseal.lookups import Lookups, OnlineLookups
from offerseal.online import FetchError
from offerseal.proof import builder, qr, review
from offerseal.proof import college as placements
from offerseal.proof.company import CompanyFileError, OnlineCompanyFiles, StaticCompanyFiles
from offerseal.proof.domains import plain_domain
from offerseal.proof.stamp import StampError
from offerseal.proof.stamp import stamp as stamp_pdf
from offerseal.report import Contact, Document, Report, Status
from offerseal.text import EMAIL, PHONE, normalise
from offerseal.web import hindi, telegram
from offerseal.web.demo import Demo, make_demo
from offerseal.web.security import BodyLimit, RateLimiter, SecurityHeaders, StaticCache, UnexpectedErrors, client_ip
from offerseal.web.stats import Stats

HERE = Path(__file__).parent
MAX_UPLOAD = 5 * 1024 * 1024
SCREEN_LIMITS = {"cvs": screen.MAX_CVS, "mb": screen.MAX_CV_BYTES // (1024 * 1024), "ocr": screen.MAX_OCR_CVS}
READ_QUEUE_SECONDS = 25
MAX_TEXT = 100_000

MAX_JD = 20_000  # characters in a job description
# Keep uploads in memory: never spooled to a temporary file on disk.
MultiPartParser.spool_max_size = MAX_UPLOAD + 1024 * 1024
log = logging.getLogger("offerseal.web")

CHECK_TITLES = {
    "signature": "Signature on the letter",
    "claims_match": "Letter text matches what was signed",
    "official_channels": "Contacts the company lists",
    "fee_request": "Fees or deposits",
    "payment_details": "UPI IDs, bank accounts, payment links",
    "sensitive_request": "OTPs, PINs, passwords, ID copies",
    "free_mail_sender": "Free email senders",
    "pressure_language": "Pressure and secrecy",
    "chat_only_process": "No interview, chat-only hiring",
    "risky_links": "Shorteners, forms, app downloads",
    "brand_impersonation": "Well-known company names",
    "lookalike_domain": "Look-alike website names",
    "easy_money": "Easy money and paid tasks",
    "email_auth": "Email sender checks",
    "domain_age": "How old the website name is",
    "website": "The company's website",
    "company_ids": "CIN and GSTIN numbers",
    "government_claim": "Government or AICTE claims",
    "missing_identity": "Company name and address",
    "pdf_metadata": "How the PDF was made",
    "college_list": "Your college's recruiter list",
}


# Prefetch our own pages on hover (moderate) or press: plain GET pages only, never the API, files or downloads.
SPECULATION_RULES = json.dumps(
    {
        "prefetch": [
            {
                "where": {
                    "and": [
                        {"href_matches": "/*"},
                        {"not": {"href_matches": "/api/*"}},
                        {"not": {"href_matches": "/static/*"}},
                        {"not": {"href_matches": "/demo/qr.*"}},
                        {"not": {"href_matches": "/.well-known/*"}},
                        {"not": {"selector_matches": "[download], [data-no-prefetch]"}},
                    ]
                },
                "eagerness": "moderate",
            }
        ]
    }
)


class CheckIn(BaseModel):
    text: str = Field(default="", max_length=MAX_TEXT)
    company_domain: str | None = Field(default=None, max_length=253)
    code: str | None = Field(default=None, max_length=8192)
    contacts: list[Contact] = Field(default_factory=list, max_length=10)
    college_domain: str | None = Field(default=None, max_length=253)


class AtsIn(BaseModel):
    cv_text: str = Field(max_length=MAX_TEXT)
    job_description: str = Field(max_length=MAX_JD)
    region: Literal["auto", "india", "abroad"] = "auto"


class VerifyIn(BaseModel):
    code: str = Field(max_length=8192)
    letter_text: str = Field(default="", max_length=MAX_TEXT)


def _asset_version() -> str:
    """A fingerprint of the static files, so browsers fetch them again whenever they change."""
    digest = hashlib.sha256()
    for name in ("app.css", "app.js", "theme.js"):
        digest.update((HERE / "static" / name).read_bytes())
    return digest.hexdigest()[:10]


def _skip_summary(checks) -> str:
    """'8 checks didn't apply, 7 because no offer text was given'."""
    n = len(checks)
    head = f"{n} {'check' if n == 1 else 'checks'} didn't apply"
    reason, count = Counter((c.reason or "").rstrip(".") for c in checks).most_common(1)[0]
    if not reason:
        return head
    reason = reason[0].lower() + reason[1:]
    return f"{head}: {reason}" if count == n else f"{head}, {count} because {reason}"


def _nice_date(value: str | None) -> str | None:
    """2027-01-11 -> 11 January 2027; anything else unchanged."""
    try:
        d = date.fromisoformat(value or "")
    except ValueError:
        return value
    return f"{d.day} {d:%B %Y}"


def highlight(text: str, report: Report) -> list[tuple[str, str | None, str | None]] | None:
    """The text split into plain and marked parts (with the check that marked each), for every warning."""
    spans = sorted(
        (ev.start, ev.end, c.severity.value if c.severity else "caution", c.id)
        for c in report.checks
        if c.status == Status.WARNING and c.id != "signature"
        for ev in c.evidence
        if ev.start is not None and ev.end is not None and ev.end > ev.start
    )
    if not spans:
        return None
    parts: list[tuple[str, str | None, str | None]] = []
    pos = 0
    for start, end, severity, check_id in spans:
        start = max(start, pos)
        if end <= start:
            continue
        if start > pos:
            parts.append((text[pos:start], None, None))
        parts.append((text[start:end], severity, check_id))
        pos = end
    parts.append((text[pos:], None, None))
    return parts


def _demo_domain() -> str:
    for name in ("OFFERSEAL_PUBLIC_HOST", "RENDER_EXTERNAL_HOSTNAME"):
        domain = plain_domain(os.environ.get(name, ""))
        if domain:
            return domain
    return "demo.offerseal.test"


class Feedback(BaseModel):
    answer: Literal["yes", "no"]
    token: str = Field(default="", max_length=100)


class QrBatch(BaseModel):
    links: list[str] = Field(min_length=1, max_length=200)


def verify_link(link: str) -> bool:
    """An OfferSeal verify link (http or https, a code after /v#), short enough for a QR code."""
    scheme, _, rest = link.partition("://")
    return scheme in ("http", "https") and "/v#eyJ" in rest and len(link) <= 4400 and not any(c.isspace() for c in link)


def ascii_domain(value: str) -> str:
    """A website name in another script (bücher.de, 例え.jp) in the form DNS uses (xn--...); others unchanged."""
    try:
        return value.encode("idna").decode("ascii") if not value.isascii() else value
    except UnicodeError:
        return value


class QrRequest(BaseModel):
    link: str = Field(max_length=4400)


def letter_words(text: str, code: str) -> int:
    """Real words (four letters or more) in an upload besides its code and links. A screenshot of just the QR code
    has almost none: OCR reads the code's squares as short noise such as "Efe acm fi um et es"."""
    text = (text or "").replace(code, " ")
    words = (w.strip(".,;:!?()\"'") for w in text.split() if "://" not in w and "#" not in w)
    return len([w for w in words if len(w) >= 4 and w.isalpha()])


def create_app(files=None, demo: Demo | None = None, lookups: Lookups | None = None, colleges=None) -> FastAPI:
    """The web app. With no arguments it is the live service: real company-file fetches and online checks.
    Tests pass their own `files` (and `lookups` when they want the online checks, `colleges` for college lists)."""
    demo = demo or make_demo(_demo_domain(), os.environ.get("OFFERSEAL_DEMO_KEY"))
    stats = Stats(os.environ.get("OFFERSEAL_DATABASE_URL") or None)
    stats.start()
    if colleges is None:  # the demo college is always answered from memory
        local = {demo.domain: demo.college}
        colleges = placements.college_files(local=local) if files is None else StaticCompanyFiles(local)
    if files is None:
        files = OnlineCompanyFiles(local={demo.domain: demo.file})
        lookups = lookups or OnlineLookups(skip={demo.domain})
    limiter = RateLimiter(int(os.environ.get("OFFERSEAL_RATE_LIMIT", "30")), 60)
    trusted = int(os.environ.get("OFFERSEAL_TRUSTED_PROXIES", "0"))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await run_in_threadpool(stats.flush)  # a redeploy or restart keeps the last minute's counts

    app = FastAPI(
        title="OfferSeal", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    # A fixed secret keeps "Was this right?" links working after a restart or a free host's sleep; without one,
    # a random key works until the next restart.
    secret = os.environ.get("OFFERSEAL_SECRET", "").strip()
    feedback_key = hmac.new(secret.encode(), b"feedback", "sha256").digest() if secret else secrets.token_bytes(32)
    answered: OrderedDict[str, None] = OrderedDict()  # feedback tokens already used (nonces only, nothing else)

    def feedback_token() -> str:
        nonce = secrets.token_urlsafe(12)
        return nonce + "." + hmac.new(feedback_key, nonce.encode(), "sha256").hexdigest()[:32]

    big = screen.MAX_CVS * screen.MAX_CV_BYTES + 256 * 1024
    app.add_middleware(BodyLimit, limit=MAX_UPLOAD + 64 * 1024, paths={"/screen": big, "/api/v1/screen": big})
    # Only static files are compressed: pages can echo what a visitor sent, and compressing those invites BREACH.
    static = StaticCache(GZipMiddleware(StaticFiles(directory=HERE / "static"), minimum_size=1024))
    app.mount("/static", static, name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.filters["nice_date"] = _nice_date
    templates.env.filters["skip_summary"] = _skip_summary
    templates.env.globals.update(
        version=__version__,
        asset_v=_asset_version(),
        titles=CHECK_TITLES,
        demo_domain=demo.domain,
        samples=all_samples(),
    )

    def page(request: Request, name: str, status: int = 200, **ctx) -> HTMLResponse:
        if name == "report.html":
            ctx.setdefault("feedback_token", feedback_token())
        response = templates.TemplateResponse(request, name, ctx, status_code=status)
        # Browsers that support it fetch a page as soon as the pointer rests on its link, so clicks land fast.
        response.headers["speculation-rules"] = '"/speculation-rules.json"'
        return response

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        path = request.url.path
        # POSTs, and college pages, which may fetch a college's list from its website.
        if (request.method == "POST" and path != "/telegram") or path.startswith("/college/"):
            ip = client_ip(
                request.client.host if request.client else None, request.headers.getlist("x-forwarded-for"), trusted
            )
            if not limiter.allow(ip):
                wait = {"Retry-After": "60"}
                if request.url.path.startswith("/api/"):
                    return JSONResponse(
                        {"error": "Too many requests. Try again in a minute."}, status_code=429, headers=wait
                    )
                slow = page(
                    request,
                    "message.html",
                    429,
                    title="Slow down",
                    message="Too many checks from your connection. Try again in a minute.",
                )
                slow.headers.update(wait)
                return slow
        return await call_next(request)

    def on_error(scope, exc: Exception):
        """A bug's answer: a plain page, or JSON for the API. The log gets the error's type only, because an
        error's message or traceback could quote what a visitor sent."""
        request = Request(scope)
        path = request.url.path[:100]
        log.error("unexpected error %s on %s %s", type(exc).__name__, request.method, path)
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": "Something went wrong on our side. Try again."}, status_code=500)
        return page(
            request,
            "message.html",
            500,
            title="Something went wrong",
            message="Something went wrong on our side, and nothing you sent was kept. Try again in a minute.",
        )

    app.add_middleware(UnexpectedErrors, on_error=on_error)

    # Added last, so it is outermost: every response gets the headers, the rate limiter's 429 pages included.
    app.add_middleware(SecurityHeaders)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        """Where and what was wrong, never the submitted value: it may be someone's offer letter."""
        detail = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", "")} for e in exc.errors()][:10]
        return JSONResponse({"error": "The request is not valid.", "detail": detail}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api/"):
            detail = "Send a POST request with a JSON body." if exc.status_code == 405 else str(exc.detail)
            return JSONResponse({"error": detail}, status_code=exc.status_code)
        message = {
            404: "That page does not exist.",
            405: "That page can't be opened this way. Go back and use the form.",
        }.get(exc.status_code, "Something went wrong.")
        return page(request, "message.html", exc.status_code, title=str(exc.status_code), message=message)

    def show(request: Request, report: Report, mode: str) -> HTMLResponse:
        stats.record(report, mode)
        return page(request, "report.html", report=report, mode=mode)

    # ---- pages ----------------------------------------------------------------------------------

    # Reading images (OCR) takes memory: only a few uploads are read at once, so a burst can't exhaust a small server.
    reading = asyncio.Semaphore(int(os.environ.get("OFFERSEAL_READ_SLOTS", "2")))

    async def read_upload(file: UploadFile):
        """An upload's text and codes, read in a worker thread. Returns (extracted, problem)."""
        return await read_data(await file.read(MAX_UPLOAD + 1), file.filename or "")

    async def read_data(data: bytes, filename: str):
        if len(data) > MAX_UPLOAD:
            return None, ExtractError("The file is over 5 MB.")
        try:
            await asyncio.wait_for(reading.acquire(), timeout=READ_QUEUE_SECONDS)
        except TimeoutError:
            return None, ExtractError("OfferSeal is busy reading other files. Try again in a minute.")
        try:
            return await run_in_threadpool(extract, data, filename), None
        except ExtractError as exc:
            return None, exc
        finally:
            reading.release()
            del data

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
        report = await run_in_threadpool(engine.run, doc, files, None, lookups, colleges)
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

    # ---- screening CVs (for employers) -----------------------------------------------------------

    def screen_form(request: Request, status: int = 200, **ctx) -> HTMLResponse:
        ctx.setdefault("req", screen.Requirements())
        ctx.setdefault("blind", True)  # the default effect: the fairer first read unless the person turns it off
        ctx.setdefault("meaning_on", meaning.configured())
        return page(request, "screen.html", status, nav="screen", limits=SCREEN_LIMITS, **ctx)

    async def read_form(request: Request):
        """The form, with at most MAX_CVS files: more is refused before anything is read."""
        try:
            return await request.form(max_files=screen.MAX_CVS + 1, max_fields=30), None
        except (MultiPartException, StarletteHTTPException):  # Starlette turns its limit errors into a 400
            return None, f"Upload at most {screen.MAX_CVS} CVs at a time."

    async def jd_requirements(form) -> tuple[screen.Requirements | None, str, str | None]:
        """The requirements in a pasted or uploaded job description: (requirements, text, problem)."""
        text = str(form.get("jd") or "")[:MAX_TEXT]
        upload = form.get("jd_file")
        if form.get("sample"):
            text = screen.samples()["jd"]
        elif isinstance(upload, StarletteUpload) and upload.filename:
            out, problem = await read_upload(upload)
            if problem:
                return None, text, str(problem)
            text = out.text
        if not text.strip():
            return None, text, "Paste the job description, or upload it as a file."
        return screen.parse_jd(text), text, None

    @app.get("/screen", response_class=HTMLResponse)
    def screen_page(request: Request, step: str = ""):
        return screen_form(request, step="cvs" if step == "cvs" else "jd")

    @app.post("/screen", response_class=HTMLResponse)
    async def screen_post(request: Request):
        form, problem = await read_form(request)
        if problem:
            return screen_form(request, 400, step="cvs", error=problem)
        if form.get("step") == "jd":
            req, text, problem = await jd_requirements(form)
            if problem:
                return screen_form(request, 400, step="jd", error=problem, jd=text)
            note = (
                None
                if req.must or req.nice
                else ("No skills or degrees were recognised in that text. Type the requirements below, one per line.")
            )
            req.duties = ats.duties_of(text)[:10]
            return screen_form(request, step="cvs", req=req, note=note, sample=bool(form.get("sample")))
        req = screen.requirements_from(
            str(form.get("must") or "")[:5000], str(form.get("nice") or "")[:5000], str(form.get("min_cgpa") or "")
        )
        req.duties = screen.duties_from(str(form.get("duties") or "")[:5000])
        blind = bool(form.get("blind"))
        again = {"req": req, "blind": blind, "sample": bool(form.get("sample"))}
        if form.get("step") == "edit":
            return screen_form(request, step="cvs", **again)
        if not req.must and not req.nice:
            return screen_form(request, 400, step="cvs", error="Add at least one requirement to look for.", **again)
        if form.get("sample"):
            cvs = screen.sample_cvs()
        else:
            uploads = [f for f in form.getlist("cvs") if isinstance(f, StarletteUpload) and f.filename]
            if len(uploads) > screen.MAX_CVS:
                return screen_form(
                    request, 400, step="cvs", error=f"Upload at most {screen.MAX_CVS} CVs at a time.", **again
                )
            cvs = [(f.filename or "", await f.read(screen.MAX_CV_BYTES + 1)) for f in uploads]
            cvs = [(name, data) for name, data in cvs if data]
        if not cvs:
            return screen_form(request, 400, step="cvs", error="Choose the CVs to screen.", **again)
        try:
            await asyncio.wait_for(reading.acquire(), timeout=READ_QUEUE_SECONDS)
        except TimeoutError:
            return screen_form(
                request, 503, step="cvs", error="OfferSeal is busy reading other files. Try again in a minute.", **again
            )
        try:
            encode = await run_in_threadpool(meaning.encoder) if req.duties else None
            result = await run_in_threadpool(screen.screen, cvs, req, blind=blind, encode=encode)
        finally:
            reading.release()
        if not form.get("sample"):
            stats.add("screen.batches")
            stats.add("screen.cvs", min(len(cvs), screen.MAX_CVS))
        del cvs
        log.info("screen cvs=%d must=%d nice=%d", len(result.results), len(req.must), len(req.nice))
        return page(
            request,
            "screen_results.html",
            nav="screen",
            screening=result,
            csv=screen.csv_text(result),
            csv_rows=screen.csv_rows(result),
            **again,
        )

    @app.post("/api/v1/screen")
    async def api_screen(request: Request):
        """Multipart: `cvs` (files), and either `jd` (text) or `must`/`nice` (one per line), `min_cgpa`, `blind`."""
        form, problem = await read_form(request)
        if problem:
            return JSONResponse({"error": problem}, status_code=413)
        if form.get("must") or form.get("nice"):
            req = screen.requirements_from(
                str(form.get("must") or "")[:5000], str(form.get("nice") or "")[:5000], str(form.get("min_cgpa") or "")
            )
        else:
            req, jd_text, problem = await jd_requirements(form)
            if problem:
                return JSONResponse({"error": problem}, status_code=422)
            req.duties = ats.duties_of(jd_text)[:10]
            if form.get("min_cgpa"):
                req.min_cgpa = screen.requirements_from("", "", str(form.get("min_cgpa"))).min_cgpa
        uploads = [f for f in form.getlist("cvs") if isinstance(f, StarletteUpload) and f.filename]
        cvs = [(f.filename or "", await f.read(screen.MAX_CV_BYTES + 1)) for f in uploads]
        if not cvs:
            return JSONResponse({"error": "Send the CVs as files in the 'cvs' field."}, status_code=422)
        if not req.must and not req.nice:
            return JSONResponse({"error": "No requirements: send 'jd' or 'must'."}, status_code=422)
        try:
            await asyncio.wait_for(reading.acquire(), timeout=READ_QUEUE_SECONDS)
        except TimeoutError:
            return JSONResponse(
                {"error": "Busy. Try again in a minute."}, status_code=503, headers={"Retry-After": "60"}
            )
        try:
            if form.get("duties"):
                req.duties = screen.duties_from(str(form.get("duties"))[:5000])
            encode = await run_in_threadpool(meaning.encoder) if req.duties else None
            result = await run_in_threadpool(screen.screen, cvs, req, blind=bool(form.get("blind")), encode=encode)
        finally:
            reading.release()
        stats.add("screen.batches")
        stats.add("screen.cvs", min(len(cvs), screen.MAX_CVS))
        return JSONResponse(result.model_dump())

    COMPANY_FIELDS = (
        "name",
        "domain",
        "cin",
        "careers",
        "emails",
        "phones",
        "agencies",
        "portals",
        "withdrawn",
        "key",
        "kid",
        "holder",
        "roles",
        "may_offer",
        "may_interview",
        "may_certificate",
    )

    # ---- the ATS check: a student's CV against a job description -----------------------------------

    def ats_page(request: Request, status: int = 200, **ctx) -> HTMLResponse:
        return page(request, "ats.html", status, nav="ats", ai=rewrite.available(), **ctx)

    @app.get("/ats", response_class=HTMLResponse)
    def ats_form(request: Request):
        return ats_page(request)

    @app.post("/ats", response_class=HTMLResponse)
    async def ats_post(
        request: Request,
        cv: UploadFile | None = File(None),
        cv_text: str = Form(""),
        jd: str = Form(""),
        ai: str = Form(""),
        sample: str = Form(""),
        region: str = Form("auto"),
    ):
        """The CV is read in memory and dropped once the page is made; only a count is kept."""
        if sample:
            demo_cv = screen.samples()["cvs"][1]
            jd, cv_text, cv = screen.samples()["jd"], demo_cv["text"], None
        region = region if region in ("india", "abroad") else "auto"
        again = {"jd": jd[:MAX_JD], "cv_text": cv_text[:MAX_TEXT], "region": region}
        if len(jd) > MAX_JD or len(cv_text) > MAX_TEXT:
            return ats_page(request, 400, error="That is too long. Paste the job description and CV only.", **again)
        if not jd.strip():
            return ats_page(request, 400, error="Paste the job description you're applying for.", **again)
        data = await cv.read(screen.MAX_CV_BYTES + 1) if cv is not None and cv.filename else b""
        if not data and not cv_text.strip():
            return ats_page(request, 400, error="Upload your CV, or paste its text.", **again)
        text, images, ocr, kind, lay = cv_text, 0, False, None, None
        if data:
            try:
                await asyncio.wait_for(reading.acquire(), timeout=READ_QUEUE_SECONDS)
            except TimeoutError:
                return ats_page(request, 503, error="OfferSeal is busy reading other files. Try again in a minute.")
            try:
                text, images, ocr, kind, lay = await run_in_threadpool(ats.read_cv, data, cv.filename or "")
                again["cv_text"] = text[:MAX_TEXT]  # sent back in the form to edit and check again; never kept
            except ExtractError as exc:
                return ats_page(request, 400, error=str(exc), **again)
            finally:
                reading.release()
                del data
        encode = await run_in_threadpool(meaning.encoder)
        report = await run_in_threadpool(
            ats.scan, text, jd, images=images, ocr=ocr, encode=encode, region=region, file_kind=kind, file_layout=lay
        )
        if ai and rewrite.available():
            try:
                out = await run_in_threadpool(rewrite.rewrite, report.rewrite, report.facts)
            except rewrite.DailyLimit:
                report.notes.append(
                    "AI rewrites have reached today's free limit. The rewrites above come from OfferSeal itself; "
                    "try the AI again tomorrow."
                )
            except rewrite.RewriteError as exc:
                log.warning("ai rewrite failed: %s", type(exc).__name__ + " " + str(exc)[:40])
                report.notes.append("AI rewrites aren't available right now. Everything else on this page is complete.")
            else:
                ats.apply_ai(report, out.pairs, out.summary)
                if report.rewrite and not out.pairs and not out.summary:
                    report.notes.append("The AI's rewrites added things your lines didn't say, so none are shown.")
                if out.model:
                    stats.add("ats.ai")
        if not sample:
            stats.add("ats.scans")
        del text
        return ats_page(request, report=report, sample=bool(sample), **again)

    @app.post("/api/v1/ats")
    def api_ats(body: AtsIn):
        if not (body.cv_text.strip() and body.job_description.strip()):
            return JSONResponse({"error": "Send cv_text and job_description."}, status_code=422)
        report = ats.scan(body.cv_text, body.job_description, encode=meaning.encoder(), region=body.region)
        stats.add("ats.api")
        return report

    @app.post("/api/v1/ats/file")
    async def api_ats_file(cv: UploadFile = File(...), job_description: str = Form(...), region: str = Form("auto")):
        """The same check with the CV as a file (PDF, Word, text or an image), read in memory like the page's."""
        if not job_description.strip() or len(job_description) > MAX_JD:
            return JSONResponse({"error": f"Send job_description, up to {MAX_JD:,} characters."}, status_code=422)
        data = await cv.read(screen.MAX_CV_BYTES + 1)
        if not data:
            return JSONResponse({"error": "Send the CV as a file in the 'cv' field."}, status_code=422)
        try:
            await asyncio.wait_for(reading.acquire(), timeout=READ_QUEUE_SECONDS)
        except TimeoutError:
            return JSONResponse({"error": "Busy reading other files. Try again in a minute."}, status_code=503)
        try:
            text, images, ocr, kind, lay = await run_in_threadpool(ats.read_cv, data, cv.filename or "")
        except ExtractError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        finally:
            reading.release()
            del data
        encode = await run_in_threadpool(meaning.encoder)
        report = await run_in_threadpool(
            ats.scan,
            text,
            job_description,
            images=images,
            ocr=ocr,
            encode=encode,
            region=region if region in ("india", "abroad") else "auto",
            file_kind=kind,
            file_layout=lay,
        )
        stats.add("ats.api")
        return report

    @app.get("/companies", response_class=HTMLResponse)
    def companies(request: Request, key: str = "", kid: str = ""):
        """`key` and `kid` come from the sign page: the public key it just made, to put in hiring.json."""
        form = {"never_charges": "on", "key": key[:64], "kid": kid[:64]}
        form |= {"may_offer": "on", "may_interview": "on", "may_certificate": "on"}
        return page(request, "companies.html", nav="companies", demo_domain=demo.domain, form=form)

    @app.get("/sign", response_class=HTMLResponse)
    def sign_page(request: Request):
        return page(request, "sign.html", nav="companies")

    @app.post("/api/v1/qr")
    def api_qr(body: QrRequest):
        """A QR image for a verify link made by the sign page. The link holds only the public, signed code."""
        link = body.link.strip()
        if not verify_link(link):
            return JSONResponse({"error": "Send an OfferSeal verify link."}, status_code=422)
        stats.add("sealed.letters")
        return Response(qr.png(link, scale=6), media_type="image/png")  # POST answers are no-store already

    @app.post("/api/v1/qr/batch")
    def api_qr_batch(body: QrBatch, request: Request):
        """QR images for many letters sealed from a spreadsheet, in one request (one request per letter would run
        into the rate limit after 30). Every 20 links count as one more request, so 200 cost 10."""
        ip = client_ip(
            request.client.host if request.client else None, request.headers.getlist("x-forwarded-for"), trusted
        )
        if not all(limiter.allow(ip) for _ in range((len(body.links) - 1) // 20)):
            return JSONResponse(
                {"error": "Too many requests. Try again in a minute."}, status_code=429, headers={"Retry-After": "60"}
            )
        links = [link.strip() for link in body.links]
        if not all(verify_link(link) for link in links):
            return JSONResponse({"error": "Send OfferSeal verify links only."}, status_code=422)
        stats.add("sealed.letters", len(links))
        return {"images": [base64.b64encode(qr.png(link, scale=6)).decode("ascii") for link in links]}

    @app.post("/api/v1/stamp")
    async def api_stamp(file: UploadFile = File(...), link: str = Form(...)):
        """The letter PDF with its QR code drawn on, made in memory and sent straight back."""
        link = link.strip()
        if not verify_link(link):
            return JSONResponse({"error": "Seal the letter first, then choose its PDF."}, status_code=422)
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            return JSONResponse({"error": "The PDF must be 5 MB or smaller."}, status_code=413)
        if not data.startswith(b"%PDF"):
            return JSONResponse({"error": "Choose the letter as a PDF file."}, status_code=422)
        try:
            out = await run_in_threadpool(stamp_pdf, data, link)
        except StampError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        return Response(out, media_type="application/pdf", headers={"Content-Disposition": "attachment"})

    @app.post("/companies/check", response_class=HTMLResponse)
    async def hiring_check(request: Request, domain: str = Form("")):
        """Fetch a company's hiring.json (with the safe fetcher) and show what candidates' checks will see."""
        site = plain_domain(
            ascii_domain(domain.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0])
        )
        ctx = {"domain": domain[:253]}
        if not site:
            return page(
                request, "hiring_check.html", nav="companies", error="Enter a website, such as example.com.", **ctx
            )
        try:
            file = await run_in_threadpool(files.get, site)
        except CompanyFileError as exc:
            reason = (
                f"There is no hiring.json at https://{site}/.well-known/hiring.json yet."
                if exc.missing
                else f"The hiring.json at {site} couldn't be read: {exc.reason}"
            )
            return page(request, "hiring_check.html", nav="companies", error=reason, site=site, **ctx)
        return page(
            request,
            "hiring_check.html",
            nav="companies",
            site=site,
            file=file,
            keys=review.keys(file),
            advice=review.advice(file),
            **ctx,
        )

    @app.get("/companies/check", response_class=HTMLResponse)
    def hiring_check_form(request: Request):
        return page(request, "hiring_check.html", nav="companies", domain="")

    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    app.state.telegram_bot = telegram.Bot(tg_token) if tg_token and len(tg_secret) >= 16 else None
    chats = RateLimiter(10, 60)

    @app.post("/telegram")
    async def telegram_hook(request: Request):
        """Telegram's webhook. Unknown without the secret in Telegram's own header: never in the address, which
        proxies and access logs can record."""
        header = request.headers.get("x-telegram-bot-api-secret-token", "")
        bot = app.state.telegram_bot
        if not bot or not hmac.compare_digest(header.encode(), tg_secret.encode()):
            return Response(status_code=404)
        try:
            message = (await request.json()).get("message") or {}
        except (ValueError, AttributeError):
            return Response(status_code=200)
        chat = (message.get("chat") or {}).get("id") if isinstance(message, dict) else None
        if not isinstance(chat, int):
            return Response(status_code=200)  # not a message (an edit, a join...): nothing to answer
        msg_id = message.get("message_id") if isinstance(message.get("message_id"), int) else None

        def say(text: str) -> JSONResponse:
            return JSONResponse(telegram.answer(chat, text, msg_id))

        if not chats.allow(f"telegram:{chat}"):
            return say("That's a lot of messages at once. Try again in a minute.")
        text = str(message.get("text") or message.get("caption") or "")
        if text.strip().lower().split("@")[0] in ("/start", "/help"):
            return say(telegram.HELP)
        found = telegram.pick_file(message)
        if isinstance(found, str):
            return say(found)
        if found:
            try:
                data = await run_in_threadpool(bot.download, found[0])
            except FetchError:
                return say("I couldn't get that file from Telegram. Try sending it again, or paste the text.")
            extracted, problem = await read_data(data, found[1])
            del data
            if problem:
                return say(str(problem))
            doc = to_document(extracted)
        elif text.strip():
            if len(text) > MAX_TEXT:
                return say("That is too long. Send the offer itself.")
            doc = Document(text=text, source="telegram")
        else:
            return say(telegram.HELP)
        report = await run_in_threadpool(engine.run, doc, files, None, lookups)
        stats.record(report, "telegram")
        host = _demo_domain()
        site = f"https://{host}/" if host != "demo.offerseal.test" else None
        return say(telegram.reply_text(report, CHECK_TITLES, site))

    @app.post("/api/v1/feedback")
    def api_feedback(body: Feedback):
        """ "Was this result right?": a yes or a no, counted once per result. Nothing about the offer is kept."""
        nonce, _, mac = body.token.partition(".")
        good = hmac.new(feedback_key, nonce.encode(), "sha256").hexdigest()[:32]
        if not nonce or not hmac.compare_digest(mac.encode(), good.encode()) or nonce in answered:
            return {"ok": True}  # already counted, or not from a result page: thank them anyway, count nothing
        answered[nonce] = None
        while len(answered) > 100_000:
            answered.popitem(last=False)
        stats.add(f"feedback.{body.answer}")
        return {"ok": True}

    @app.get("/impact", response_class=HTMLResponse)
    def impact(request: Request):
        signs = sorted(stats.starting("signs.").items(), key=lambda kv: -kv[1])
        offers = sum(stats.get(f"checks.{way}") for way in ("check", "api", "telegram"))
        yes, no = stats.get("feedback.yes"), stats.get("feedback.no")
        numbers = {
            "offers": offers,
            "serious": stats.get("result.serious"),
            "verified": stats.get("checks.verify"),
            "recruiters": stats.get("checks.recruiter"),
            "shared": stats.get("checks.shared"),
            "college": sum(stats.get(f"college.{s}") for s in ("passed", "warning", "unverified")),
            "college_caught": stats.get("college.warning"),
            "sealed": stats.get("sealed.letters"),
            "cvs": stats.get("screen.cvs"),
            "batches": stats.get("screen.batches"),
            "right": round(100 * yes / (yes + no)) if yes + no else None,
            "answers": yes + no,
        }
        return page(
            request,
            "impact.html",
            nav="",
            numbers=numbers,
            signs=[(CHECK_TITLES.get(k, k), v) for k, v in signs],
            since=stats.since,
            saved=stats.saved,
        )

    @app.post("/companies", response_class=HTMLResponse)
    async def companies_post(request: Request):
        """Builds hiring.json from the form. Takes only the public key; a pasted private key is refused."""
        raw = await request.form()
        form = {k: str(raw.get(k) or "")[:5000] for k in COMPANY_FIELDS}
        form["never_charges"] = "on" if raw.get("never_charges") else ""
        try:
            data = builder.build(form)
        except builder.BuildError as exc:
            if str(exc) == builder.PRIVATE_KEY_ADVICE:
                form["key"] = ""  # never echo a private key back into the page
            return page(
                request, "companies.html", 400, nav="companies", demo_domain=demo.domain, form=form, error=str(exc)
            )
        text = builder.to_json(data)
        if raw.get("action") == "download":
            return Response(
                text,
                media_type="application/json",
                headers={"Content-Disposition": 'attachment; filename="hiring.json"'},
            )
        return page(
            request,
            "companies.html",
            nav="companies",
            demo_domain=demo.domain,
            form=form,
            built=text,
            publish_url=f"https://{builder.site(form['domain'])}/.well-known/hiring.json",
        )

    # ---- colleges: a placement cell's list of campus recruiters --------------------------------------

    COLLEGE_FIELDS = ("college", "website", "contact", "recruiters")

    def college_site(value: str) -> str:
        site = placements.domain_of(ascii_domain(value))
        if not site:
            raise StarletteHTTPException(404)
        return site

    async def college_list(request: Request, site: str):
        """The college's list, or a page saying why it couldn't be read."""
        try:
            return await run_in_threadpool(colleges.get, site), None
        except CompanyFileError as exc:
            where = placements.placements_url(site)
            problem = (
                f"There's no recruiter list at {where} yet."
                if exc.missing
                else f"The recruiter list at {where} couldn't be read: {exc.reason}."
            )
            return None, page(
                request,
                "message.html",
                404,
                title="No recruiter list found",
                message=problem + " If you run this college's placement cell, you can make one in a few minutes.",
                link="/college",
                link_text="Make a recruiter list",
            )

    def college_link(request: Request, site: str) -> str:
        return f"{request.base_url}college/{site}"

    @app.get("/college", response_class=HTMLResponse)
    def college_page(request: Request):
        return page(request, "college.html", nav="companies", form={})

    @app.post("/college", response_class=HTMLResponse)
    async def college_post(request: Request):
        """Builds placements.json from the form. Company names and domains only: no student data."""
        raw = await request.form()
        form = {k: str(raw.get(k) or "")[: 300_000 if k == "recruiters" else 500] for k in COLLEGE_FIELDS}
        try:
            data = placements.build(form)
        except placements.BuildError as exc:
            return page(request, "college.html", 400, nav="companies", form=form, error=str(exc))
        text = placements.to_json(data)
        if raw.get("action") == "download":
            return Response(
                text,
                media_type="application/json",
                headers={"Content-Disposition": 'attachment; filename="placements.json"'},
            )
        site = placements.domain_of(form["website"]) or ""
        return page(
            request,
            "college.html",
            nav="companies",
            form=form,
            built=text,
            count=len(data["recruiters"]),
            publish_url=placements.placements_url(site),
            student_link=college_link(request, site),
            site=site,
        )

    @app.get("/college/{domain}", response_class=HTMLResponse)
    async def college_home(request: Request, domain: str):
        """The link a placement cell shares: the offer check, compared with the college's recruiter list."""
        site = college_site(domain)
        plan, problem = await college_list(request, site)
        if plan is None:
            return problem
        return page(request, "home.html", nav="check", college=plan, college_site=site, college_value=site)

    @app.get("/college/{domain}/poster", response_class=HTMLResponse)
    async def college_poster(request: Request, domain: str):
        site = college_site(domain)
        plan, problem = await college_list(request, site)
        if plan is None:
            return problem
        return page(request, "poster.html", college=plan, college_site=site, link=college_link(request, site))

    @app.get("/college/{domain}/qr.svg")
    def college_qr(request: Request, domain: str):
        return Response(qr.svg(college_link(request, college_site(domain)), scale=8), media_type="image/svg+xml")

    @app.get("/.well-known/placements.json")
    def placements_json():
        return JSONResponse(demo.college.model_dump(exclude_none=True), headers={"access-control-allow-origin": "*"})

    @app.get("/examples", response_class=HTMLResponse)
    def examples(request: Request):
        return page(request, "examples.html", nav="check")

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        return page(request, "about.html", nav="about")

    @app.get("/learn", response_class=HTMLResponse)
    def learn(request: Request):
        return page(request, "learn.html", nav="learn")

    # ---- the demo issuer ------------------------------------------------------------------------

    @app.get("/.well-known/hiring.json")
    def hiring_json():
        return JSONResponse(
            demo.file.model_dump(by_alias=True, exclude_none=True), headers={"access-control-allow-origin": "*"}
        )

    def link_for(request: Request) -> str:
        return qr.verify_link(str(request.base_url), demo.code)

    @app.get("/demo", response_class=HTMLResponse)
    def demo_page(request: Request):
        return page(request, "demo.html", nav="demo", domain=demo.domain)

    @app.get("/demo/letter/{variant}", response_class=HTMLResponse)
    def demo_letter(request: Request, variant: str):
        if variant not in {"valid", "edited"}:
            raise StarletteHTTPException(404)
        return page(
            request,
            "letter.html",
            nav="demo",
            variant=variant,
            letter=demo.letter(variant == "edited"),
            domain=demo.domain,
            link=link_for(request),
        )

    @app.get("/demo/qr.{kind}")
    def demo_qr(request: Request, kind: str):
        if kind == "svg":
            return Response(qr.svg(link_for(request), scale=5), media_type="image/svg+xml")
        if kind == "png":
            return Response(qr.png(link_for(request), scale=8), media_type="image/png")
        raise StarletteHTTPException(404)

    # ---- API ------------------------------------------------------------------------------------

    @app.get("/health")
    def health():
        # Render sets RENDER_GIT_COMMIT; the deploy check waits for the new commit before testing the live site.
        return {"status": "ok", "version": __version__, "commit": os.environ.get("RENDER_GIT_COMMIT", "")[:12]}

    @app.post("/api/v1/check")
    def api_check(body: CheckIn) -> Report:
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

    @app.post("/api/v1/verify")
    def api_verify(body: VerifyIn) -> Report:
        if not body.code.strip():
            return JSONResponse(
                {"error": "Send the code: the whole verify link, or the part after #."}, status_code=422
            )
        report = engine.run(Document(text=body.letter_text, code=body.code, source="code"), files, lookups=lookups)
        stats.record(report, "api")
        return report

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return RedirectResponse("/static/favicon.svg", status_code=301)

    @app.get("/speculation-rules.json", include_in_schema=False)
    def speculation_rules():
        return Response(SPECULATION_RULES, media_type="application/speculationrules+json")

    @app.get("/robots.txt")
    def robots():
        return Response("User-agent: *\nAllow: /\n", media_type="text/plain")

    return app


app = create_app()
