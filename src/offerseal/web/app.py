"""The web app: pages, the JSON API and the demo issuer. Nothing a user sends is stored or logged."""

from __future__ import annotations

import asyncio
import hmac
import os
import secrets
from collections import OrderedDict
from contextlib import asynccontextmanager
from types import SimpleNamespace

from fastapi import FastAPI, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from offerseal import __version__, screen
from offerseal.data import samples as all_samples
from offerseal.extract import ExtractError, extract
from offerseal.lookups import Lookups, OnlineLookups
from offerseal.proof import college as placements
from offerseal.proof.builder import badge_html
from offerseal.proof.company import OnlineCompanyFiles, StaticCompanyFiles
from offerseal.report import Report
from offerseal.web.common import (  # noqa: F401 - imported from here by tests
    CHECK_TITLES,
    HERE,
    MAX_UPLOAD,
    READ_QUEUE_SECONDS,
    _asset_version,
    _demo_domain,
    _nice_date,
    _skip_summary,
    ascii_domain,
    letter_words,
    log,
)
from offerseal.web.demo import Demo, make_demo
from offerseal.web.routes import college, companies, cv, offers, site, telegram_bot
from offerseal.web.routes import demo as demo_routes
from offerseal.web.security import BodyLimit, RateLimiter, SecurityHeaders, StaticCache, UnexpectedErrors, client_ip
from offerseal.web.stats import Stats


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
    templates.env.globals["badge_html"] = badge_html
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
        # %r on the path: it is percent-decoded, so a raw newline in it could otherwise forge a second log line.
        log.error("unexpected error %s on %s %r", type(exc).__name__, request.method, path)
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

    async def in_read_slot(fn, *args):
        """Run heavy CPU work in a worker thread, but only OFFERSEAL_READ_SLOTS at once, so a burst of
        expensive requests (stamping a PDF, re-stamping a sealed one, rendering many QR codes) can't
        exhaust a small server. Raises TimeoutError if the queue waits too long; callers turn that into
        a friendly 'busy' reply, the same as reading an upload does."""
        await asyncio.wait_for(reading.acquire(), timeout=READ_QUEUE_SECONDS)
        try:
            return await run_in_threadpool(fn, *args)
        finally:
            reading.release()

    # The routes, one module per area. They share what is made above (the demo company, the page helper,
    # the stats, the upload reader...), passed by name.
    shared = SimpleNamespace(**{k: v for k, v in locals().items() if not k.startswith("_")})
    for area in (offers, cv, companies, telegram_bot, site, college, demo_routes):
        area.register(app, shared)

    return app


app = create_app()
