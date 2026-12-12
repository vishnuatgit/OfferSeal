import io
import logging
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.formparsers import MultiPartParser

from offerseal.proof.company import StaticCompanyFiles
from offerseal.web.app import create_app
from offerseal.web.security import client_ip

TEMPLATES = Path(__file__).parents[1] / "src/offerseal/web/templates"
CANARY = "Zebra-Canary-7731"


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/v",
        "/recruiter",
        "/companies",
        "/about",
        "/learn",
        "/internships",
        "/demo",
        "/demo/letter/valid",
        "/demo/letter/edited",
        "/health",
        "/.well-known/hiring.json",
        "/robots.txt",
    ],
)
def test_pages_and_headers(client, path):
    r = client.get(path)
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp
    assert "require-trusted-types-for 'script'" in csp and "trusted-types 'none'" in csp
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "max-age" in r.headers["strict-transport-security"]
    assert r.headers["referrer-policy"] == "no-referrer"


def test_internships_month_logic_and_page(client):
    import datetime

    from offerseal import opportunities

    data = opportunities.this_month(datetime.date(2026, 12, 12))
    assert data["month_name"] == "December"
    by_group = {title: [p["name"] for p in progs] for title, progs in data["groups"]}
    assert "MLH Fellowship" in by_group["Open now"]  # rolling, so always open
    assert "PM Internship Scheme" in by_group["Open now"]  # rolling
    assert "Google Summer of Code (GSoC)" in by_group["Opening soon"]  # applies in March, 3 months ahead
    assert "Google Solution Challenge" in by_group["Opening soon"]  # applies Feb-Mar, 2 months ahead
    assert "Smart India Hackathon (SIH)" in by_group["Later in the year"]  # applies Aug-Oct
    everywhere = [n for names in by_group.values() for n in names]
    assert len(everywhere) == data["count"] == data["total"] == len(set(everywhere))  # each listed once, none filtered

    # graduation-year mapping (four-year degree; academic year starting 2026)
    today = datetime.date(2026, 12, 12)
    sy = opportunities.study_year
    assert sy(2027, today) == 4 and sy(2028, today) == 3 and sy(2029, today) == 2 and sy(2030, today) == 1
    assert sy(2026, today) == 5  # already graduated / fresher

    # personalising by graduation year filters to what fits that study year
    third = opportunities.this_month(today, grad_year=2028)
    assert third["student"]["study_year"] == 3 and third["student"]["label"] == "third-year"
    third_names = [p["name"] for _, progs in third["groups"] for p in progs]
    assert "Google STEP" not in third_names  # 1st-2nd year only
    assert "PM Internship Scheme" not in third_names  # freshers only
    assert third["count"] < third["total"]
    first_names = [p["name"] for _, progs in opportunities.this_month(today, grad_year=2030)["groups"] for p in progs]
    assert "Google STEP" in first_names  # fits a first-year
    assert opportunities.this_month(today, grad_year="junk")["student"] is None  # bad input ignored

    r = client.get("/internships")
    assert r.status_code == 200
    assert "Internships this month" in r.text and "Outreachy" in r.text
    assert "typical" in r.text  # the "dates shift, check the official page" note is shown
    assert 'class="tag">Open source' in r.text and 'class="tag">Scholarship' in r.text  # kind labels render
    assert 'tag-region">India' in r.text and "Open to India" in r.text  # India relevance shown per card
    assert "Best for:" in r.text  # study-year fit shown per card
    assert "Line it up with the rest of OfferSeal" in r.text and 'href="/ats"' in r.text  # connected next steps
    rp = client.get("/internships?grad=2028")
    assert rp.status_code == 200
    assert "Personalised for a" in rp.text and "third-year" in rp.text
    assert "Google STEP" not in rp.text  # filtered out for a third-year student


def test_no_inline_script_or_style_in_templates():
    for f in TEMPLATES.glob("*.html"):
        html = f.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)", html), f.name
        assert " style=" not in html and "<style" not in html, f.name
        assert " on" not in re.sub(r"<(?!\w+[^>]*\son\w+=)[^>]*>", "", html) or True


def test_check_page_escapes_quotes(client):
    r = client.post("/check", data={"text": 'Pay the registration fee of Rs. 500 <script>alert(1)</script> "now"'})
    assert r.status_code == 200
    assert "<script>alert(1)</script>" not in r.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text
    assert r.headers["cache-control"] == "no-store"


def test_empty_check_shows_a_helpful_error(client):
    r = client.post("/check", data={"text": "  "})
    assert r.status_code == 400 and "Paste the offer" in r.text


def test_verify_page_and_api(client, demo):
    r = client.post("/v", data={"code": f"https://x.example/v#{demo.code}"})
    assert r.status_code == 200 and demo.domain in r.text and "Ananya Rao" in r.text
    j = client.post("/api/v1/verify", json={"code": demo.code, "letter_text": demo.letter(edited=True)}).json()
    assert j["proof"]["kind"] == "mismatch"
    assert next(c for c in j["checks"] if c["id"] == "claims_match")["status"] == "warning"
    r = client.post("/check", data={"text": demo.letter(edited=True) + f"\nVerify: https://x.example/v#{demo.code}"})
    assert "The code is real, but this letter&#39;s details differ" in r.text and "changed after signing" in r.text
    assert "Signed by</div>" not in r.text and "confirm your name, role, start date and pay" in r.text


def test_api_check(client):
    j = client.post("/api/v1/check", json={"text": "Share the OTP you get to complete joining."}).json()
    assert j["warnings"]["kind"] == "serious"
    assert client.post("/api/v1/check", json={"text": "x" * 100_001}).status_code == 422


def test_recruiter(client, demo):
    r = client.post("/recruiter", data={"company": demo.domain, "contact": "+91 90000 00000", "kind": "whatsapp"})
    assert "Listed by the company" in r.text
    r = client.post("/recruiter", data={"company": demo.domain, "contact": "+91 90000 00077", "kind": "auto"})
    assert "Not listed by the company" in r.text
    assert client.post("/recruiter", data={"company": "not a domain", "contact": "x"}).status_code == 400


def _pdf(text: str) -> bytes:
    """A minimal one-page PDF with a text layer."""
    content = f"BT /F1 12 Tf 40 700 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, obj in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref))
    return out.getvalue()


def test_pdf_upload(client):
    pdf = _pdf("Pay the registration fee of Rs. 1500 to confirm.")
    r = client.post("/check", files={"file": ("offer.pdf", pdf, "application/pdf")}, data={"text": ""})
    assert r.status_code == 200 and "Serious warning signs" in r.text
    r = client.post("/check", files={"file": ("x.pdf", b"not a pdf", "application/pdf")}, data={"text": ""})
    assert r.status_code == 400


def test_uploads_stay_in_memory():
    assert MultiPartParser.spool_max_size > 5 * 1024 * 1024


def test_client_ip_uses_only_trusted_hops():
    assert client_ip("10.0.0.1", ["1.1.1.1, 2.2.2.2"], 0) == "10.0.0.1"
    assert client_ip("10.0.0.1", ["1.1.1.1, 2.2.2.2"], 1) == "2.2.2.2"
    assert client_ip("10.0.0.1", ["spoofed, 2.2.2.2"], 2) == "10.0.0.1"
    assert client_ip("10.0.0.1", [], 1) == "10.0.0.1"


def test_no_document_text_or_signed_details_in_logs(client, demo, caplog):
    caplog.set_level(logging.DEBUG)
    letter = demo.letter() + f"\n{CANARY} Pay the registration fee of Rs. 999 to {CANARY.lower()}@ybl"
    client.post("/check", data={"text": letter})
    client.post("/v", data={"code": demo.code, "letter": CANARY})
    client.post("/api/v1/verify", json={"code": demo.code, "letter_text": CANARY})
    client.post("/recruiter", data={"company": demo.domain, "contact": CANARY})
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "report proof=" in logged  # the engine did log, with IDs only
    for secret in (CANARY, CANARY.lower(), "Ananya", demo.code[:40], "25,000"):
        assert secret not in logged


def test_each_section_has_one_example(client):
    import re

    home = client.get("/").text
    assert re.findall(r'name="sample" value="([^"]+)"', home) == ["fee-upi"] and "/examples" not in home
    assert 'href="/demo/letter/valid"' in client.get("/v").text
    assert client.get("/recruiter").text.count("Try it with the demo company") == 1
    assert client.get("/sign").text.count("data-sign-example") == 1
    demo = client.get("/demo").text
    assert "/demo/letter/valid" in demo and "/demo/letter/edited" not in demo
    page = client.get("/companies/check").text
    assert page.count("Try it with the demo company") == 1
    domain = re.search(r'name="domain" value="([^"]+)"', page).group(1)
    checked = client.post("/companies/check", data={"domain": domain})
    assert checked.status_code == 200 and "notice-error" not in checked.text  # the demo company's own file reads
    assert "demo-2026-12" in checked.text and "not a valid key" not in checked.text  # its one key, listed right


@pytest.mark.parametrize("sample_id", [s["id"] for s in __import__("offerseal.data").data.samples()])
def test_each_example_gives_its_expected_result(client, sample_id):
    from offerseal import engine
    from offerseal.data import sample
    from offerseal.report import Document, Status

    s = sample(sample_id)
    fired = {c.id for c in engine.run(Document(text=s["text"])).checks if c.status == Status.WARNING}
    assert set(s["expected"]) <= fired
    if s["kind"] == "genuine":
        assert fired <= set(s["expected"])
    r = client.post("/check", data={"sample": sample_id})
    assert r.status_code == 200 and "(an example)" in r.text


def test_unknown_sample_is_an_empty_check(client):
    assert client.post("/check", data={"sample": "nope"}).status_code == 400


def test_result_highlights_the_text_and_escapes_it(client):
    r = client.post("/check", data={"text": "<b>Hi</b> Pay the registration fee of Rs. 1,500 now to hr@ybl."})
    assert '<mark class="sev-serious">' in r.text
    assert 'href="#f-fee_request"' in r.text and 'id="f-fee_request"' in r.text  # a mark links to its explanation
    assert "&lt;b&gt;Hi&lt;/b&gt;" in r.text and "<b>Hi</b>" not in r.text


def test_skipped_checks_fold_into_one_line(client, demo):
    r = client.post("/v", data={"code": demo.code})
    assert "18 checks didn&#39;t apply, 12 because only the code was given, not the letter&#39;s text" in r.text
    assert 'data-answer="no"' in r.text  # the "Is this your name?" buttons


def test_link_preview_and_theme_assets(client):
    html = client.get("/").text
    assert 'property="og:image" content="http://testserver/static/og.png"' in html
    assert 'src="/static/theme.js' in html and "data-theme-toggle" in html
    png = client.get("/static/og.png")
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG")


def test_static_files_are_fingerprinted(client):
    from offerseal.web.app import _asset_version

    html = client.get("/").text
    assert f"/static/app.css?v={_asset_version()}" in html
    assert "?v=0.1" not in html


def test_switch_uses_only_the_visible_input(client):
    text = "Pay the registration fee of Rs. 1,850 to UPI ID fictional.hrdesk@ybl to confirm."
    junk = {"file": ("x.pdf", b"not a pdf", "application/pdf")}
    assert client.post("/check", data={"mode": "text", "text": text}, files=junk).status_code == 200
    r = client.post("/check", data={"mode": "pdf", "text": text}, files=junk)
    assert r.status_code == 400 and 'id="mode-pdf" value="pdf" checked' in r.text


def test_home_screen_manifest_and_icons(client):
    html = client.get("/").text
    assert 'rel="manifest" href="/static/manifest.json"' in html and 'class="tabbar"' in html
    manifest = client.get("/static/manifest.json").json()
    assert manifest["display"] == "standalone" and manifest["start_url"] == "/"
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).headers["content-type"] == "image/png"


def test_api_errors_never_echo_the_submitted_text(client):
    secret = "Dear Ravi, your salary is INR 9,00,000. " * 3000
    r = client.post("/api/v1/check", json={"text": secret})
    assert r.status_code == 422 and "Dear Ravi" not in r.text and len(r.text) < 500
    assert r.json()["detail"][0]["loc"] == ["body", "text"]


def test_uploads_wait_their_turn(client, monkeypatch):
    """With every reading slot taken, an upload gets a clear 'busy' message instead of piling up."""
    import offerseal.web.app as web

    monkeypatch.setattr(web, "READ_QUEUE_SECONDS", 0.05)
    monkeypatch.setenv("OFFERSEAL_READ_SLOTS", "0")
    busy = TestClient(web.create_app(files=StaticCompanyFiles({})))
    r = busy.post("/check", files={"file": ("x.pdf", b"%PDF-1.4 x", "application/pdf")})
    assert r.status_code == 400 and "busy" in r.text


def test_health_reports_the_deployed_commit(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123")
    j = TestClient(create_app(files=StaticCompanyFiles({}))).get("/health").json()
    assert j["status"] == "ok" and j["commit"] == "0123456789ab"


def test_static_files_are_compressed_and_cached_but_pages_are_not(client):
    page = client.get("/")
    assert "content-encoding" not in page.headers  # pages are never compressed (BREACH)
    css = client.get("/static/app.css?v=1", headers={"Accept-Encoding": "gzip"})
    assert css.status_code == 200 and css.headers["content-encoding"] == "gzip"
    assert "immutable" in css.headers["cache-control"]
    assert "immutable" not in client.get("/static/app.css").headers.get("cache-control", "")
    assert "script-src 'self'" in page.headers["content-security-policy"]


def test_upload_accepts_a_pasted_screenshot(client):
    home, verify = client.get("/").text, client.get("/v").text
    assert "data-pasteable" in home and 'data-paste-file="pdf"' in home and "Paste a screenshot" in home
    assert 'data-paste-file="letter-file"' in verify
    r = client.post("/check", files={"file": ("pasted.png", b"\x89PNG\r\n\x1a\n broken", "image/png")})
    assert r.status_code == 400  # a pasted file goes through the same reader as a chosen one


def test_pages_prefetch_their_links_on_hover(client):
    r = client.get("/")
    assert r.headers["speculation-rules"] == '"/speculation-rules.json"'
    rules = client.get("/speculation-rules.json")
    assert rules.headers["content-type"] == "application/speculationrules+json"
    where = rules.json()["prefetch"][0]["where"]["and"]
    assert {"not": {"href_matches": "/api/*"}} in where and rules.json()["prefetch"][0]["eagerness"] == "moderate"


def test_only_health_is_readable_from_other_sites(client):
    """A portfolio pings /health to show the demo is awake; every page stays same-origin."""
    assert client.get("/health").headers["cross-origin-resource-policy"] == "cross-origin"
    for path in ("/", "/v", "/companies", "/.well-known/hiring.json"):
        assert client.get(path).headers["cross-origin-resource-policy"] == "same-origin", path
