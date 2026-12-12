"""Pages for companies: the hiring.json form and check, /sign, and the QR and stamp API."""

from __future__ import annotations

import base64

from fastapi import File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, Response

from offerseal.proof import builder, qr, review
from offerseal.proof.company import CompanyFileError
from offerseal.proof.domains import plain_domain
from offerseal.proof.stamp import StampError
from offerseal.proof.stamp import stamp as stamp_pdf
from offerseal.web.common import COMPANY_FIELDS, MAX_UPLOAD, QrBatch, QrRequest, ascii_domain, verify_link
from offerseal.web.security import client_ip


def register(app, s) -> None:
    demo, files, stats, limiter, trusted, page = s.demo, s.files, s.stats, s.limiter, s.trusted, s.page
    in_read_slot = s.in_read_slot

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
    async def api_qr_batch(body: QrBatch, request: Request):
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

        def render(ls: list[str]) -> list[str]:
            return [base64.b64encode(qr.png(link, scale=6)).decode("ascii") for link in ls]

        try:
            return {"images": await in_read_slot(render, links)}
        except TimeoutError:
            return JSONResponse({"error": "OfferSeal is busy. Try again in a minute."}, status_code=503)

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
            out = await in_read_slot(stamp_pdf, data, link)
        except TimeoutError:
            return JSONResponse({"error": "OfferSeal is busy. Try again in a minute."}, status_code=503)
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
                request,
                "hiring_check.html",
                demo_domain=demo.domain,
                nav="companies",
                error="Enter a website, such as example.com.",
                **ctx,
            )
        try:
            file = await run_in_threadpool(files.get, site)
        except CompanyFileError as exc:
            reason = (
                f"There is no hiring.json at https://{site}/.well-known/hiring.json yet."
                if exc.missing
                else f"The hiring.json at {site} couldn't be read: {exc.reason}"
            )
            return page(
                request, "hiring_check.html", demo_domain=demo.domain, nav="companies", error=reason, site=site, **ctx
            )
        return page(
            request,
            "hiring_check.html",
            demo_domain=demo.domain,
            nav="companies",
            site=site,
            file=file,
            key_rows=review.keys(file),  # not `keys`: that name clashes inside the template
            advice=review.advice(file),
            **ctx,
        )

    @app.get("/companies/check", response_class=HTMLResponse)
    def hiring_check_form(request: Request):
        return page(request, "hiring_check.html", demo_domain=demo.domain, nav="companies", domain="")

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
