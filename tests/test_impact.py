"""Impact counts: numbers only, saved when there is a database, shown on /impact."""

from datetime import date

import offerseal
from offerseal.web.stats import Stats


class FakeDb:
    def __init__(self, rows=(), fail=False):
        self.rows, self.fail, self.runs = list(rows), fail, []

    def __call__(self, url):
        if self.fail:
            raise OSError("down")
        return self

    def run(self, sql, **values):
        self.runs.append((sql, values))
        return self.rows if sql.startswith("SELECT") else []

    def close(self):
        pass


def test_counts_are_names_and_numbers_only():
    s = Stats()
    s.add("checks.check")
    s.add("Not A Name; DROP TABLE")
    s.add("checks.check", 0)
    s.record(offerseal.check_text("Pay Rs 999 registration fee to unique-marker-xyz@ybl now"), "check")
    assert s.get("checks.check") == 2 and s.get("signs.fee_request") == 1 and s.get("result.serious") == 1
    assert not any("unique" in name or "@" in name for name in s.counts)


def test_saved_and_loaded_with_a_database():
    db = FakeDb(rows=[("since", date(2026, 12, 1).toordinal()), ("checks.check", 40)])
    s = Stats("postgresql://u:p@db.example/neondb", connect=db)
    assert s.saved and s.since == date(2026, 12, 1) and s.get("checks.check") == 40
    s.add("checks.check", 2)
    s.flush()
    upserts = [v for sql, v in db.runs if "ON CONFLICT (name) DO UPDATE" in sql]
    assert upserts == [{"name": "checks.check", "n": 2}] and not s.pending
    s.flush()  # nothing new: nothing sent
    assert len([1 for sql, _ in db.runs if "DO UPDATE" in sql]) == 1


def test_a_database_outage_never_loses_counts_or_stops_the_service():
    db = FakeDb()
    s = Stats("postgresql://u:p@db.example/neondb", connect=db)
    db.fail = True
    s.add("checks.check")
    s.flush()
    assert s.pending["checks.check"] == 1 and s.get("checks.check") == 1
    assert Stats("postgresql://u:p@db.example/x", connect=FakeDb(fail=True)).get("checks.check") == 0


def test_the_impact_page_counts_real_checks_but_not_examples(client):
    client.post("/check", data={"text": "Pay Rs 999 registration fee today"})
    client.post("/check", data={"sample": "fee-upi"})
    page = client.get("/impact").text
    assert "OfferSeal in numbers" in page and "<strong>1</strong><span>offers and job posts checked" in page
    assert "Fees or deposits" in page and "start again when it restarts" in page


def test_was_this_right_counts_one_answer_per_result(client):
    import re

    page = client.post("/check", data={"text": "Pay Rs 999 fee"}).text
    token = re.search(r'data-feedback="([^"]+)"', page).group(1)
    assert client.post("/api/v1/feedback", json={"answer": "yes", "token": token}).json() == {"ok": True}
    for _ in range(5):  # the same result again, a made-up token, or none: thanked, never counted
        client.post("/api/v1/feedback", json={"answer": "no", "token": token})
    client.post("/api/v1/feedback", json={"answer": "no", "token": "abc.def"})
    client.post("/api/v1/feedback", json={"answer": "no"})
    assert client.post("/api/v1/feedback", json={"answer": "maybe", "token": token}).status_code == 422
    assert "100%" in client.get("/impact").text and "(1 answer)" in client.get("/impact").text
