"""The ATS check for students: rules, the meaning match, AI rewrites, the page and the API. All CVs are synthetic."""

import io
import json
import time

import numpy as np
import pytest
from PIL import Image

from offerseal import ats, coach, meaning, rewrite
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
    assert len(personal.quotes) == len(set(personal.quotes))  # date of birth and gender share a line: quoted once
    assert by_title(r, "Remove the declaration").quotes == [
        "I hereby declare that the above information is true to the best of my knowledge."
    ]
    assert any("references" in t for t in removes)
    assert by_title(r, "Shorten your address").quotes[0].startswith("Permanent Address")
    assert by_title(r, "Replace general phrases").kind == "improve"


def test_weak_lines_are_quoted_for_improving():
    r = ats.scan(WEAK, JD)
    weak = by_title(r, "Start lines with what you did")
    after = [e["after"] for e in weak.examples]
    assert any(a.startswith("Created a website for the college library") for a in after)
    assert any(a.startswith("Predicted house prices") for a in after)
    numbers = by_title(r, "Add numbers to show results")
    assert all("Skills" not in q and "Objective" not in q for q in numbers.quotes)
    assert r.rewrite and r.rewrite[0].startswith("Responsible for")
    assert not any(line.startswith(("I hereby", "I am")) for line in r.rewrite)  # removed, not rewritten
    assert not any("hard-working" in p or "declare" in p for p in r.facts["projects"])
    assert "rewrite" not in r.model_dump()


def test_ats_readability_items():
    r = ats.scan(WEAK, JD, images=2, ocr=True)
    names = {item.name: item.ok for item in r.readable}
    assert names["Text an ATS can read"] is False
    assert "Remove the photo and pictures" in titles(r)
    assert any(t.startswith("Upload your CV as a PDF") for t in titles(r))
    assert any(t.startswith("Add headings called") for t in titles(r))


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
    text, images, ocr, kind, _ = ats.read_cv(GOOD.encode(), "cv.txt")
    assert "Meera" in text and images == 0 and not ocr and kind == "text"
    monkeypatch.setattr(ex, "_ocr", lambda img, seconds: GOOD)
    buf = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(buf, "PDF")
    text, images, ocr, kind, _ = ats.read_cv(buf.getvalue(), "scan.pdf")
    assert ocr and images == 1 and "Meera" in text and kind == "pdf"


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


@pytest.fixture(autouse=True)
def fresh_ai_state(monkeypatch):
    """Each test starts with today's AI cap unused and no model resting."""
    monkeypatch.setattr(rewrite, "_used", 0)
    monkeypatch.setattr(rewrite, "_day", "")
    monkeypatch.setattr(rewrite, "_resting", {})


def answer(rewrites, summary=None) -> bytes:
    content = json.dumps({"rewrites": rewrites, "summary": summary})
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


FACTS = {
    "title": "Junior Data Analyst (synthetic example)",
    "duties": ["Build weekly sales reports and dashboards"],
    "job_skills": ["SQL", "Python"],
    "cv_skills": ["Python", "Excel"],
    "degree": ["B.Sc"],
    "projects": ["Project: house prices predicted with Python for 3 cities"],
}


def test_rewrites_are_off_without_a_key(monkeypatch):
    monkeypatch.delenv(rewrite.KEY_ENV, raising=False)
    assert not rewrite.available()
    out = rewrite.rewrite(["Responsible for the website"], FACTS, post=lambda *a: pytest.fail("sent"))
    assert out.pairs == [] and out.summary is None


def test_only_redacted_lines_and_short_facts_are_sent(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    sent = {}

    def post(body, key, timeout):
        sent["body"] = body
        return answer([{"id": 0, "text": "Built the college library website with a team of 4"}])

    line = (
        "Responsible for the college library website with a team of 4, see github.com/ravi-example or ravi@mail.example"
    )
    out = rewrite.rewrite([line], FACTS, post=post)
    body = json.dumps(sent["body"])
    user = json.loads(sent["body"]["messages"][1]["content"])
    assert user["lines"][0]["line"].count("[removed]") == 2
    assert "github.com" not in body and "ravi@" not in body
    assert user["job"]["duties"] == FACTS["duties"] and user["cv_facts"]["skills"] == ["Python", "Excel"]
    assert sent["body"]["model"] == "openai/gpt-oss-120b" and sent["body"]["reasoning_effort"] == "low"
    assert out.pairs == [(line, "Built the college library website with a team of 4")]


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
    out = rewrite.rewrite(lines, FACTS, post=lambda *a: answer(invented))
    assert out.pairs == [(lines[1], "Predicted house prices with [number]% accuracy")]


def test_the_summary_may_use_only_the_cvs_facts(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    good = (
        "B.Sc graduate applying for Junior Data Analyst, with Python and Excel, and a house price project in 3 cities."
    )
    for summary, kept in [
        (good, True),
        (good.replace("Python and Excel", "Python, Excel and SQL"), False),  # SQL is not in the CV
        (good.replace("3 cities", "12 cities"), False),  # a new number
        ("Passionate " + good, False),
        ("Too short.", False),
    ]:
        out = rewrite.rewrite([], FACTS, post=lambda *a, s=summary: answer([], s))
        assert (out.summary == good) is kept, summary
    assert rewrite.rewrite([], {}, post=lambda *a: pytest.fail("sent")).summary is None


def test_a_rate_limited_model_rests_and_the_next_one_answers(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    tried = []

    def post(body, key, timeout):
        tried.append(body["model"])
        if body["model"] == "openai/gpt-oss-120b":
            raise rewrite.RateLimited(120)
        return answer([{"id": 0, "text": "Created a website for the library"}])

    out = rewrite.rewrite(["Responsible for making a website for the library"], FACTS, post=post)
    assert out.model == "openai/gpt-oss-20b" and tried == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    tried.clear()
    rewrite.rewrite(["Responsible for making a website for the library"], FACTS, post=post)
    assert tried == ["openai/gpt-oss-20b"]  # the first is still resting

    def busy(body, key, timeout):
        raise rewrite.RateLimited(60)

    monkeypatch.setattr(rewrite, "_resting", {})
    with pytest.raises(rewrite.RewriteError, match="busy"):
        rewrite.rewrite(["Responsible for the website"], FACTS, post=busy)


def test_a_model_that_refuses_reasoning_effort_is_asked_again_without_it(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    bodies = []

    def post(body, key, timeout):
        bodies.append(dict(body))
        if "reasoning_effort" in body:
            raise rewrite.BadRequest("400")
        return answer([{"id": 0, "text": "Created a website for the library"}])

    out = rewrite.rewrite(["Responsible for making a website for the library"], FACTS, post=post)
    assert out.pairs and len(bodies) == 2 and "reasoning_effort" not in bodies[1]


def test_the_daily_cap(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    monkeypatch.setenv(rewrite.DAILY_ENV, "2")
    ok = lambda *a: answer([])  # noqa: E731
    rewrite.rewrite(["Responsible for the website"], FACTS, post=ok)
    rewrite.rewrite(["Responsible for the website"], FACTS, post=ok)
    with pytest.raises(rewrite.DailyLimit):
        rewrite.rewrite(["Responsible for the website"], FACTS, post=ok)
    monkeypatch.setattr(rewrite, "_day", "2000-01-01")  # a new day resets it
    rewrite.rewrite(["Responsible for the website"], FACTS, post=ok)
    monkeypatch.setenv(rewrite.DAILY_ENV, "not a number")
    assert rewrite._spend()


def test_models_can_be_chosen(monkeypatch):
    monkeypatch.setenv(rewrite.MODEL_ENV, " llama-3.3-70b-versatile , openai/gpt-oss-20b ")
    assert rewrite._models() == ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"]
    monkeypatch.delenv(rewrite.MODEL_ENV)
    assert rewrite._models() == list(rewrite.DEFAULT_MODELS)


def test_faithfulness_rules():
    assert rewrite.faithful("Worked on a Python script", "Wrote a Python script")
    assert not rewrite.faithful("Worked on a script", "Wrote a Python script")
    assert not rewrite.faithful("Led a team", "Led a team of 5")
    assert not rewrite.faithful("Led a team", "Led a team, see example.com/me")
    assert not rewrite.faithful("Led a team", "Led a team")
    assert not rewrite.faithful("Led a team", "")
    assert not rewrite.faithful("Led a team", "Led a team, showing rapid learning abilities")


def test_a_bad_answer_raises_rewrite_error(monkeypatch):
    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    for raw in (b"not json", b"{}", json.dumps({"choices": [{"message": {"content": "[1, 2"}}]}).encode()):
        with pytest.raises(rewrite.RewriteError):
            rewrite.rewrite(["Responsible for the website"], FACTS, post=lambda *a, raw=raw: raw)


def test_the_request_names_the_app(monkeypatch):
    import urllib.request

    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b"{}"

    def fake_urlopen(request, timeout, context):
        seen["agent"] = request.get_header("User-agent")
        seen["auth"] = request.get_header("Authorization")
        return Reply()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    rewrite._post({}, "test-key-not-real", 1)
    assert seen["agent"].startswith("OfferSeal/") and seen["auth"] == "Bearer test-key-not-real"


def test_the_real_post_fails_cleanly(monkeypatch):
    import email.message
    import urllib.error
    import urllib.request

    def refuse(*a, **k):
        raise OSError("no network in tests")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    with pytest.raises(rewrite.RewriteError):
        rewrite._post({}, "test-key-not-real", 1)
    for code, kind, wait in (
        (429, rewrite.RateLimited, 7.0),
        (400, rewrite.BadRequest, None),
        (500, rewrite.RewriteError, None),
    ):
        headers = email.message.Message()
        headers["retry-after"] = "7"

        def http_error(*a, code=code, headers=headers, **k):
            raise urllib.error.HTTPError(rewrite.URL, code, "error", headers, None)

        monkeypatch.setattr(urllib.request, "urlopen", http_error)
        with pytest.raises(kind) as caught:
            rewrite._post({}, "test-key-not-real", 1)
        if wait:
            assert caught.value.wait == wait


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
    summary = "Applying for Junior Data Analyst with a website project for the college library."
    monkeypatch.setattr(
        rewrite,
        "_post",
        lambda *a: answer([{"id": 0, "text": "Made a website for the college library with friends"}], summary),
    )
    assert 'name="ai"' in client.get("/ats").text
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK, "ai": "1"})
    assert "Made a website for the college library with friends" in r.text and ">AI<" in r.text
    assert "A two-line summary for this job" in r.text and summary in r.text
    # the AI's rewrite replaces OfferSeal's own rewrite of the same line
    assert "Created a website for the college library" not in r.text
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK})
    assert ">AI<" not in r.text  # not without the student's consent
    assert "Created a website for the college library" in r.text  # OfferSeal's own rewrite

    def down(*a):
        raise rewrite.RewriteError("down")

    monkeypatch.setattr(rewrite, "_post", down)
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK, "ai": "1"})
    assert r.status_code == 200 and "AI rewrites aren" in r.text and "Fix these first" in r.text
    monkeypatch.setattr(rewrite, "_post", lambda *a: answer([{"id": 0, "text": "Built it in React for 900 users"}]))
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK, "ai": "1"})
    assert "added things your lines didn" in r.text
    monkeypatch.setenv(rewrite.DAILY_ENV, "0")
    r = client.post("/ats", data={"jd": JD, "cv_text": WEAK, "ai": "1"})
    assert "reached today&#39;s free limit" in r.text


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


# ---- the server's own coaching ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "better"),
    [
        ("Responsible for making a website for the library", "Created a website for the library"),
        ("Worked on a project about predicting house prices", "Predicted house prices"),
        (
            "Helped in organizing the college fest for 2,000 students",
            "Organized the college fest for 2,000 students as part of a team",
        ),
        ("Helped build the placement portal in Django", "Built the placement portal in Django as part of a team"),
        ("Responsible for the development of an Android app", "Developed an Android app"),
        ("Worked on the library website", "Built the library website"),
        ("Was part of the team building a chatbot", "Built a chatbot as part of a team"),
        ("Tasks included writing weekly reports in Excel", "Wrote weekly reports in Excel"),
        ("Worked on many things like sales and marketing", None),
        ("Participated in a hackathon in 2025", None),
        ("Helped with the website", None),
        ("Built a dashboard", None),
    ],
)
def test_stronger_starts_add_nothing(line, better):
    new = coach.strengthen(line)
    assert new == better
    if new:
        assert rewrite.faithful(line, new)


def test_job_words_the_line_is_missing():
    jd = "Sales team. Build weekly sales reports and dashboards. Clean sales data."
    assert coach.job_words("Build weekly sales reports and dashboards", "Hypothesis testing on cricket data", jd) == [
        "sales",
        "build",
        "reports",
    ]
    assert coach.job_words("Build sales reports", "Build sales reports for the shop", jd) == []


def test_meaning_tips_name_the_words_to_use():
    cv = "Ravi (synthetic example)\nProjects\nMade a dashboard of cricket data for the college team\n"
    r = ats.scan(cv, JD, encode=fake_encode)
    tip = next((s for s in r.suggestions if s.title.startswith("Use the job's words")), None)
    assert tip is not None and "Words to use:" in tip.detail


def test_a_missing_skill_points_to_its_likely_line():
    cv = "Asha (synthetic example)\nProjects\nBuilt weekly sales reports and dashboards for the college canteen\n"
    jd = "Requirements:\n- Power BI for weekly sales reports and dashboards\n"
    r = ats.scan(cv, jd, encode=fake_encode)
    add = by_title(r, "Add Power BI")
    assert add.source == "meaning" and add.quotes[0].startswith("Built weekly sales reports")


def test_the_closest_project_goes_first():
    cv = (
        "Ravi (synthetic example)\nravi@mail.example | 90000 00042\nEducation\nB.Sc Statistics, 2027, CGPA 7.9\n"
        "Projects\nA cricket score library in Java for the college team\n"
        "Weekly sales reports and dashboards for a shop, with clean sales data\n"
        "Skills\nSQL, Python, Power BI\n"
    )
    r = ats.scan(cv, JD, encode=fake_encode)
    order = by_title(r, "Put your closest project first")
    assert order.quotes[0].startswith("Weekly sales reports")
    assert not any(s.title.startswith("Put your closest") for s in ats.scan(GOOD, JD, encode=fake_encode).suggestions)


def test_facts_for_the_ai_are_the_cvs_own():
    r = ats.scan(GOOD, JD)
    assert r.facts["title"].startswith("Junior Data Analyst") and "Python" in r.facts["cv_skills"]
    assert r.facts["projects"] and not r.facts["has_summary"]
    assert "facts" not in r.model_dump()


# ---- the meaning model in the companies' CV screener -----------------------------------------------------------


def test_screener_duties_come_from_the_form():
    from offerseal import screen

    text = "Build weekly sales reports\nshort\nBuild weekly sales reports\n" + "\n".join(
        f"Duty number {i}" for i in range(20)
    )
    duties = screen.duties_from(text)
    assert duties[0] == "Build weekly sales reports" and len(duties) == 10 and "short" not in duties


def test_screener_shows_work_by_meaning_without_changing_the_order():
    from offerseal import screen

    req = screen.Requirements(must=["Python"], duties=["Build weekly sales reports and dashboards"])
    cvs = [
        ("a.txt", b"Asha (synthetic example)\nSkills: Python\nMade weekly sales dashboards for the canteen\n"),
        ("b.txt", b"Ravi (synthetic example)\nSkills: Python\nCaptain of the college cricket team\n"),
    ]
    plain = screen.screen(cvs, req)
    meant = screen.screen(cvs, req, encode=fake_encode)
    assert [r.label for r in plain.results] == [r.label for r in meant.results]
    work = {r.label: r.work[0] for r in meant.results}
    assert work["a.txt"]["band"] == "close" and work["a.txt"]["line"].startswith("Made weekly")
    assert work["b.txt"]["line"] is None
    assert plain.results[0].work == []


def test_screener_page_offers_the_work_field_only_with_the_model(client, monkeypatch):
    page = client.post("/screen", data={"step": "jd", "sample": "1"}).text
    assert 'name="duties"' not in page
    monkeypatch.setattr(meaning, "configured", lambda: True)
    monkeypatch.setattr(meaning, "encoder", lambda: fake_encode)
    page = client.post("/screen", data={"step": "jd", "sample": "1"}).text
    assert 'name="duties"' in page and "Build weekly sales reports" in page
    r = client.post(
        "/screen",
        data={
            "step": "cvs",
            "sample": "1",
            "must": "SQL\nPython",
            "duties": "Build weekly sales reports and dashboards",
        },
    )
    assert r.status_code == 200 and "The work, matched by meaning" in r.text
    assert 'name="duties" value="Build weekly sales reports and dashboards"' in r.text


# ---- the checks a match report is expected to have ----------------------------------------------------------


@pytest.mark.parametrize(
    ("jd", "title"),
    [
        ("Junior Data Analyst\nWe need SQL.", "Junior Data Analyst"),
        ("Role: Senior Backend Engineer\nWe are hiring", "Senior Backend Engineer"),
        ("Python Developer - Bengaluru | Example Ltd\nSkills: Python", "Python Developer"),
        ("We are looking for a smart person to join us.\nSkills: SQL", None),
        ("", None),
    ],
)
def test_the_jobs_title(jd, title):
    assert coach.job_title(jd) == title


def test_the_title_in_the_cv_ignores_seniority():
    assert coach.core_title("Junior Data Analyst") == "Data Analyst"
    assert coach.title_in("Aspiring data analyst | SQL, Excel", "Junior Data Analyst")
    assert coach.title_in("Web developer", "Junior Data Analyst") is None
    assert coach.title_in("anything", None) is None


def test_the_title_counts_in_the_match_and_gets_a_tip():
    with_title = ats.scan(GOOD, JD)
    without = ats.scan(GOOD.replace("Data Analyst intern", "Intern"), JD)
    assert with_title.title == "Junior Data Analyst"
    assert with_title.match > without.match
    assert any("job's title" in s.title for s in without.suggestions)
    assert not any("job's title" in s.title for s in with_title.suggestions)


def test_keyword_counts_and_the_repeat_tip():
    jd = JD + "\nSQL every day: SQL reports, SQL checks."
    r = ats.scan(GOOD.replace("SQL", "Postgres", 1), jd)
    assert r.counts["SQL"][0] >= 4
    shown = [s for s in r.suggestions if s.title.startswith("Show SQL")]
    assert (r.counts["SQL"][1] == 1) == bool(shown)


def test_soft_skills_ask_for_an_example():
    r = ats.scan(GOOD, JD + "\nStrong communication and teamwork.")
    names = {i.name: i.ok for i in r.soft}
    assert names == {"communication": False, "teamwork": False}
    tip = next(s for s in r.suggestions if s.title.startswith("Show communication"))
    assert "real example" in tip.detail
    assert not any(s.title.startswith("Add Communication") for s in r.suggestions)
    shown = ats.scan(GOOD + "\nPresented the dashboard to 3 teams; communicated weekly", JD + "\ncommunication")
    assert any(i.ok and i.quote for i in shown.soft)


def test_spelling_and_tool_names():
    found = dict(coach.spelling("Good experiance in in Javascript, github and Mysql. Managment."))
    assert found == {
        "experiance": "experience",
        "Managment": "Management",
        "Javascript": "JavaScript",
        "github": "GitHub",
        "Mysql": "MySQL",
        "in in": "in",
    }
    assert coach.spelling("github.com/someone, me@github.io, Node.js, NumPy, SQL, AWS, .NET") == []
    r = ats.scan(GOOD.replace("Python", "Pyhton").replace("Excel", "excell") + "\nexperiance", JD)
    tip = next(s for s in r.suggestions if s.title == "Fix the spelling")
    assert "experiance → experience" in tip.quotes


def test_mixed_date_formats():
    lines = ["Intern, Jun 2024 - Aug 2024", "Project, 06/2023", "Date of Birth: 01/01/2004"]
    assert set(coach.date_styles(lines)) == {"Jun 2024", "06/2024"}
    assert set(coach.date_styles(["B.Tech, June 2026"])) == {"June 2024"}
    r = ats.scan(GOOD + "\nIntern, Jun 2024 - Aug 2024\nProject, 06/2023", JD)
    assert any(s.title == "Use one date format" for s in r.suggestions)


def test_measurable_results_and_file_type():
    r = ats.scan(GOOD, JD, file_kind="image")
    names = {i.name: i for i in r.readable}
    assert names["A file type an ATS reads (PDF or Word)"].ok is False
    assert names["Measurable results"].ok
    assert not {i.name: i for i in ats.scan(WEAK, JD).readable}["Measurable results"].ok


def test_the_fit_for_a_fresher():
    senior = ats.scan(GOOD, "Senior Data Engineer\nNeeds 5+ years of experience in SQL and Python.")
    fit = {i.name: i for i in senior.fit}
    assert not fit["The job's level"].ok and not fit["Years of experience asked"].ok
    assert any(s.title == "Look for junior or graduate roles too" for s in senior.suggestions)
    fresher = {i.name: i.ok for i in ats.scan(GOOD, JD).fit}
    assert fresher["The job's level"] and fresher["Years of experience asked"]


def test_the_page_shows_the_new_parts_and_keeps_the_cv_to_edit(client):
    jd = JD + "\nStrong communication skills."
    page = client.post("/ats", data={"jd": jd, "cv_text": GOOD}).text
    for part in ("does it suit a fresher?", "In the job", "(soft skill)", "edit it and check again"):
        assert part in page
    assert "Built a sales dashboard" in page.split('name="cv_text"')[1]
