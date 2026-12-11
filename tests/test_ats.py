"""The ATS check for students: rules, the meaning match, AI rewrites, the page and the API. All CVs are synthetic."""

import io
import json
import time

import numpy as np
import pytest
from PIL import Image

from offerseal import ats, meaning, rewrite
from offerseal import extract as ex

JD = """Junior Data Analyst (synthetic example)
Cobalt Retail Analytics, Pune

What you'll do:
- Build weekly sales reports and dashboards
- Clean data and answer questions from the sales team

Requirements:
- SQL
- Python for data analysis
- Power BI or Tableau
- B.Tech / B.Sc / BCA, CGPA 7.0 and above

Good to have: Experience with Google Analytics is a plus
"""

GOOD = """Meera K (synthetic example)
meera.k@mail.example | +91 90000 00011 | linkedin.com/in/meera-k-example
B.Sc Statistics, 2026, CGPA: 8.1/10
Skills: SQL (PostgreSQL), Python, Pandas, Power BI, Excel
Education
B.Sc Statistics, Example College, 2023-2026
Projects
Built a sales dashboard in Power BI for 3 college fest teams, with data cleaned in Pandas
Experience
Data Analyst intern, 3 months: built weekly reports in Excel for a 40-store chain
"""

WEAK = """Ravi S (synthetic example)
Career Objective
To work in a challenging environment where I can use my skills and grow with the organisation.
Personal Details
Date of Birth: 01/01/2004  Gender: Male
Marital Status: Single
Father's Name: S Kumar
Aadhaar: 1234 5678 9012
Permanent Address: 12, Example Street, Example Nagar, Chennai 600001
Projects
Responsible for making a website for the college library with a team of friends and seniors
Worked on a project about predicting house prices using machine learning models and data
I am a hard-working team player and a quick learner.
Declaration
I hereby declare that the above information is true to the best of my knowledge.
References available on request.
"""


def titles(report):
    return [s.title for s in report.suggestions]


def by_title(report, start):
    return next(s for s in report.suggestions if s.title.startswith(start))


# ---- the rules ------------------------------------------------------------------------------------------------


def test_a_good_cv_matches_and_has_little_to_change():
    r = ats.scan(GOOD, JD)
    assert r.match is not None and r.match >= 80
    assert all(item.ok for item in r.skim)
    assert not [s for s in r.suggestions if s.kind == "remove"]
    assert r.top[0].startswith("Meera K")


def test_missing_skills_are_suggested_only_if_true():
    r = ats.scan("Asha (synthetic example)\nasha@mail.example\nSkills: Python, Excel", "Requirements: Python, SQL")
    add = by_title(r, "Add SQL")
    assert add.kind == "add" and "if you have it" in add.title
    assert r.match == 50


def test_personal_details_ids_and_padding_are_removed_with_quotes():
    r = ats.scan(WEAK, JD)
    removes = {s.title: s for s in r.suggestions if s.kind == "remove"}
    assert any("Aadhaar" in t for t in removes)
    personal = next(s for t, s in removes.items() if "date of birth" in t)
    assert "marital status" in personal.title and "parents' names" in personal.title
    assert by_title(r, "Remove the declaration").quotes == [
        "I hereby declare that the above information is true to the best of my knowledge."
    ]
    assert any("references" in t for t in removes)
    assert by_title(r, "Shorten your address").quotes[0].startswith("Permanent Address")
    assert by_title(r, "Replace general phrases").kind == "improve"


def test_weak_lines_are_quoted_for_improving():
    r = ats.scan(WEAK, JD)
    weak = by_title(r, "Start lines with what you did")
    assert any(q.startswith("Responsible for") for q in weak.quotes)
    numbers = by_title(r, "Add numbers to show results")
    assert all("Skills" not in q and "Objective" not in q for q in numbers.quotes)
    assert r.rewrite and r.rewrite[0].startswith("Responsible for")
    assert "rewrite" not in r.model_dump()


def test_ats_readability_items():
    r = ats.scan(WEAK, JD, images=2, ocr=True)
    names = {item.name: item.ok for item in r.readable}
    assert names["Text an ATS can read"] is False
    assert "Remove the photo and pictures" in titles(r)
    assert any(t.startswith("Upload your CV as a PDF") for t in titles(r))
    assert any(t.startswith("Add a heading called") for t in titles(r))


def test_a_job_with_no_known_skills_still_gets_a_result():
    r = ats.scan(GOOD, "We want someone kind and curious who likes people.")
    assert r.match is None and r.notes


def test_empty_and_huge_inputs_are_safe():
    assert ats.scan("", "").match is None
    started = time.monotonic()
    ats.scan(("Python SQL " * 40 + "\n") * 2_500, JD * 50)
    assert time.monotonic() - started < 5


# ---- reading CV files ------------------------------------------------------------------------------------------


def test_pictures_in_a_pdf_are_counted():
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), "white").save(buf, "PDF")
    assert ats.pictures(buf.getvalue()) == 1
    assert ats.pictures(b"%PDF-1.4 not really") == 0


def test_read_cv_reads_text_and_flags_a_scan(monkeypatch):
    text, images, ocr = ats.read_cv(GOOD.encode(), "cv.txt")
    assert "Meera" in text and images == 0 and not ocr
    monkeypatch.setattr(ex, "_ocr", lambda img, seconds: GOOD)
    buf = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(buf, "PDF")
    text, images, ocr = ats.read_cv(buf.getvalue(), "scan.pdf")
    assert ocr and images == 1 and "Meera" in text


# ---- the meaning match -----------------------------------------------------------------------------------------

TOPICS = ["sales", "report", "dashboard", "clean", "data", "question", "cricket", "library"]


def fake_encode(lines):
    """Bag of topic words: lines sharing words point the same way. Enough to test the plumbing without a model."""
    return np.array([[float(t in line.lower()) for t in TOPICS] + [0.01] for line in lines])


def test_meaning_pairs_each_duty_with_the_closest_line():
    r = ats.scan(GOOD, JD, encode=fake_encode)
    jobs = {m["job"]: m for m in r.meaning}
    assert set(jobs) == {
        "Build weekly sales reports and dashboards",
        "Clean data and answer questions from the sales team",
    }
    assert jobs["Build weekly sales reports and dashboards"]["band"] == "close"


def test_meaning_suggests_adding_what_nothing_matches():
    cv = "Ravi (synthetic example)\nCaptain of the college cricket team for two years running\n"
    r = ats.scan(cv, JD, encode=fake_encode)
    adds = [s for s in r.suggestions if s.source == "meaning"]
    assert adds and all(s.kind == "add" for s in adds)
    assert all(m["cv"] is None for m in r.meaning)


def test_a_broken_model_never_breaks_the_check():
    def broken(lines):
        raise RuntimeError("model fell over")

    r = ats.scan(GOOD, JD, encode=broken)
    assert r.meaning == [] and r.match is not None


def test_the_model_is_optional(monkeypatch):
    monkeypatch.setattr(meaning, "_tried", False)
    monkeypatch.setattr(meaning, "_model", None)
    monkeypatch.setenv(meaning.MODEL_ENV, "")
    assert meaning.encoder() is None
    monkeypatch.setattr(meaning, "_tried", False)
    monkeypatch.setenv(meaning.MODEL_ENV, "Z:/no/such/folder")
    assert meaning.encoder() is None
    assert meaning.closest([], ["a line"], fake_encode) == []


def test_the_real_model_when_it_is_installed(monkeypatch, tmp_path):
    pytest.importorskip("model2vec")
    import pathlib

    folder = pathlib.Path("models/potion-base-8M")
    if not (folder / "model.safetensors").exists():
        pytest.skip("the meaning model isn't downloaded (python scripts/get_model.py)")
    monkeypatch.setattr(meaning, "_tried", False)
    monkeypatch.setattr(meaning, "_model", None)
    monkeypatch.setenv(meaning.MODEL_ENV, str(folder))
    encode = meaning.encoder()
    pairs = meaning.closest(
        ["Build weekly sales reports and dashboards"],
        ["Captain of the cricket team", "Made a sales dashboard in Power BI every week"],
        encode,
    )
    assert pairs[0][1].startswith("Made") and pairs[0][2] >= meaning.CLOSE


# ---- AI rewrites -----------------------------------------------------------------------------------------------


def answer(rewrites) -> bytes:
    content = json.dumps({"rewrites": rewrites})
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


def test_rewrites_are_off_without_a_key(monkeypatch):
    monkeypatch.delenv(rewrite.KEY_ENV, raising=False)
    assert not rewrite.available()
    assert rewrite.rewrite(["Responsible for the website"], JD, post=lambda *a: pytest.fail("sent")) == []


def test_only_redacted_weak_lines_are_sent(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    sent = {}

    def post(body, key, timeout):
        sent["body"] = body
        return answer([{"id": 0, "text": "Built the college library website with a team of 4"}])

    line = (
        "Responsible for the college library website with a team of 4, see github.com/ravi-example or ravi@mail.example"
    )
    out = rewrite.rewrite([line], JD, post=post)
    user = json.loads(sent["body"]["messages"][1]["content"])
    assert user["lines"][0]["line"].count("[removed]") == 2
    assert "github.com" not in json.dumps(sent["body"]) and "ravi@" not in json.dumps(sent["body"])
    assert out == [(line, "Built the college library website with a team of 4")]


def test_rewrites_that_invent_things_are_dropped(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    lines = ["Responsible for making a website for the library", "Worked on predicting house prices"]
    invented = [
        {"id": 0, "text": "Built a React website for the library used by 2,000 students"},  # new skill, new number
        {"id": 1, "text": "Predicted house prices with [number]% accuracy"},  # a placeholder is fine
        {"id": 7, "text": "No such line"},
        {"id": True, "text": "A bool is not an id"},
        "not an object",
    ]
    out = rewrite.rewrite(lines, JD, post=lambda *a: answer(invented))
    assert out == [(lines[1], "Predicted house prices with [number]% accuracy")]


def test_faithfulness_rules():
    assert rewrite.faithful("Worked on a Python script", "Wrote a Python script")
    assert not rewrite.faithful("Worked on a script", "Wrote a Python script")
    assert not rewrite.faithful("Led a team", "Led a team of 5")
    assert not rewrite.faithful("Led a team", "Led a team, see example.com/me")
    assert not rewrite.faithful("Led a team", "Led a team")
    assert not rewrite.faithful("Led a team", "")


def test_a_bad_answer_raises_rewrite_error(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    for raw in (b"not json", b"{}", json.dumps({"choices": [{"message": {"content": "[1, 2"}}]}).encode()):
        with pytest.raises(rewrite.RewriteError):
            rewrite.rewrite(["Responsible for the website"], JD, post=lambda *a, raw=raw: raw)


def test_the_real_post_fails_cleanly_offline(monkeypatch):
    import urllib.request

    def refuse(*a, **k):
        raise OSError("no network in tests")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    with pytest.raises(rewrite.RewriteError):
        rewrite._post({}, "test-key-not-real", 1)


# ---- the page and the API --------------------------------------------------------------------------------------


def test_the_form_page(client):
    page = client.get("/ats").text
    assert "Will your CV get past the first look?" in page and "Ladders, 2018" in page
    assert 'name="ai"' not in page  # no AI box when the server has no key
    assert 'aria-current="page"' in page


def test_checking_a_pasted_cv(client):
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK})
    assert r.status_code == 200
    assert "Fix these first" in r.text and "Remove the declaration" in r.text
    assert "I hereby declare that the above information" in r.text


def test_checking_an_uploaded_cv(client):
    r = client.post("/ats", data={"jd": JD}, files={"cv": ("cv.txt", GOOD.encode(), "text/plain")})
    assert r.status_code == 200 and "match with the job" in r.text


def test_the_sample(client):
    r = client.post("/ats", data={"sample": "1"})
    assert r.status_code == 200 and "made-up CV" in r.text


def test_form_errors(client):
    assert "Paste the job description" in client.post("/ats", data={"cv_text": GOOD}).text
    assert "Upload your CV, or paste" in client.post("/ats", data={"jd": JD}).text
    r = client.post("/ats", data={"jd": "x" * 20_001, "cv_text": GOOD})
    assert r.status_code == 400 and "too long" in r.text
    r = client.post("/ats", data={"jd": JD}, files={"cv": ("cv.exe", b"MZ\x90\x00" * 10, "application/octet-stream")})
    assert r.status_code == 400


def test_html_in_a_cv_is_escaped(client):
    cv = 'Ravi <script>alert(1)</script>\nI hereby declare "<img src=x onerror=alert(1)>"'
    r = client.post("/ats", data={"jd": JD, "cv_text": cv})
    assert "<script>alert(1)" not in r.text and "<img src=x" not in r.text


def test_ai_rewrites_on_the_page(client, monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    monkeypatch.setattr(
        rewrite, "_post", lambda *a: answer([{"id": 0, "text": "Made a website for the college library with friends"}])
    )
    assert 'name="ai"' in client.get("/ats").text
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK, "ai": "1"})
    assert "Made a website for the college library with friends" in r.text and ">AI<" in r.text
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK})
    assert ">AI<" not in r.text  # not without the student's consent

    def down(*a):
        raise rewrite.RewriteError("down")

    monkeypatch.setattr(rewrite, "_post", down)
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK, "ai": "1"})
    assert r.status_code == 200 and "AI rewrites aren" in r.text and "Fix these first" in r.text
    monkeypatch.setattr(rewrite, "_post", lambda *a: answer([{"id": 0, "text": "Built it in React for 900 users"}]))
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK, "ai": "1"})
    assert "added things your lines didn" in r.text


def test_the_api(client):
    r = client.post("/api/v1/ats", json={"cv_text": GOOD, "job_description": JD})
    body = r.json()
    assert r.status_code == 200 and body["match"] >= 80 and "rewrite" not in body
    assert {"skim", "readable", "suggestions", "top"} <= set(body)
    assert client.post("/api/v1/ats", json={"cv_text": " ", "job_description": JD}).status_code == 422
    assert client.post("/api/v1/ats", json={"cv_text": GOOD, "job_description": "x" * 20_001}).status_code == 422


def test_the_nav_links_the_cv_check(client):
    page = client.get("/").text
    assert 'href="/ats"' in page
    assert 'href="/screen"' in client.get("/companies").text


# ---- the smart parts: region, fit, priority, outlook, the job post itself ------------------------------------


def test_region_is_read_from_the_job():
    assert ats.region_of(JD) == ("india", True)
    assert ats.region_of("Data Analyst, London, UK. Salary in GBP.") == ("abroad", True)
    assert ats.region_of("Data Analyst. Remote.") == ("india", False)
    r = ats.scan(GOOD, JD, region="abroad")
    assert r.region == "abroad" and not r.region_found


def test_advice_for_a_job_abroad():
    cv = GOOD.replace("+91 90000 00011", "90000 00011") + "\nAddress: 12 Example Street, Pune 411001"
    jd = "Data Analyst, London, UK. Visa sponsorship is not available.\nRequirements: SQL, Python"
    r = ats.scan(cv, jd)
    found = titles(r)
    assert r.region == "abroad"
    assert "Write your phone number with +91" in found and "Say whether you need a visa" in found
    assert "Write your degree in full once" in found and "Show the scale of your CGPA" not in found  # 8.1/10
    assert "Pune, India" in by_title(r, "Shorten your address").detail
    india = titles(ats.scan(cv, JD))
    assert "Write your phone number with +91" not in india and "Say whether you need a visa" not in india


def test_the_fit_years_batch_and_school_marks():
    jd = JD + "\nOpen to the 2025 batch only.\nExperience: 2-3 years\n10th and 12th marks above 60%."
    r = ats.scan(GOOD, jd)
    assert any("2+ years of experience" in n for n in r.notes)
    assert any("2025 batch" in n and "2026" in n for n in r.notes)
    assert r.suggestions[0].title == "Add your 10th and 12th marks"
    assert not any(t.startswith("Add 12th") or t.startswith("Add 10th pass") for t in titles(r))
    assert ats.years_asked("Freshers welcome. 0-1 years of experience.") == 0
    assert ats.years_asked("We are 25 years old") is None
    assert ats.batch_years("Eligibility: passing out in 2026 or 2027") == {"2026", "2027"}


def test_suggestions_come_most_important_first():
    r = ats.scan(WEAK, JD)
    order = [s.priority for s in r.suggestions]
    assert order == sorted(order) and order[0] == 1
    assert r.outlook == "weak" and not r.good


def test_outlook_and_what_is_already_good():
    r = ats.scan(GOOD, JD)
    assert r.outlook in ("strong", "fair")
    assert r.good[0].startswith("Has 5 of the job's 5 must-haves")
    assert ats.scan(GOOD, "Be kind.").outlook is None


SCAM_JD = "\n".join(
    [
        "Data entry job (synthetic example)",
        "Pay the registration fee of Rs 1500 to UPI fictional.hrdesk@ybl.",
        "Skills: Excel",
    ]
)


def test_scam_signs_in_the_job_post_are_flagged():
    jd = SCAM_JD
    r = ats.scan(GOOD, jd)
    assert r.job_warnings and "fee" in r.job_warnings[0]["quote"]
    assert ats.scan(GOOD, JD).job_warnings == []
    assert ats.scan(GOOD, jd, check_job=False).job_warnings == []


def test_the_page_warns_about_a_scam_job_and_offers_the_full_check(client):
    jd = SCAM_JD
    r = client.post("/ats", data={"jd": jd, "cv_text": GOOD})
    assert "this job post has a warning sign" in r.text and 'action="/check"' in r.text


def test_the_region_choice_is_kept(client):
    r = client.post("/ats", data={"jd": JD, "cv_text": GOOD, "region": "abroad"})
    assert "Advice for a job abroad" in r.text and '<option value="abroad" selected>' in r.text
    r = client.post("/ats", data={"jd": JD, "cv_text": GOOD, "region": "mars"})
    assert "Advice for a job in India, read from the job description" in r.text
    body = client.post("/api/v1/ats", json={"cv_text": GOOD, "job_description": JD, "region": "abroad"}).json()
    assert body["region"] == "abroad"
