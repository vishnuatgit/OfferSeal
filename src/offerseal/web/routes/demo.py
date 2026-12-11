"""The demo issuer: its hiring.json, letters and QR codes."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from offerseal.proof import qr


def register(app, s) -> None:
    demo, page = s.demo, s.page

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
