"""Medium-priority roadmap items from the backend audit (11 Dec 2026)."""

import re
import time

import pytest

from offerseal import engine
from offerseal.proof import jws
from offerseal.proof.company import HiringFile, StaticCompanyFiles
from offerseal.report import Document, Severity, Status
from offerseal.web.demo import CLAIMS, KID


def run(demo, file=None, **claims):
    code = jws.sign({"iss": demo.domain, **CLAIMS, **claims}, demo.key, KID)
    report = engine.run(
        Document(text="", code=code, source="code"), StaticCompanyFiles({demo.domain: file or demo.file})
    )
    return report, {c.id: c for c in report.checks}


# ---- CO-3: an optional signed end date ---------------------------------------------------------------------------


def test_an_offer_past_its_end_date_says_so(demo):
    now = int(time.time())
    report, checks = run(demo, iat=now - 3600, exp=now - 60)  # ended a minute ago
    sig = checks["signature"]
    assert sig.status == Status.WARNING and sig.severity == Severity.CAUTION
    assert report.proof.kind == "caution" and report.proof.text.startswith(
        f"Signed by {demo.domain}, but the offer ended"
    )
    assert "really signed by the company" in sig.reason
    assert any("end date has passed" in s for s in report.next_steps)


def test_an_offer_before_its_end_date_is_signed(demo):
    report, checks = run(demo, exp=int(time.time()) + 86_400 * 30)
    assert checks["signature"].status == Status.PASSED and report.proof.kind == "signed"
    assert report.signed.exp and report.signed.exp > time.time()


@pytest.mark.parametrize("exp", ["2027-01-01", -5, True, 1.5])
def test_a_malformed_end_date_is_refused(demo, exp):
    code = jws.sign({"iss": demo.domain, **CLAIMS, "exp": exp}, demo.key, KID)
    with pytest.raises(jws.CodeError):
        jws.parse(code)


def test_an_end_date_before_signing_is_refused(demo):
    code = jws.sign({"iss": demo.domain, **CLAIMS, "iat": 2_000_000_000, "exp": 1_900_000_000}, demo.key, KID)
    with pytest.raises(jws.CodeError, match="before the letter was signed"):
        jws.parse(code)


# ---- CR-4: a revoked key is a warning; the company file is cached 3 minutes ---------------------------------------


def test_a_revoked_key_is_a_serious_warning(demo):
    data = demo.file.model_dump(by_alias=True)
    for key in data["keys"]:
        key["status"] = "revoked"
    report, checks = run(demo, file=HiringFile.model_validate(data))
    sig = checks["signature"]
    assert sig.status == Status.WARNING and sig.severity == Severity.SERIOUS
    assert report.proof.kind == "mismatch" and report.proof.text == f"Key revoked by {demo.domain}"
    assert "revoked the key" in sig.why and any("revoked the key behind this code" in s for s in report.next_steps)


def test_company_files_are_cached_for_three_minutes():
    import inspect

    from offerseal.proof.company import OnlineCompanyFiles

    assert inspect.signature(OnlineCompanyFiles.__init__).parameters["ttl"].default == 180


# ---- CO-2: rotating a key; CO-3 from the command line -------------------------------------------------------------


def test_keys_rotate_retires_the_old_key_and_adds_a_new_one(tmp_path, capsys):
    import json

    from offerseal.cli import main

    old = tmp_path / "old.pem"
    assert main(["keys", "new", "--out", str(old), "--kid", "2026-01"]) == 0
    hiring = tmp_path / "hiring.json"
    assert (
        main(
            [
                "init",
                "--domain",
                "example.com",
                "--name",
                "Example Pvt Ltd",
                "--key",
                str(old),
                "--kid",
                "2026-01",
                "--out",
                str(hiring),
            ]
        )
        == 0
    )
    new = tmp_path / "new.pem"
    assert main(["keys", "rotate", "--hiring", str(hiring), "--out", str(new), "--kid", "2026-12"]) == 0
    data = json.loads(hiring.read_text())
    assert [(k["kid"], k["status"]) for k in data["keys"]] == [("2026-01", "retired"), ("2026-12", "active")]
    assert data["keys"][0]["until"] and new.exists()
    assert main(["keys", "rotate", "--hiring", str(hiring), "--out", str(new), "--kid", "2027-01"]) == 2  # no overwrite
    assert main(["keys", "rotate", "--hiring", str(hiring), "--out", str(tmp_path / "x.pem"), "--kid", "2026-12"]) == 2


def test_sign_open_until_sets_an_end_date(tmp_path):
    from offerseal.cli import end_of_day, main

    key = tmp_path / "k.pem"
    assert main(["keys", "new", "--out", str(key)]) == 0
    base = [
        "sign",
        "--key",
        str(key),
        "--kid",
        "k",
        "--iss",
        "example.com",
        "--name",
        "A B",
        "--role",
        "Intern",
        "--start",
        "2027-01-11",
        "--out-dir",
        str(tmp_path / "s"),
    ]
    assert main([*base, "--open-until", "2099-12-31"]) == 0
    claims = jws.parse((tmp_path / "s" / "code.txt").read_text().strip()).claims
    assert claims["exp"] == end_of_day("2099-12-31")
    assert main([*base, "--open-until", "2020-01-01"]) == 2  # already passed
    assert main([*base, "--open-until", "soon"]) == 2


def test_the_result_page_shows_an_ended_offer(client, demo):
    now = int(time.time())
    code = jws.sign({"iss": demo.domain, **CLAIMS, "iat": now - 3600, "exp": now - 60}, demo.key, KID)
    html = client.post("/v", data={"code": code}).text
    assert "but the offer ended on" in html and "tone-caution" in html and "no longer an open offer" in html


# ---- ST-4 and OV-4: job-post signs and pay that is too good to be true --------------------------------------------


def _warned(text):
    import offerseal

    return {c.id for c in offerseal.check_text(text).checks if c.status == Status.WARNING}


@pytest.mark.parametrize(
    "text",
    [
        "Registration fee Rs 1,499 only (fully refundable after first salary).",
        "Rs 499 processing charges to be paid before joining; salary starts next month.",
        "Kit amount ₹2,000, adjusted in your first month's salary.",
    ],
)
def test_a_named_fee_is_a_fee_even_next_to_the_word_salary(text):
    assert "fee_request" in _warned(text)


@pytest.mark.parametrize(
    "text",
    [
        "There is no registration fee of Rs 500 or any other amount.",
        "Joining bonus Rs 50,000 paid with your first salary.",
        "Your travel and the Rs 2,000 training kit amount are borne by the company.",
    ],
)
def test_no_fee_and_pay_lines_stay_quiet(text):
    assert "fee_request" not in _warned(text)


@pytest.mark.parametrize(
    "text",
    [
        "Data entry work from home. Salary Rs 45,000 - 80,000 per month.",
        "Data entry executive wanted. Salary Rs 60,000 per month.",
        "Home based typing work, earn Rs 50,000 a month.",
        "Data entry work. Salary 45k per month.",
    ],
)
def test_high_pay_for_simple_work_is_a_caution(text):
    import offerseal

    c = next(c for c in offerseal.check_text(text).checks if c.id == "easy_money")
    assert c.status == Status.WARNING and c.severity == Severity.CAUTION and "rarely pays this much" in c.why
    assert c.evidence[0].note and "work" in c.evidence[0].note


@pytest.mark.parametrize(
    "text",
    [
        "Data entry intern. Stipend Rs 15,000 per month.",
        "Software engineer, Rs 1,20,000 per month. You will also do data entry for reports.",
        "Call 90000 00081 for data entry work, paid monthly.",
    ],
)
def test_ordinary_pay_and_skilled_roles_are_not_flagged(text):
    assert "easy_money" not in _warned(text)


# ---- RV-1 and RV-2: the recruiter check's three states, with the file's date --------------------------------------


def test_a_listed_contact_says_so_and_suggests_replying_to_the_listed_one(client, demo):
    html = client.post(
        "/recruiter", data={"company": demo.domain, "contact": "+91 90000 00000", "kind": "whatsapp"}
    ).text
    assert "Listed by the company" in html and "reply to the listed address or number yourself" in html


def test_an_unlisted_contact_names_the_file_and_its_date(client, demo):
    html = client.post("/recruiter", data={"company": demo.domain, "contact": "+91 90000 00077", "kind": "auto"}).text
    assert "Not listed by the company" in html and "is not listed in" in html
    assert "last updated" in html and "If the file may be out of date" in html


def test_no_company_file_says_so(client):
    html = client.post("/recruiter", data={"company": "acme-unlisted.example", "contact": "+91 90000 00077"}).text
    assert re.search(r'class="summary-title">([^<]+)<', html).group(1) == "The company has no hiring file"
    assert "Find the company&#39;s own website yourself" in html


# ---- ST-1: the learn page -----------------------------------------------------------------------------------------


def test_the_learn_page_dates_and_sources_every_outside_fact(client):
    html = client.get("/learn").text
    assert "Spot a fake job offer" in html and html.count("<li><strong>") >= 6
    sources = re.search(r'<h2 id="sources">.*?</ol>', html, re.S).group(0)
    assert sources.count("<li id=") == 4 and sources.count("Read ") == 4
    for ref in re.findall(r'href="#(s-[a-z0-9]+)"', html):  # every footnote points at a listed source
        assert f'id="{ref}"' in sources
    assert 'href="/learn"' in client.get("/").text


# ---- SC-3 and CO-5: the screener's time limit, and decisions and notes ---------------------------------------------


def test_a_slow_screening_stops_and_lists_what_was_not_read():
    from offerseal import screen

    ticks = iter([0, 0, 10, 70, 80, 90])  # started; CV 1 at 0 s; CV 2 at 10 s; CV 3 at 70 s, over the 60 s limit
    req = screen.requirements_from("Python", "", None)
    cvs = [(f"cv{i}.txt", b"Python developer") for i in range(1, 5)]
    result = screen.screen(cvs, req, clock=lambda: next(ticks))
    read = [r for r in result.results if not r.error]
    late = [r for r in result.results if r.error]
    assert len(read) == 2 and len(late) == 2
    assert all("time limit" in r.error and "Screen this CV again" in r.error for r in late)
    assert [r.label for r in late] == ["cv3.txt", "cv4.txt"]


def test_screen_results_have_a_decision_and_notes_kept_in_the_page(client):
    import json
    from html import unescape

    html = client.post("/screen", data={"step": "cvs", "sample": "1", "must": "Python\nSQL"}).text
    assert html.count("data-decide=") >= 2 and "Your decision on" in html and "are never sent" in html
    rows = json.loads(unescape(re.search(r"data-rows='([^']*)'", html).group(1)))
    assert rows[0][-2:] == ["Your decision", "Your notes"] and all(r[-2:] == ["", ""] for r in rows[1:])


# ---- OV-5: the company's name against the offer's domains, when no official website is known ----------------------


@pytest.mark.parametrize(
    ("name", "hosts", "carries"),
    [
        ("Acme Systems Pvt Ltd", ["acme-careers.example"], True),
        ("Tata Consultancy Services", ["tcs.com"], True),
        ("Example Systems Private Limited", ["examplesystems.in"], True),
        ("Acme Systems Pvt Ltd", ["hr-desk-jobs.example"], False),
        ("Global Tech Solutions", ["globaltechsolutions.example"], True),
    ],
)
def test_name_in_domains(name, hosts, carries):
    from offerseal.employer import name_in_domains

    assert name_in_domains(name, hosts) is carries


def test_an_unknown_company_on_an_unrelated_domain_gets_a_note():
    from offerseal.employer import compare
    from offerseal.report import CompanyMatch

    m = CompanyMatch(named="Acme Systems Pvt Ltd", search_url="")
    assert compare(m, ["hr-desk-jobs.example"]).agrees == "name_absent"
    assert compare(m, ["acme-hr.example"]).agrees == "none"
    assert compare(m, ["gmail.com"]).agrees == "none"  # free mail has its own check


# ---- CV-4: skills listed but never shown in use -------------------------------------------------------------------


def test_skills_listed_but_never_used_get_a_tip_quoting_the_skills_line():
    from offerseal import ats

    cv = (
        "Asha Rao\nasha@example.in | +91 90000 00011\n\nSkills\nPython, SQL, Docker, Git\n\nProjects\n"
        "Sales dashboard: cleaned three years of sales data in Python and built weekly charts for the team.\n"
        "Library app: a web app for 400 students with search and due-date reminders, written in Python.\n"
        "\nEducation\nB.Tech CSE, 2027, CGPA 8.1\n"
    )
    jd = "Data Analyst Intern. Must have: Python, SQL, Docker."
    tip = next(s for s in ats.scan(cv, jd).suggestions if s.title.startswith("Show ") and "project" in s.title)
    assert "SQL" in tip.title and "Docker" in tip.title and "Python" not in tip.title
    assert tip.quotes and "SQL" in tip.quotes[0]


def test_no_tip_when_every_skill_is_shown_in_use():
    from offerseal import ats

    cv = (
        "Asha Rao\nasha@example.in\n\nSkills\nPython, SQL\n\nProjects\n"
        "Sales dashboard: wrote SQL queries and Python scripts to clean three years of sales data for the team.\n"
    )
    tips = ats.scan(cv, "Must have: Python, SQL.").suggestions
    assert not any(s.title.endswith("in a project or internship") for s in tips)


# ---- CV-6: the meaning thresholds, measured on labelled pairs -----------------------------------------------------


def test_the_labelled_pairs_are_balanced_and_synthetic():
    import json
    from collections import Counter
    from pathlib import Path

    data = json.loads((Path(__file__).parents[1] / "eval" / "meaning" / "pairs.json").read_text(encoding="utf-8"))
    assert data["synthetic"] is True and len(data["pairs"]) == 50
    assert Counter(p["label"] for p in data["pairs"]) == {"same": 18, "related": 16, "different": 16}


def test_measure_counts_precision_and_recall():
    from eval.meaning_check import measure

    pairs = [{"label": lab} for lab in ("same", "same", "related", "different")]
    m = measure(pairs, [0.6, 0.3, 0.5, 0.1], close=0.4, related=0.22)
    assert m["close_precision"] == 0.5 and m["close_recall"] == 0.5  # 0.6 same and 0.5 related are "close"
    assert m["related_precision"] == 1.0 and m["related_recall"] == 1.0
    assert m["different_called_close"] == 0


def test_the_check_says_so_without_the_model(monkeypatch, capsys):
    from eval import meaning_check

    monkeypatch.setattr(meaning_check.meaning, "encoder", lambda: None)
    assert meaning_check.main([]) == 0 and meaning_check.main(["--gate"]) == 1
    assert "not installed" in capsys.readouterr().out
