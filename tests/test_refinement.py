"""Fixes from the testing round: speed on hostile text, sealing many letters, the Telegram door, stamping, counts."""

import io
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

import offerseal
from offerseal import followup
from offerseal.proof.company import StaticCompanyFiles
from offerseal.proof.stamp import stamp
from offerseal.web.app import ascii_domain, create_app
from offerseal.web.stats import Stats

LINK = "https://offerseal.example/v#eyJhbGciOiJFZERTQSJ9.eyJpc3MiOiJ4In0.sig"


@pytest.mark.parametrize(
    "text",
    [
        "@" * 3000 + "x@y.co " * 500,
        ("x@y.co " * 14000)[:100_000],
        ("Pay Rs 99 fee to a@b.co. " * 4000)[:100_000],
        ("Email: a@b.co\nTo: c@d.co\n" * 3000)[:100_000],
    ],
    ids=["at-flood", "emails", "fees", "lines"],
)
def test_hostile_text_is_checked_in_seconds(text):
    offerseal.check_text("warm up")
    started = time.perf_counter()
    offerseal.check_text(text)
    assert time.perf_counter() - started < 8  # was over 15 s before sentences were split once per check


def test_sealing_many_letters_is_one_request(client):
    answer = client.post("/api/v1/qr/batch", json={"links": [LINK] * 200})
    assert answer.status_code == 200 and len(answer.json()["images"]) == 200
    assert client.post("/api/v1/qr/batch", json={"links": [LINK] * 201}).status_code == 422
    assert client.post("/api/v1/qr/batch", json={"links": [LINK, "https://evil.example/x"]}).status_code == 422
    assert client.post("/api/v1/qr/batch", json={"links": []}).status_code == 422
    assert "<strong>200</strong><span>letters sealed" in client.get("/impact").text


@pytest.fixture()
def bot(demo, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:fake")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "s3cret-for-tests-only")
    return TestClient(create_app(files=StaticCompanyFiles({demo.domain: demo.file}), demo=demo))


def test_telegram_never_crashes_on_odd_secrets_or_messages(bot):
    good = {"X-Telegram-Bot-Api-Secret-Token": "s3cret-for-tests-only"}
    assert bot.post("/telegram/é", json={}, headers=good).status_code == 404
    odd_header = {"X-Telegram-Bot-Api-Secret-Token": "é".encode()}
    assert bot.post("/telegram/s3cret-for-tests-only", json={}, headers=odd_header).status_code == 404
    for message in (
        {"photo": ["x", 5, None]},
        {"photo": [{"file_id": 7}]},
        {"document": {"file_id": "x", "file_size": "abc", "file_name": "a.pdf"}},
        {"document": "nope"},
        {"text": ["a"]},
    ):
        body = {"message": {"message_id": 1, "chat": {"id": 3}, **message}}
        assert bot.post("/telegram/s3cret-for-tests-only", json=body, headers=good).status_code < 500


def test_stamp_checks_the_link_first(client):
    w = PdfWriter()
    w.add_blank_page(595, 842)
    b = io.BytesIO()
    w.write(b)
    long = "https://x.example/v#eyJ" + "a" * 5000
    r = client.post("/api/v1/stamp", files={"file": ("l.pdf", b.getvalue(), "application/pdf")}, data={"link": long})
    assert r.status_code == 422 and "Seal the letter first" in r.json()["error"]


@pytest.mark.parametrize("rotate", [90, 180, 270])
def test_stamped_rotated_pages_stay_readable(rotate):
    w = PdfWriter()
    w.add_blank_page(595, 842).rotate(rotate)
    b = io.BytesIO()
    w.write(b)
    from offerseal.extract import extract

    assert extract(stamp(b.getvalue(), LINK), "l.pdf").code == LINK.split("#")[1]


def test_an_empty_share_is_not_counted(client):
    assert client.post("/share", data={}).status_code == 400
    assert "<strong>0</strong><span>shared straight from a phone" in client.get("/impact").text


def test_an_email_cut_short_is_not_a_upi_id():
    assert followup.contacts("Mail me at john@gmail. Pay to careers.hr@ybl.")["UPI ID"] == ["careers.hr@ybl"]


def test_website_names_in_other_scripts():
    assert ascii_domain("bücher.de") == "xn--bcher-kva.de" and ascii_domain("example.com") == "example.com"
    assert ascii_domain("\udcff.com") == "\udcff.com"  # not encodable: left alone, then refused as a domain


class FlakyDb:
    def __init__(self):
        self.up, self.rows, self.runs = False, [], []

    def __call__(self, url):
        if not self.up:
            raise OSError("asleep")
        return self

    def run(self, sql, **values):
        self.runs.append(sql)
        if sql.startswith("SELECT"):
            return [("since", date(2026, 12, 1).toordinal()), ("checks.check", 10)]
        return []

    def close(self):
        pass


def test_counts_wait_for_the_database_and_save_all_or_nothing():
    db = FlakyDb()
    s = Stats("postgresql://u:p@db.example/x", connect=db)
    s.add("checks.check", 2)
    s.flush()  # the database is asleep: nothing written, nothing lost
    assert not s.loaded and s.pending["checks.check"] == 2
    db.up = True
    s.flush()  # it woke up: the totals are read first, then the new counts saved in one transaction
    assert s.loaded and s.get("checks.check") == 12 and s.since == date(2026, 12, 1) and not s.pending
    assert db.runs[-1] == "COMMIT" and "START TRANSACTION" in db.runs
