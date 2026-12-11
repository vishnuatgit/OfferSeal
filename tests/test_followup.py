"""What to send next: the confirm note, the complaint draft, and sharing from the phone."""

import json
from pathlib import Path

import offerseal
from offerseal import followup

SCAM = (
    "Welcome to Infosys Limited! You are selected. Pay Rs 1,850 to UPI ID fictional.hrdesk@ybl. "
    "Mail hr@infosys-careers.in or call 90000 00077. Details: https://infosys-careers.in/join"
)


def test_contacts_are_found_and_capped():
    found = followup.contacts(SCAM + " a@b.co c@d.co e@f.co g@h.co i@j.co k@l.co")
    assert found["UPI ID"] == ["fictional.hrdesk@ybl"]  # found at the end of a sentence too
    assert "hr@infosys-careers.in" in found["Email"] and len(found["Email"]) == 5
    assert found["Phone"] == ["90000 00077"] and found["Link"] == ["https://infosys-careers.in/join"]
    assert "hr@infosys-careers.in" not in found["UPI ID"]  # an email address isn't a UPI ID


def test_a_scam_gets_both_drafts_with_the_evidence():
    r = offerseal.check_text(SCAM)
    assert "Hello Infosys Limited hiring team" in r.confirm_note and "- Email: hr@infosys-careers.in" in r.confirm_note
    assert "UPI" not in r.confirm_note  # the company doesn't need the scammer's payment ID
    assert '- Money asked of the candidate: "' in r.complaint and "- UPI ID: fictional.hrdesk@ybl" in r.complaint
    assert "[amount, date and transaction ID (UTR)" in r.complaint


def test_no_warnings_no_complaint_and_no_company_no_note():
    r = offerseal.check_text("Hi, thanks for applying. We will share the interview schedule next week.")
    assert r.complaint is None and r.confirm_note is None


def test_the_result_page_shows_the_drafts_escaped(client):
    page = client.post("/check", data={"text": SCAM + ' <script>alert("x")</script>'}).text
    assert 'id="confirm-note"' in page and 'id="complaint"' in page and "cybercrime.gov.in" in page
    assert "<script>alert" not in page


def test_sharing_from_the_phone(client):
    manifest = json.loads(Path("src/offerseal/web/static/manifest.json").read_text(encoding="utf-8"))
    assert manifest["share_target"]["action"] == "/share" and manifest["share_target"]["method"] == "POST"
    shared = client.post("/share", data={"title": "Offer", "text": "Pay Rs 999 registration fee today"})
    assert shared.status_code == 200 and "Serious warning signs" in shared.text
    png = client.get("/demo/qr.png").content
    photo = client.post("/share", files={"file": ("shot.png", png, "image/png")})
    assert photo.status_code == 200
    assert client.post("/share", data={}).status_code == 400  # nothing shared: the form, with a plain message


def test_the_examples_gallery_now_goes_home(client):
    r = client.get("/examples", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/"
