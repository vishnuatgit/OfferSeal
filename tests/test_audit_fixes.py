"""The end-to-end audit's findings, each pinned by a test."""

import pytest

import offerseal
from offerseal.extract import ExtractError, extract, garbled
from offerseal.proof import jws
from offerseal.web.app import letter_words


def test_the_sign_page_and_its_qr_endpoint(client):
    page = client.get("/sign")
    assert page.status_code == 200 and "data-sign-app" in page.text and "never leaves your computer" in page.text
    link = "https://offerseal.example/v#eyJhbGciOiJFZERTQSJ9.eyJpc3MiOiJ4In0.sig"
    png = client.post("/api/v1/qr", json={"link": link})
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG") and png.headers["cache-control"] == "no-store"
    for bad in ["javascript:alert(1)", "https://x.example/page", "https://x.example/v#eyJ a b"]:
        assert client.post("/api/v1/qr", json={"link": bad}).status_code == 422
    assert client.post("/api/v1/qr", json={"link": "x" * 5000}).status_code == 422


def test_the_companies_form_takes_a_public_key_from_the_sign_page(client):
    page = client.get("/companies?key=AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-ABCDEFG&kid=2026-12").text
    assert ">AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-ABCDEFG</textarea>" in page and 'href="/sign"' in page


def test_a_screenshot_of_only_the_qr_code_is_not_called_edited(client):
    png = client.get("/demo/qr.png").content
    page = client.post("/v", files={"file": ("qr.png", png, "image/png")}).text
    assert "this letter&#39;s details differ" not in page and "details differ" not in page


def test_only_real_letter_text_is_compared():
    assert letter_words("eyJhbGc.eyJ.x https://a.example/v#eyJhbGc", "eyJhbGc.eyJ.x") == 0
    noise = "i Efe acm fi um et es art rhe ae ol La on Ba Ht i Se Seth Ay he EA eroHgee " * 2  # OCR of a QR code
    assert letter_words(noise, "x") < 12
    letter = "Dear Ananya, we are pleased to offer you the position of Software Engineering Intern at Cobalt Labs, "
    assert letter_words(letter + "starting 11 January 2027, with a stipend of INR 25,000 per month.", "x") >= 12


@pytest.mark.parametrize(
    "pasted",
    [
        "Scan this: https://x.example/v#eyJhbGciOiJFZERTQSJ9.eyJpc3MiOiJ4In0.abc thanks",
        '"eyJhbGciOiJFZERTQSJ9.eyJpc3MiOiJ4In0.abc"',
        "  eyJhbGciOiJFZERTQSJ9.eyJpc3MiOiJ4In0.abc  ",
    ],
)
def test_codes_are_found_in_sloppy_pastes(pasted):
    assert jws.extract(pasted) == "eyJhbGciOiJFZERTQSJ9.eyJpc3MiOiJ4In0.abc"


def test_garbled_ocr_is_not_called_clean():
    assert garbled("OOOO OO! 0000 000 15800 GQOOO OOO") and garbled("")
    assert not garbled("Dear Riya, you are selected for the role of analyst. Pay the fee now.")
    assert not garbled("प्रिय उम्मीदवार आपको चुना गया है शुल्क जमा करें अभी")


def test_garbled_ocr_gets_its_own_headline(monkeypatch):
    from offerseal import engine
    from offerseal.report import Document

    report = engine.run(Document(text="OOOO OO! 0000 000 15800 GQOOO OOO ii ll", ocr=True))
    assert report.warnings.kind == "unreadable"


def test_short_payment_requests_are_caught():
    report = offerseal.check_text("Confirm your slot by sending 499 on GPay to 9876543210")
    assert report.warnings.kind == "serious"


def test_the_company_website_you_enter_is_compared_with_the_offer():
    text = "Selected! Reply from hr@zeta-labs-careers.com. Visit https://zeta-labs-careers.com/accept to accept."
    c = offerseal.check_text(text, company_domain="zetalabs.in").company
    assert c.agrees == "differs" and c.domain == "zetalabs.in" and c.source == "the website you entered"
    same = offerseal.check_text("Selected! Write to hr@zetalabs.in to accept.", company_domain="zetalabs.in").company
    assert same.agrees == "same"


def test_a_damaged_word_file_says_it_could_not_be_opened():
    with pytest.raises(ExtractError, match="could not be opened"):
        extract(b"not a zip at all", "offer.docx")


def test_a_key_made_just_after_midnight_in_india_signs_letters_dated_the_day_before_in_utc():
    from datetime import UTC, datetime

    from offerseal.proof.company import KeyEntry
    from offerseal.proof.verify import _outside_key_dates

    key = KeyEntry.model_validate({"kid": "k", "kty": "OKP", "crv": "Ed25519", "x": "A" * 43, "from": "2026-12-11"})
    just_before = int(datetime(2026, 12, 10, 18, 35, tzinfo=UTC).timestamp())  # 00:05 on 11 Dec in India
    assert _outside_key_dates(just_before, key) is None
    assert "before its key" in _outside_key_dates(int(datetime(2026, 12, 8, tzinfo=UTC).timestamp()), key)


def test_answers_to_forms_are_marked_so_back_and_forward_do_not_send_them_again(client):
    assert "data-posted" in client.post("/check", data={"text": "Pay Rs 999 now"}).text
    assert "data-posted" not in client.get("/").text
    back = client.get("/check", follow_redirects=False)
    assert back.status_code == 303 and back.headers["location"] == "/"


def test_too_big_uploads_get_a_page_people_can_read(client):
    page = client.post("/check", files={"file": ("big.pdf", b"%PDF-" + b"0" * 6_000_000, "application/pdf")})
    assert page.status_code == 413 and "text/html" in page.headers["content-type"]
    assert "That file is too big" in page.text and 'href="/"' in page.text
    api = client.post("/api/v1/check", content=b"x" * 6_000_000, headers={"content-type": "application/json"})
    assert api.status_code == 413 and "too big" in api.json()["error"]


def test_upload_fields_say_their_limit(client):
    assert 'data-max-mb="5"' in client.get("/").text and 'data-max-mb="5"' in client.get("/v").text


def test_steps_show_the_whole_path_and_the_endings_offer_a_next_step(client):
    screen_page = client.get("/screen").text
    assert screen_page.count("<span>3</span>Shortlist") == 1 and 'aria-current="step"' in screen_page
    sign = client.get("/sign").text
    assert sign.count("data-sign-step=") == 3 and "Sealed. Anyone can now check this letter." in sign
    report = client.post("/check", data={"text": "Pay Rs 999 registration fee now"}).text
    assert "data-share-site" in report and "Check another offer" in report
    companies = client.get("/companies").text
    assert "<summary>Use the command line instead</summary>" in companies and 'href="/sign"' in companies
