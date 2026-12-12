"""Fixes from the backend audit of 11 Dec 2026 (docs/backend-audit-2026-12-11.md, kept local)."""

import base64
import json
from pathlib import Path

import pytest

from offerseal import engine, extract, lookups
from offerseal.proof import stamp
from offerseal.proof.company import StaticCompanyFiles, parse_file
from offerseal.report import Status

SEALED = Path(__file__).parent.parent / "eval" / "proof" / "sealed-letter"


# ---- CR-6: a letter sealed today keeps verifying after library updates ------------------------------------------


def test_the_saved_sealed_letter_still_verifies():
    """If this fails after updating pypdf or segno, letters companies have already sealed would stop verifying.
    Fix the stamping code so it gives the same bytes again; never re-make the saved file (eval/make_sealed.py)."""
    data = (SEALED / "letter.pdf").read_bytes()
    meta = json.loads((SEALED / "meta.json").read_text(encoding="utf-8"))
    company = parse_file((SEALED / meta["company_file"]).read_bytes())
    doc = extract.to_document(extract.extract(data, "letter.pdf"))
    report = engine.run(doc, StaticCompanyFiles({"example.com": company}))
    checks = {c.id: c.status for c in report.checks}
    assert checks["signature"] == Status.PASSED
    assert checks["claims_match"] == Status.PASSED
    assert checks["sealed_file"] == Status.PASSED, "a sealed letter no longer verifies byte for byte"


def test_the_saved_sealed_letter_is_byte_exact():
    """Git must not change its line endings (.gitattributes marks PDFs binary)."""
    data = (SEALED / "letter.pdf").read_bytes()
    assert b"\r\n" not in data[:600]  # the hand-built original uses LF only
    link = extract.extract(data, "letter.pdf").links[0]
    body = link.split("#", 1)[1].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert stamp.sealed(data, link, claims["pdf_sha256"], claims["pdf_bytes"])
    # A spent time budget makes the re-stamp loop give up rather than tie up a worker on a huge file.
    with pytest.raises(stamp.SealTimeout):
        stamp.sealed(data, link, claims["pdf_sha256"], claims["pdf_bytes"], budget=-1)


# ---- PRV-1: the About page names every outside service ----------------------------------------------------------


def test_the_about_page_names_every_outside_service(client):
    page = client.get("/about").text
    services = {
        lookups.DUCKDUCKGO: "DuckDuckGo",
        lookups.WIKIDATA: "Wikidata",
        lookups.BOOTSTRAP: "RDAP",  # the registry lookup for domain age
        "https://{domain}/careers": "careers page",
        "https://api.groq.com": "Groq",
        "https://api.telegram.org": "Telegram",
    }
    for url, name in services.items():
        assert name in page, f"{url} is contacted but the About page doesn't name {name}"
    assert "each chat's number in memory" in page


def test_every_outside_address_in_lookups_is_listed_above():
    """A new lookup service must be added to the About page and to the test above."""
    import re

    source = Path(lookups.__file__).read_text(encoding="utf-8")
    hosts = set(re.findall(r'"https://([a-z0-9.-]+)/', source))
    assert hosts == {"data.iana.org", "www.wikidata.org", "api.duckduckgo.com"}, hosts


# ---- BE-1: "Was this right?" survives a restart when a secret is set ---------------------------------------------


def test_feedback_tokens_survive_a_restart_with_a_secret(demo, monkeypatch):
    import re

    from fastapi.testclient import TestClient

    from offerseal.proof.company import StaticCompanyFiles as Files
    from offerseal.web.app import create_app

    monkeypatch.setenv("OFFERSEAL_RATE_LIMIT", "1000")
    monkeypatch.setenv("OFFERSEAL_SECRET", "test-secret-not-real")

    def app():
        return TestClient(create_app(files=Files({demo.domain: demo.file}), demo=demo))

    page = app().post("/check", data={"text": "Pay Rs 999 registration fee to confirm your seat.", "mode": "text"}).text
    token = re.search(r'data-feedback="([^"]+)"', page).group(1)
    restarted = app()  # a new process: before the fix, its random key refused every earlier token
    from offerseal.web import stats as stats_module

    counted = []
    monkeypatch.setattr(stats_module.Stats, "add", lambda self, name, n=1: counted.append(name))
    assert restarted.post("/api/v1/feedback", json={"token": token, "answer": "yes"}).json() == {"ok": True}
    assert counted == ["feedback.yes"]


# ---- AI-3, AI-4: the AI cap counts answers only; a model that's down falls through to the next ------------------


def test_a_failed_ai_call_is_not_counted_and_the_next_model_answers(monkeypatch):
    from offerseal import rewrite
    from tests.test_ats import FACTS, answer

    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    monkeypatch.setenv(rewrite.MODEL_ENV, "model-a,model-b")
    monkeypatch.setenv(rewrite.DAILY_ENV, "1")
    monkeypatch.setattr(rewrite, "_used", 0)
    monkeypatch.setattr(rewrite, "_day", "")
    monkeypatch.setattr(rewrite, "_resting", {})
    tried = []

    def first_down(body, key, timeout):
        tried.append(body["model"])
        if body["model"] == "model-a":
            raise rewrite.RewriteError("HTTP 503")
        return answer([{"id": 0, "text": "Made a website for the library"}])

    out = rewrite.rewrite(["Responsible for making a website for the library"], FACTS, post=first_down)
    assert tried == ["model-a", "model-b"] and out.model == "model-b"
    assert rewrite._used == 1  # one answer, one count

    def all_down(body, key, timeout):
        raise rewrite.RewriteError("TimeoutError")

    monkeypatch.setattr(rewrite, "_used", 0)
    with pytest.raises(rewrite.RewriteError, match="TimeoutError"):
        rewrite.rewrite(["Responsible for making a website for the library"], FACTS, post=all_down)
    assert rewrite._used == 0  # nothing answered, nothing counted


# ---- SEC-1: an unexpected error is a plain page, and the log has its type only ----------------------------------


def test_an_unexpected_error_is_a_plain_page_and_logs_no_details(client, caplog):
    app = client.app

    @app.get("/boom-test")
    def boom():
        raise ValueError("Dear Ananya Rao, pay Rs 999")  # a message that quotes what a visitor sent

    @app.post("/api/boom-test")
    def api_boom():
        raise ValueError("Dear Ananya Rao, pay Rs 999")

    with caplog.at_level("ERROR"):
        page = client.get("/boom-test")
        api = client.post("/api/boom-test")
    assert page.status_code == 500 and "Something went wrong" in page.text and "<footer" in page.text
    assert page.headers.get("content-security-policy")  # still gets the security headers
    assert api.status_code == 500 and api.json() == {"error": "Something went wrong on our side. Try again."}
    assert "ValueError" in caplog.text and "Ananya" not in caplog.text and "999" not in caplog.text


# ---- SEC-2: a batch of QR codes costs one request per 20 links ---------------------------------------------------


def test_a_big_qr_batch_counts_against_the_rate_limit(demo, monkeypatch):
    from fastapi.testclient import TestClient

    from offerseal.proof.company import StaticCompanyFiles as Files
    from offerseal.web.app import create_app

    monkeypatch.setenv("OFFERSEAL_RATE_LIMIT", "12")
    client = TestClient(create_app(files=Files({demo.domain: demo.file}), demo=demo))
    links = ["https://offerseal.example/v#eyJhbGciOiJFZERTQSJ9.e30.c2ln"] * 200
    assert client.post("/api/v1/qr/batch", json={"links": links}).status_code == 200  # 1 + 9 of 12
    second = client.post("/api/v1/qr/batch", json={"links": links})
    assert second.status_code == 429 and second.headers["retry-after"] == "60"


# ---- the redesign: two menus, a visible company field, a privacy note, and how much was checked --------------------


def test_students_and_companies_each_get_their_own_menu(client):
    import re

    def menu(path):
        page = client.get(path).text
        nav = page.split('<nav class="nav"', 1)[1].split("</nav>", 1)[0]
        return re.findall(r'href="([^"]+)"', nav), page

    students, home = menu("/")
    assert students == ["/", "/v", "/recruiter", "/ats"]
    assert 'class="nav-switch" href="/companies">For companies' in home
    for path in ("/companies", "/companies/check", "/sign", "/screen"):
        links, page = menu(path)
        assert links == ["/companies", "/companies/check", "/sign", "/screen"], path
        assert 'class="nav-switch" href="/">For students' in page
        assert page.count('aria-current="page"') == 2, path  # the header and the phone tab bar


def test_the_offer_form_shows_the_company_field_and_the_privacy_note(client):
    page = client.get("/").text
    form = page.split('class="card card-lg vt-offer hero-form"', 1)[1].split("</form>", 1)[0]
    company = form.index('name="company"')
    assert company < form.index("<details")  # visible, not folded away
    assert "nothing is saved or logged" in form and 'href="/about#privacy"' in form


def test_a_result_says_how_much_was_checked(client):
    import re

    page = client.post(
        "/check", data={"mode": "text", "text": "Pay Rs 999 registration fee to confirm your seat."}
    ).text
    line = re.search(r"How much was checked: (\d+) of (\d+) checks applied to this offer\. (\d+) found", page)
    assert line and int(line.group(1)) <= int(line.group(2)) and int(line.group(3)) >= 1
    assert 'href="#checked"' in page and 'id="checked"' in page
