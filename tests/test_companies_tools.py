"""For companies: certificates, the QR stamped onto a letter, the hiring.json check, and the screener extras."""

import io
from datetime import date

from pypdf import PdfWriter

from offerseal import screen
from offerseal.extract import extract
from offerseal.proof import review
from offerseal.proof.company import HiringFile
from offerseal.proof.stamp import StampError, stamp

LINK = "https://offerseal.example/v#eyJhbGciOiJFZERTQSJ9.eyJpc3MiOiJ4In0.sig"


def blank_pdf(pages=1):
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(595, 842)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def test_the_stamped_letter_carries_a_readable_code():
    out = stamp(blank_pdf(2), LINK)
    assert extract(out, "sealed.pdf").code == LINK.split("#")[1]
    for bad in (b"%PDF-1.7 broken", blank_pdf(31)):
        try:
            stamp(bad, LINK)
            raise AssertionError("expected StampError")
        except StampError:
            pass


def test_stamp_api(client):
    ok = client.post("/api/v1/stamp", files={"file": ("l.pdf", blank_pdf(), "application/pdf")}, data={"link": LINK})
    assert ok.status_code == 200 and ok.headers["content-type"] == "application/pdf" and ok.content.startswith(b"%PDF")
    no_link = client.post(
        "/api/v1/stamp", files={"file": ("l.pdf", blank_pdf(), "application/pdf")}, data={"link": "x"}
    )
    not_pdf = client.post("/api/v1/stamp", files={"file": ("l.txt", b"hello", "text/plain")}, data={"link": LINK})
    assert no_link.status_code == not_pdf.status_code == 422 and "PDF" in not_pdf.json()["error"]


def test_hiring_json_review():
    bare = HiringFile.model_validate({"organisation": {"name": "Example"}, "updated": "2024-01-01"})
    notes = " ".join(review.advice(bare, today=date(2026, 12, 11)))
    for words in ("no signing keys", "No email domains", "never_charges_candidates", "careers page", "over a year"):
        assert words in notes


def test_hiring_json_check_page(client, demo):
    page = client.post("/companies/check", data={"domain": f"https://{demo.domain}/x"})
    assert page.status_code == 200 and "Signing keys" in page.text and "held by" not in page.text
    missing = client.post("/companies/check", data={"domain": "unknown-company.example"}).text
    assert "no hiring.json" in missing
    assert "Enter a website" in client.post("/companies/check", data={"domain": "not a site"}).text
    assert client.get("/companies/check").status_code == 200


def test_certificates_show_completion_not_pay(client, demo):
    from offerseal.proof import jws
    from offerseal.web.demo import KID

    claims = {"iss": demo.domain, "name": "Asha", "role": "Data intern", "start": "2026-11-30", "pay": "INR 9"}
    code = jws.sign({**claims, "doc": "certificate"}, demo.key, KID)
    page = client.post("/v", data={"code": code}).text
    assert "Certificate" in page and "Completed on" in page and "INR 9" not in page


def test_screener_flags_duplicates_and_shows_contacts_unless_blind():
    cv = b"Asha Rao asha@example.in +91 90000 00077 Python SQL"
    req = screen.Requirements(must=["Python"])
    named = screen.screen([("a.txt", cv), ("b.txt", cv)], req)
    first, second = sorted(named.results, key=lambda r: r.label)
    assert first.email == "asha@example.in" and first.phone and second.same_as == "a.txt"
    assert "Same text as a.txt" in str(screen.csv_rows(named))
    blind = screen.screen([("a.txt", cv), ("b.txt", cv)], req, blind=True)
    assert all(r.email is None and r.phone is None for r in blind.results)
