"""The CV tools: the screener for people hiring (/screen) and the CV check for students (/ats), with their API."""

from __future__ import annotations

import asyncio
from typing import Any, Literal, cast

from fastapi import File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.datastructures import UploadFile as StarletteUpload
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException

from offerseal import ats, meaning, rewrite, screen
from offerseal.extract import ExtractError
from offerseal.web.common import MAX_JD, MAX_TEXT, READ_QUEUE_SECONDS, SCREEN_LIMITS, AtsIn, log

Region = Literal["auto", "india", "abroad"]


def register(app, s) -> None:
    # ---- screening CVs (for employers) -----------------------------------------------------------
    stats, page, reading, read_upload = s.stats, s.page, s.reading, s.read_upload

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
            if problem or req is None:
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
        again: dict[str, Any] = {"req": req, "blind": blind, "sample": bool(form.get("sample"))}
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
            found, jd_text, problem = await jd_requirements(form)
            if problem or found is None:
                return JSONResponse({"error": problem}, status_code=422)
            req = found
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
        again: dict[str, Any] = {"jd": jd[:MAX_JD], "cv_text": cv_text[:MAX_TEXT], "region": region}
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
                text, images, ocr, kind, lay = await run_in_threadpool(ats.read_cv, data, (cv and cv.filename) or "")
                again["cv_text"] = text[:MAX_TEXT]  # sent back in the form to edit and check again; never kept
            except ExtractError as exc:
                return ats_page(request, 400, error=str(exc), **again)
            finally:
                reading.release()
                del data
        encode = await run_in_threadpool(meaning.encoder)
        report = await run_in_threadpool(
            ats.scan,
            text,
            jd,
            images=images,
            ocr=ocr,
            encode=encode,
            region=cast(Region, region),
            file_kind=kind,
            file_layout=lay,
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
            region=cast(Region, region if region in ("india", "abroad") else "auto"),
            file_kind=kind,
            file_layout=lay,
        )
        stats.add("ats.api")
        return report
