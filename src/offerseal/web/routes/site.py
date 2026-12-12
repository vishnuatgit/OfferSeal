"""Site pages and plumbing: feedback, /impact, examples, about, learn, health, favicon and robots."""

from __future__ import annotations

import hmac
import os

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from offerseal import __version__, opportunities
from offerseal.web.common import CHECK_TITLES, SPECULATION_RULES, Feedback


def register(app, s) -> None:
    stats, feedback_key, answered, page = s.stats, s.feedback_key, s.answered, s.page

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

    @app.get("/examples")
    def examples():
        """Each page now has its own example; old links to the gallery land on the home page."""
        return RedirectResponse("/", status_code=301)

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        return page(request, "about.html", nav="about")

    @app.get("/learn", response_class=HTMLResponse)
    def learn(request: Request):
        return page(request, "learn.html", nav="learn")

    @app.get("/internships", response_class=HTMLResponse)
    def internships(request: Request):
        grad = request.query_params.get("grad")
        return page(request, "internships.html", nav="internships", **opportunities.this_month(grad_year=grad))

    # ---- API ------------------------------------------------------------------------------------

    @app.get("/health")
    def health():
        # Render sets RENDER_GIT_COMMIT; the deploy check waits for the new commit before testing the live site.
        return {"status": "ok", "version": __version__, "commit": os.environ.get("RENDER_GIT_COMMIT", "")[:12]}

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return RedirectResponse("/static/favicon.svg", status_code=301)

    @app.get("/speculation-rules.json", include_in_schema=False)
    def speculation_rules():
        return Response(SPECULATION_RULES, media_type="application/speculationrules+json")

    @app.get("/robots.txt")
    def robots():
        return Response("User-agent: *\nAllow: /\n", media_type="text/plain")
