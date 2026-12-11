"""Placement-cell mode: a college's recruiter list (placements.json), the check, the pages and the API."""

import json
import re
import time

import pytest
from fastapi.testclient import TestClient

from offerseal import engine
from offerseal.proof import college
from offerseal.proof.college import PlacementFile, build, parse_placements
from offerseal.proof.company import CompanyFileError, StaticCompanyFiles
from offerseal.report import Document, Severity, Status
from offerseal.web.app import create_app

SITE = "college.example"
PLAN = PlacementFile.model_validate(
    {
        "college": "Example Institute (synthetic)",
        "contact": "placements@college.example",
        "updated": "2026-12-01",
        "recruiters": [
            {
                "name": "Quanta Analytics (fictional)",
                "aliases": ["Quanta Analytics"],
                "domains": ["quanta.example"],
                "visited": "2026-09-03",
                "roles": ["Research Intern"],
            },
            {"name": "Brightpath", "domains": ["https://www.brightpath.example/jobs", "not a domain"]},
        ],
    }
)
COLLEGES = StaticCompanyFiles({SITE: PLAN})


def check(text: str, site: str | None = SITE, colleges=COLLEGES):
    report = engine.run(Document(text=text, college_domain=site), colleges=colleges)
    return report.by_id("college_list")


# ---- the file ---------------------------------------------------------------------------------------------------


def test_the_file_keeps_what_it_can_use():
    brightpath = PLAN.recruiters[1]
    assert brightpath.domains == ["brightpath.example"]  # links reduced to domains, junk dropped
    assert PLAN.recruiters[0].names() == ["Quanta Analytics"]  # the bracketed note is not matched
    odd = PlacementFile.model_validate(
        {"college": "X", "recruiters": [{"name": "A", "domains": ["a.example"], "visited": "2026-02-30"}]}
    )
    assert odd.recruiters[0].visited is None  # a date that doesn't exist is dropped, not the whole list


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (b"\xff\xfe", "not valid JSON"),
        (b"{not json", "not valid JSON"),
        (b'{"recruiters": []}', "does not follow"),
        (json.dumps({"college": "X", "recruiters": [{"name": "A", "domains": ["nope"]}]}).encode(), "does not follow"),
        (
            json.dumps({"college": "X", "recruiters": [{"name": "A", "domains": ["a.example"]}] * 1001}).encode(),
            "follow",
        ),
    ],
)
def test_a_broken_file_is_refused_with_a_reason(raw, reason):
    with pytest.raises(CompanyFileError, match=reason):
        parse_placements(raw)


def test_the_builder_reads_spreadsheet_rows():
    data = build(
        {
            "college": "Example Institute",
            "website": "https://www.college.example/",
            "contact": "placements@college.example",
            "recruiters": "Company,Domain,Date,Roles\n"
            "Quanta, quanta.example hr.quanta.example, 2026-09-03, Intern; Analyst\n\n"
            '"Big, Co", https://big.example/careers\n',
        }
    )
    assert data["college"] == "Example Institute" and data["contact"] == "placements@college.example"
    assert data["recruiters"][0] == {
        "name": "Quanta",
        "domains": ["quanta.example", "hr.quanta.example"],
        "visited": "2026-09-03",
        "roles": ["Intern", "Analyst"],
    }
    assert data["recruiters"][1] == {"name": "Big, Co", "domains": ["big.example"]}
    assert parse_placements(college.to_json(data).encode()).college == "Example Institute"


@pytest.mark.parametrize(
    ("form", "message"),
    [
        ({"college": "", "website": "c.example", "recruiters": "A, a.example"}, "college's name"),
        ({"college": "C", "website": "not a site", "recruiters": "A, a.example"}, "college's website"),
        ({"college": "C", "website": "c.example", "contact": "call me", "recruiters": "A, a.example"}, "contact"),
        ({"college": "C", "website": "c.example", "recruiters": "A, gmail"}, r"Line 1 \(A\)"),
        ({"college": "C", "website": "c.example", "recruiters": "A, a.example, 03-09-2026"}, "YYYY-MM-DD"),
        ({"college": "C", "website": "c.example", "recruiters": "Company,Domain\n"}, "at least one company"),
        ({"college": "C", "website": "c.example", "recruiters": "A, a.example\n" * 1002}, "at most 1000"),
    ],
)
def test_the_builder_says_what_to_fix(form, message):
    with pytest.raises(college.BuildError, match=message):
        build(form)


# ---- the check --------------------------------------------------------------------------------------------------


def test_an_offer_from_a_listed_domain_is_on_the_list():
    result = check("Internship offer. Please reply to internships@quanta.example to accept.")
    assert result.status == Status.PASSED
    assert "quanta.example is Quanta Analytics (fictional)'s domain" in result.notes[0]
    assert "on 3 Sep 2026 for Research Intern" in result.notes[0]
    assert "Placement cell: placements@college.example" in result.notes


def test_a_listed_name_from_another_address_is_a_caution():
    result = check("Congratulations! Quanta Analytics has selected you. Pay Rs 1,499 and mail quanta.hr@gmail.com")
    assert result.status == Status.WARNING and result.severity == Severity.CAUTION
    assert "quanta.hr@gmail.com" in result.evidence[0].quote and "quanta.example" in result.evidence[0].note


def test_a_listed_name_used_as_a_client_is_not_the_employer():
    result = check("Our clients include Quanta Analytics. Join Acme as an intern: write to hr@acme.example")
    assert result.status == Status.UNVERIFIED and "isn't on Example Institute" in result.reason


def test_a_listed_name_with_no_email_asks_the_placement_cell():
    result = check("Quanta Analytics is pleased to offer you the role of Research Intern.")
    assert result.status == Status.UNVERIFIED and "ask your placement cell" in result.reason


@pytest.mark.parametrize(
    ("site", "colleges", "says"),
    [
        ("nowhere.example", COLLEGES, "no recruiter list at https://nowhere.example/.well-known/placements.json"),
        ("not a site", COLLEGES, "isn't a website name"),
        (SITE, None, "offline"),
    ],
)
def test_no_list_is_never_a_warning(site, colleges, says):
    result = check("Pay Rs 999 fee", site, colleges)
    assert result.status == Status.UNVERIFIED and says in result.reason


def test_the_check_is_shown_only_to_students_who_gave_a_college():
    assert check("Pay Rs 999 fee", site=None) is None


def test_a_hostile_list_cant_slow_a_check():
    names = [{"name": f"ab{i} co", "aliases": [f"ab{i}", "ab"], "domains": ["x.example"]} for i in range(1000)]
    hostile = StaticCompanyFiles({SITE: PlacementFile.model_validate({"college": "H", "recruiters": names})})
    text = ("ab client. " * 9000)[:100_000] + " ".join(f"ab{i}" for i in range(1000))
    started = time.perf_counter()
    check(text, colleges=hostile)
    assert time.perf_counter() - started < 6


# ---- the pages --------------------------------------------------------------------------------------------------


@pytest.fixture()
def site(demo, monkeypatch):
    monkeypatch.setenv("OFFERSEAL_RATE_LIMIT", "1000")
    colleges = StaticCompanyFiles({SITE: PLAN, demo.domain: demo.college})
    return TestClient(create_app(files=StaticCompanyFiles({demo.domain: demo.file}), demo=demo, colleges=colleges))


def test_the_college_link_checks_offers_against_the_list(site):
    page = site.get(f"/college/{SITE}")
    assert page.status_code == 200 and "Example Institute (synthetic)" in page.text
    assert f'name="college" value="{SITE}"' in page.text and "Quanta Analytics (fictional)" in page.text
    result = site.post("/check", data={"text": "Please reply to internships@quanta.example", "college": SITE})
    assert "On your college&#39;s recruiter list" in result.text
    fake = site.post("/check", data={"text": "Quanta Analytics selected you. Mail q.hr@gmail.com", "college": SITE})
    assert "Doesn&#39;t match your college&#39;s list" in fake.text


def test_the_demo_college_and_its_examples(site, demo):
    assert site.get("/.well-known/placements.json").json()["college"] == "OfferSeal Demo College (fictional)"
    page = site.get(f"/college/{demo.domain}")
    assert "A campus recruiter&#39;s real offer" in page.text and "campus-name-misused" in page.text
    fake = site.post("/check", data={"sample": "campus-name-misused", "college": demo.domain})
    assert "Doesn&#39;t match your college&#39;s list" in fake.text
    assert "campus-name-misused" not in site.get("/examples").text  # shown only on the college page


def test_a_missing_list_explains_how_to_make_one(site):
    page = site.get("/college/nowhere.example")
    assert page.status_code == 404 and 'href="/college"' in page.text
    assert site.get("/college/not..a..site").status_code == 404


def test_the_poster_and_its_qr_code(site):
    poster = site.get(f"/college/{SITE}/poster")
    assert poster.status_code == 200 and f"/college/{SITE}/qr.svg" in poster.text and "1930" in poster.text
    qr = site.get(f"/college/{SITE}/qr.svg")
    assert qr.headers["content-type"].startswith("image/svg+xml") and b"<svg" in qr.content


def test_the_placement_cell_page_builds_the_file(site):
    assert "Make placements.json" in site.get("/college").text
    made = site.post(
        "/college", data={"college": "Test College", "website": "test.example", "recruiters": "Acme, acme.example"}
    )
    assert made.status_code == 200 and "https://test.example/.well-known/placements.json" in made.text
    assert "http://testserver/college/test.example" in made.text
    file = site.post(
        "/college",
        data={"college": "T", "website": "t.example", "recruiters": "Acme, acme.example", "action": "download"},
    )
    assert file.headers["content-disposition"] == 'attachment; filename="placements.json"'
    assert json.loads(file.text)["recruiters"] == [{"name": "Acme", "domains": ["acme.example"]}]
    bad = site.post("/college", data={"college": "T", "website": "t.example", "recruiters": "Acme"})
    assert bad.status_code == 400 and "Line 1 (Acme)" in bad.text


def test_the_api_and_the_counts(site):
    body = {"text": "Quanta Analytics offers you a role. Mail hr@quanta-jobs.example", "college_domain": SITE}
    checks = {c["id"]: c for c in site.post("/api/v1/check", json=body).json()["checks"]}
    assert checks["college_list"]["status"] == "warning"
    assert "college_list" not in {c["id"] for c in site.post("/api/v1/check", json={"text": "hi"}).json()["checks"]}
    impact = site.get("/impact").text
    assert re.search(r"<strong>1</strong><span>compared with a college's recruiter list, 1 not matching", impact)


def test_the_college_is_remembered_only_in_the_browser(site):
    page = site.get("/").text
    assert 'name="college" value=""' in page and "data-remember-college" in page
    assert "your college's website, if you give it, are remembered in your browser only" in site.get("/about").text
