"""Gaps a review found: misleading headlines, the recruiter page, API edges, errors, and more file types."""

import io
import zipfile

import pytest

from offerseal import engine
from offerseal import extract as ex
from offerseal.proof import builder
from offerseal.report import Document, Status


@pytest.mark.parametrize(
    "text,kind",
    [
        ("", "not_checked"),
        ("Hi, interested in a job? Reply YES", "short"),
        ("Thanks for applying. Our team will reach out after reviewing your profile next week.", "none"),
    ],
)
def test_no_warning_headline_needs_enough_text(text, kind):
    assert engine.run(Document(text=text)).warnings.kind == kind


@pytest.mark.parametrize(
    "text,fires",
    [
        ("Government of India approved internship, AICTE certified.", True),
        ("AICTE approved virtual internship programme for all branches.", True),
        ("Training and Placement Office, an AICTE approved institute.", False),
        ("The internship counts for credits as per AICTE internship guidelines.", False),
        ("Apply only through internship.aicte-india.org.", False),
    ],
)
def test_government_claims(text, fires):
    assert (engine.run(Document(text=text)).by_id("government_claim").status == Status.WARNING) is fires


def test_text_in_another_script_gets_a_note():
    report = engine.run(Document(text="आपका चयन हो गया है। कृपया अपने दस्तावेज़ तैयार रखें और कार्यालय आएं।"))
    assert any("another script" in n for n in report.notes)
    assert not any("another script" in n for n in engine.run(Document(text="Hello there, " * 5)).notes)


def test_skipped_checks_use_real_titles_and_say_why():
    report = engine.run(Document(code="abc", source="code"))
    skipped = [c for c in report.checks if c.reason == "Only the code was given, not the letter's text."]
    assert skipped and all(c.title != c.id for c in skipped)


def test_any_warning_gives_the_helpline():
    steps = engine.run(Document(text="Selected! Email me at arjun.founder@gmail.com to accept.")).next_steps
    assert any("1930" in s for s in steps)


# ---- the recruiter page ---------------------------------------------------------------------------


def test_recruiter_email_on_another_domain_without_a_company_file(client):
    r = client.post(
        "/recruiter", data={"company": "https://www.acme-unlisted.example/", "contact": "hr@acme-careers.example"}
    )
    assert r.status_code == 200
    assert (
        "Not on the company&#39;s own domain" in r.text
        and "acme-careers.example, not on acme-unlisted.example" in r.text
    )
    assert "No offer text was checked" not in r.text and "No warning signs found" not in r.text
    assert "whether this person or address recruits for them" in r.text


def test_recruiter_email_on_the_company_domain(client):
    r = client.post("/recruiter", data={"company": "www.acme-unlisted.example", "contact": "hr@acme-unlisted.example"})
    assert "The company has no hiring file" in r.text and "a good sign, though not proof" in r.text


def test_recruiter_free_mail_is_still_flagged(client):
    r = client.post("/recruiter", data={"company": "acme-unlisted.example", "contact": "acme.hr@gmail.com"})
    assert "free email service" in r.text


# ---- pages and errors -----------------------------------------------------------------------------


def test_an_error_keeps_what_was_pasted(client):
    long = "x" * 100_001
    r = client.post("/check", data={"mode": "text", "text": long})
    assert r.status_code == 400 and long not in r.text
    r = client.post("/check", data={"mode": "text", "text": "   "})
    assert r.status_code == 400 and "data-empty-error" in r.text


def test_mismatch_gives_its_own_headline_and_advice(client, demo):
    r = client.post("/check", data={"text": demo.letter(edited=True) + f"\nVerify: https://x.example/v#{demo.code}"})
    assert "The code is real, but this letter&#39;s details differ" in r.text
    assert "Don&#39;t rely on this letter as it is" in r.text


def test_report_has_a_copy_summary(client):
    r = client.post("/check", data={"text": "Pay the registration fee of Rs. 1,500 to confirm your joining."})
    assert 'data-copy="share-summary"' in r.text and 'id="share-summary"' in r.text
    assert "Fees or deposits: serious" in r.text


def test_api_refuses_an_empty_check_and_an_empty_code(client):
    r = client.post("/api/v1/check", json={})
    assert r.status_code == 422 and "Nothing to check" in r.json()["error"]
    r = client.post("/api/v1/verify", json={"code": "  "})
    assert r.status_code == 422 and "verify link" in r.json()["error"]


def test_wrong_method_and_favicon(client):
    r = client.get("/api/v1/check")
    assert r.status_code == 405 and r.json()["error"] == "Send a POST request with a JSON body."
    r = client.get("/favicon.ico", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/static/favicon.svg"


def test_rate_limit_says_when_to_retry(demo, monkeypatch):
    from fastapi.testclient import TestClient

    from offerseal.proof.company import StaticCompanyFiles
    from offerseal.web.app import create_app

    monkeypatch.setenv("OFFERSEAL_RATE_LIMIT", "1")
    c = TestClient(create_app(files=StaticCompanyFiles({}), demo=demo))
    c.post("/api/v1/check", json={"text": "hello"})
    for path in ("/api/v1/check", "/check"):
        r = c.post(path, json={"text": "hello"}) if path.startswith("/api") else c.post(path, data={"text": "hello"})
        assert r.status_code == 429 and r.headers["retry-after"] == "60"


# ---- files ----------------------------------------------------------------------------------------


def _docx(xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_word_and_text_files_are_read():
    xml = (
        '<w:document><w:body><w:p><w:r><w:t>Pay the registration fee</w:t></w:r><w:r><w:t xml:space="preserve"> of '
        "Rs. 1,500 &amp; join.</w:t></w:r></w:p><w:p><w:r><w:t>Second line</w:t></w:r></w:p></w:body></w:document>"
    )
    out = ex.extract(_docx(xml), "offer.docx")
    assert out.kind == "docx" and out.text == "Pay the registration fee of Rs. 1,500 & join.\nSecond line"
    out = ex.extract(b"Offer letter\nPay Rs 999 now", "offer.txt")
    assert out.kind == "text" and "Pay Rs 999" in out.text


def test_broken_or_huge_word_files_are_refused(monkeypatch):
    with pytest.raises(ex.ExtractError, match="could not be opened"):
        ex.extract(b"PK\x03\x04 not really a zip", "offer.docx")
    with pytest.raises(ex.ExtractError, match="could not be opened"):
        ex.extract(_docx("<x/>").replace(b"word/document.xml", b"word/other00.xml"), "offer.docx")
    monkeypatch.setattr(ex, "MAX_DOCX_XML", 10)
    with pytest.raises(ex.ExtractError, match="too large"):
        ex.extract(_docx("<w:t>" + "a" * 50 + "</w:t>"), "offer.docx")


def test_unsupported_files_suggest_pasting():
    with pytest.raises(ex.ExtractError, match="paste the offer"):
        ex.extract(b"PK\x03\x04 a zip file", "x.zip")


# ---- the companies form ---------------------------------------------------------------------------


def test_builder_takes_the_domain_from_an_email_address():
    assert builder.site("hr@acme.example") == "acme.example"
    assert builder.site("https://www.acme.example/careers") == "acme.example"


def test_builder_messages_have_no_code_backticks():
    with pytest.raises(builder.BuildError) as err:
        builder.public_key("{}", "", "2026-12-01")
    assert "`" not in str(err.value)
