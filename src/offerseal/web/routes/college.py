"""Colleges: a placement cell's list of campus recruiters, its page and poster."""

from __future__ import annotations

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from offerseal.proof import college as placements
from offerseal.proof import qr
from offerseal.proof.company import CompanyFileError
from offerseal.web.common import ascii_domain


def register(app, s) -> None:
    demo, colleges, page = s.demo, s.colleges, s.page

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
