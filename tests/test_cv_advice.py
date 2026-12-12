"""The CV check's advice: every tip has to be true of the CV and useful for the job. All posts and CVs are synthetic."""

import numpy as np
import pytest

from offerseal import ats, coach, employer, engine, jobpost, screen
from offerseal.api import read_document
from offerseal.checks.more import brands_named
from offerseal.proof.company import StaticCompanyFiles
from offerseal.text import PHONE

POST = """2027 - Summer Software Engineer Intern, Pune
About Figma
Figma is a design platform. We use TypeScript, Kubernetes and AWS, and our customers love MongoDB.
To learn more, follow Figma on LinkedIn, X, YouTube, and Instagram.

What you'll do
Build REST services with the Kafka team
Work with stakeholders across Product, Sales, Customer Support and Recruitment

Who you are
Fluent in any one of these languages: Java, Python, Go, C++, Javascript or a comparable object-oriented language
A degree in Computer Science, Statistics or a related field
Good knowledge of data structures
Docker

Bonus points
Experience with AI tools (e.g., GitHub Copilot) and GraphQL

Benefits
Excel in a place with Figma perks
Figma is an equal opportunity employer, without regard to gender.
"""

CV = """Asha Example (synthetic example)
asha@mail.example | +91 900 000 0051 | github.com/asha-example
Education
Sri Sri Example University, Pune Expected Graduation: June 2028
B.Tech, Computer Science and Engineering CGPA: 7.7 / 10.0
Experience
Backend Intern Aug 2026 - Oct 2026
Example Softwares, Pune, India
• Built an attendance service in FastAPI and PostgreSQL that handles 1,200 students, with sign-in, roles and
a nightly report for each department.
• Fixed 14 bugs in the fees module; documented the API for the next team.
Projects
Letter Checker - FastAPI, Docker
• Built a FastAPI service that checks offer letters against 21 rules and quotes the line behind each warning, with
120 tests.
Skills
Languages: Python, JavaScript, SQL, C, Java (Basic)
Tools: FastAPI, PostgreSQL, Docker, Git
Core: Data structures and algorithms
"""


def tips(report):
    return {s.title: s for s in report.suggestions}


# ---- reading the post -------------------------------------------------------------------------------------------


def test_only_what_the_job_asks_for_is_a_requirement():
    req = screen.parse_jd(POST)
    assert req.must == ["Java or Python or Go or C++ or JavaScript", "Data Structures and Algorithms", "Docker"]
    assert "GraphQL" in req.nice and "GraphQL" not in req.mentioned
    assert "REST APIs" in req.mentioned  # only named in the work
    named = {*req.must, *req.nice}
    # the company's own name, its stack, the teams it works with, the degree's subject, a product with "GitHub" in it
    for word in (
        "Figma",
        "MongoDB",
        "AWS",
        "Sales",
        "Recruitment",
        "Customer Support",
        "Statistics",
        "Git",
        "Excel",
        "OOP",
    ):
        assert word not in named


def test_a_skill_named_only_in_the_work_is_not_a_must():
    req = screen.parse_jd("Backend Intern\nWhat you'll do:\n- Build APIs in Django\nRequirements:\n- Python, SQL")
    assert req.must == ["Python", "SQL"] and req.nice == ["Django"] and req.mentioned == ["Django"]
    # without a list of requirements, the work is all there is to go by
    assert screen.parse_jd("Backend Intern\nWhat you'll do:\n- Build APIs in Django").must == ["Django"]


@pytest.mark.parametrize(
    ("line", "wants"),
    [
        ("At least one general-purpose language (e.g. C++, JavaScript, Python, Java, etc.)", "one"),
        ("Python, Java or Go", "one"),
        ("AWS, Azure or Google Cloud", "one"),
        ("One framework (TensorFlow, PyTorch)", "one"),
        ("JavaScript, React and SQL", "each"),
        ("Python, SQL and Docker", "each"),
        ("Front-end technologies such as JavaScript, React, and GraphQL", "each"),
    ],
)
def test_one_of_a_list_or_each_of_it(line, wants):
    must = screen.parse_jd("Requirements:\n- " + line).must
    assert len(must) == 1 if wants == "one" else len(must) == 3


def test_c_go_and_r_are_found_in_lists_only():
    def found(text, name):
        return bool(screen.term_for(name).pattern.search(text))

    assert found("Languages: Python, SQL, C, Java", "C") and found("C or C++", "C") and found("Go, Rust", "Go")
    assert found("Python or R", "R") and found("Rust/Go/C", "C")
    assert not found("Vitamin C tablets", "C") and not found("Go to our site", "Go") and not found("our R&D team", "R")
    assert not found("the rest of the team", "REST APIs") and found("REST and SQL", "REST APIs")


def test_parts_of_a_post():
    parts = {x.text: x.part for x in jobpost.lines(POST)}
    assert parts["Docker"] == "must"
    assert parts["Build REST services with the Kafka team"] == "duties"
    assert parts["Benefits"] == "skip"
    assert "equal opportunity" not in jobpost.wanted(POST) and "YouTube" not in jobpost.wanted(POST)


def test_the_companys_own_name_can_still_be_asked_for():
    jd = "About MongoDB\nMongoDB is hiring.\nRequirements:\n- Experience with MongoDB and Python"
    assert "MongoDB" in screen.parse_jd(jd).must


@pytest.mark.parametrize(
    ("line", "title"),
    [
        ("2027 - Summer Software Engineer Intern, Dublin", "Software Engineer Intern"),
        ("Software Engineering Intern (2027 Start) - London", "Software Engineering Intern"),
        ("Master's Machine Learning Engineer, Intern", "Machine Learning Engineer Intern"),
        ("Intern - Software Engineer", "Software Engineer Intern"),
        ("PhD Intern, Data Science (2027)", "Data Science Intern"),
        ("Hiring: Python Developer", "Python Developer"),
    ],
)
def test_titles_as_companies_write_them(line, title):
    assert coach.job_title(line + "\nRequirements: Python") == title


def test_one_title_in_two_forms():
    assert coach.title_in("Software Engineering Intern | Python", "Software Engineer Intern")
    assert coach.title_in("ML Engineer", "Machine Learning Engineer")
    assert coach.title_in("Example Lab Summer Student | Python", "Example Lab Student")
    assert not coach.title_in("B.Tech in Computer Engineering", "Software Engineer Intern")
    assert coach.level("", "Product Manager Intern") == "entry"


# ---- reading the CV ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("phone", ["+91 900 000 0011", "+91 90000 00011", "(+91) 90000-00011", "90000 00011"])
def test_phone_numbers_in_any_grouping(phone):
    assert PHONE.search(phone)


def test_a_wrapped_point_is_read_whole():
    lines = [line for line, _ in ats._points(CV)]
    assert any(
        x.endswith("a nightly report for each department.") and x.startswith("Built an attendance") for x in lines
    )
    work = ats._work_lines(ats._points(CV))
    assert len(work) == 3 and not any("Aug 2026" in x for x in work)


def test_a_good_cv_is_read_right():
    r = ats.scan(CV, POST)
    ok = {i.name: i.ok for i in r.readable}
    assert ok["Phone number"] and ok["Spelling of common words and tools"]  # "Sri Sri" is a name, not a slip
    assert ats._graduation_year(ats._lines(CV)) == "2028"
    assert r.ready >= 90
    assert not any(t.startswith("Add your") for t in tips(r))


def test_a_word_typed_twice():
    assert coach.spelling("Sri Sri University, Bora Bora") == []
    assert dict(coach.spelling("worked in in labs. The the end")) == {"in in": "in", "The the": "The"}


def test_fonts_of_one_family_count_once():
    names = ["ABCDEF+LMRoman10-Regular-Identity-H", "LMRoman10-Bold", "CMBX12", "CMR10", "SFRM1000"]
    assert {ats._font_family(n) for n in names} == {"Computer Modern"}
    assert ats._font_family("ABCDEF+Calibri-Bold") == "Calibri"
    assert ats._font_family("CMSY10") is None and ats._font_family("FontAwesome5Free-Solid") is None


def test_a_number_at_the_end_of_a_line_is_not_an_address():
    assert not ats.ADDRESS.search("Cleaned a dataset of 120000") and not ats.ADDRESS.search("Handled Rs 250 000")
    assert ats.ADDRESS.search("12, Example Street, Example Nagar, Chennai 600001")


# ---- can the student apply? -------------------------------------------------------------------------------------


def test_what_stops_an_application_comes_first():
    jd = "Software Engineer Intern\nEligibility:\n- 2027 graduates only\n- CGPA 8 and above\n- Python"
    r = ats.scan(CV, jd)
    assert len(r.blockers) == 2 and r.notes[:2] == r.blockers and r.outlook == "weak"
    assert "2027 batch" in r.blockers[0] and "7.7" in r.blockers[1]
    fits = ats.scan(CV, jd.replace("2027 graduates only", "graduating in 2027 or later").replace("CGPA 8", "CGPA 7"))
    assert fits.blockers == [] and fits.outlook == "strong"


@pytest.mark.parametrize(
    ("line", "level"),
    [
        ("Currently pursuing a Ph.D. in computer science", "PhD"),
        ("Pursuing a Master's or PhD degree in Statistics", "Master's or PhD"),
        ("Pursuing a Bachelor's, Master's or PhD degree", None),
        ("Enrolled in a degree in Computer Science; a Master's student is welcome too", None),
        ("Learn from senior engineers", None),
    ],
)
def test_the_level_of_study(line, level):
    assert ats.study_level("Research Intern\nRequirements:\n- " + line) == level


# ---- the suggestions --------------------------------------------------------------------------------------------


def test_the_headline_is_made_of_the_cvs_own_skills():
    tip = tips(ats.scan(CV, POST))["Put the job's title in a headline under your name"]
    assert tip.examples == [{"before": None, "after": "Software Engineer Intern | Python, Docker, FastAPI"}]
    with_it = CV.replace("asha@mail", "Software Engineer Intern | Python, Docker\nasha@mail", 1)
    assert not any("headline" in t for t in tips(ats.scan(with_it, POST)))
    # never for a job the CV doesn't fit, or a senior one
    for jd in ("iOS Intern\nRequirements: Swift, iOS, Figma", "Senior Python Developer\nRequirements: Python"):
        assert not any("headline" in t for t in tips(ats.scan(CV, jd)))


def test_missing_skills_are_one_tip_with_the_nearest_thing_the_student_has():
    r = ats.scan(CV, "Web Intern\nRequirements: TypeScript, Kubernetes, Figma, Python")
    adds = [s for s in r.suggestions if s.title.startswith("Add ")]
    assert len(adds) == 1 and "TypeScript" in adds[0].title and "Kubernetes" in adds[0].title
    assert "TypeScript (you have JavaScript)" in adds[0].detail and "Never add a skill you don't have" in adds[0].detail


def test_a_skill_written_oddly_is_fixed_not_added():
    cv = CV.replace("PostgreSQL", "Postgre SQL").replace("Docker", "Dokcer")
    found = tips(ats.scan(cv, "Intern\nRequirements: PostgreSQL, Docker"))
    assert "Write “Postgre SQL” as “PostgreSQL”" in found and "Write “Dokcer” as “Docker”" in found
    assert not any(t.startswith("Add ") for t in found)


def test_no_silly_tips():
    jd = (
        "Associate Engineer\n"
        "Eligibility:\n"
        "- B.E/B.Tech\n"
        "- 60% in 10th and 12th\n"
        "Requirements:\n"
        "- Git, data structures, SQL\n"
        "- Good communication skills"
    )
    found = tips(ats.scan(CV, jd))
    assert not any("B.Tech" in t or "12th pass" in t or "Communication" in t for t in found)
    assert not any(t.startswith("Show") and ("Git" in t or "Data Structures" in t) for t in found)
    assert "Show SQL in a project or internship" not in found  # PostgreSQL in a project shows it
    mech = "Arjun P\narjun@mail.example | 90000 00041\nB.Tech Mechanical, 2026\nSkills: AutoCAD"
    assert "Add your LinkedIn link" in tips(ats.scan(mech, "Design Trainee\nRequirements: AutoCAD"))


def test_a_different_degree_is_said_plainly():
    r = ats.scan(CV, "Finance Trainee\nRequirements:\n- MBA\n- Excel")
    tip = tips(r)["Name your degree the way the job does"]
    assert "MBA" in tip.detail and "ask whether it counts" in tip.detail


def test_numbers_are_asked_for_only_when_most_lines_have_none():
    assert "Add numbers to show results" not in tips(ats.scan(CV, POST))
    plain = (
        "Ravi\n"
        "Projects\n"
        "- Built a model that predicts crop prices for local farmers\n"
        "- Made a website for the college library team\n"
    )
    quotes = tips(ats.scan(plain, POST))["Add numbers to show results"].quotes
    assert quotes[0].endswith("how accurate, and on how many rows?") and quotes[1].endswith("how many users or pages?")


def test_the_second_look_drops_what_is_not_worth_saying():
    def tip(title, priority=3, kind="improve", quotes=()):
        return ats.Suggestion(kind=kind, title=title, detail="", priority=priority, quotes=list(quotes))

    out = ats._second_look(
        [
            tip("Reword it", quotes=["I hereby declare"]),
            tip("Remove the declaration", 4, "remove", ["I hereby declare"]),
            tip("Same", 2),
            tip("Same", 3),
            *[tip(f"Line tip {n}", quotes=["one line"]) for n in range(4)],
            *[tip(f"Other {n}") for n in range(12)],
            tip("Small", 4),
        ]
    )
    names = [t.title for t in out]
    assert "Reword it" not in names and names.count("Same") == 1 and "Remove the declaration" in names
    assert sum(n.startswith("Line tip") for n in names) == 2
    assert len([t for t in out if t.kind != "remove"]) == ats.MAX_TIPS and "Small" not in names


def test_generic_duties_give_no_rewording_tips():
    def same(lines):  # every line "related" to every other
        return np.array([[1.0, 3.2 * (i % 2)] for i, _ in enumerate(lines)])

    jd = (
        "Software Engineer Intern\n"
        "What you'll do\n"
        "Share feedback and work with your team every week\n"
        "Present your project at the end of the internship"
    )
    titles = tips(ats.scan(CV, jd, encode=same))
    assert not any(t.startswith("Use the job's words") for t in titles)


def test_soft_skills_are_found_by_what_shows_them():
    jd = "Intern\nRequirements: Python, communication, teamwork and leadership skills"
    shown = {i.name: i.ok for i in ats.scan(CV, jd).soft}
    assert shown["communication"]  # "documented the API for the next team"
    assert not shown["teamwork"]


# ---- the job post itself ----------------------------------------------------------------------------------------


def check(text):
    report = engine.run(read_document(text.encode()), StaticCompanyFiles({}))
    return {c.id for c in report.checks if c.status == "warning"}


def test_follow_us_and_payments_products_are_not_paid_tasks():
    for line in (
        "To learn more, follow Example Labs on LinkedIn, X, YouTube, and Instagram.",
        "You will work on features like UPI payments in our apps.",
        "Companies like Example Pay build apps for payment and need engineers.",
    ):
        assert "easy_money" not in check("Software Engineer Intern\n" + line)
    assert "easy_money" in check("Like YouTube videos and earn Rs 50 per video.")
    assert "easy_money" in check("Follow our pages and get paid daily.")


def test_the_company_behind_a_job_post():
    def named(text):
        return [n.name for n in employer.names(text, brands_named(text))]

    post = (
        "Data Intern\nExample Rank helps companies like Amazon hire.\nYou will join the Data team.\nAbout Cobalt Labs:"
    )
    assert named(post) == ["Cobalt Labs"]
    assert named("Join Cobalt's Machine Learning team as an intern.") == ["Cobalt"]
    assert named("At Cobalt Labs, we build tools.\nAbout the role\nAbout us") == ["Cobalt Labs"]


def test_knowing_something_is_not_a_duty():
    for line in (
        "Have a foundation in computer science theory and data structures",
        "Strong understanding of databases",
        "Fluent in any one of Java or Python",
        "Our Data Science team partners with teams across the company",
        "Example Pay's Applied ML group builds fraud models",
        "The payments team ensures the accuracy of financial data",
    ):
        assert not ats._a_task(line)
    for line in (
        "Build dashboards for the sales team",
        "You will improve our data pipelines",
        "The intern will write tests for the payments API",
    ):
        assert ats._a_task(line)


def test_the_visa_tip_goes_away_once_the_cv_says_it():
    jd = "Software Engineer Intern, Dublin, Ireland\nRequirements: Python. Must be authorized to work in Ireland."
    title = "Say whether you need a visa"
    assert title in tips(ats.scan(CV, jd))
    said = CV.replace("Sri Sri", "Indian citizen; will need visa sponsorship\nSri Sri", 1)
    assert title not in tips(ats.scan(said, jd))
