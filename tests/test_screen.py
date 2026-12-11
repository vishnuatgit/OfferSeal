"""Screening CVs against a job description (synthetic CVs only)."""

import io
import zipfile

import pytest
from starlette.testclient import TestClient

import offerseal
from offerseal import screen
from offerseal.extract import ExtractError
from offerseal.web.app import create_app


def req(must="", nice="", cgpa=None):
    return screen.requirements_from(must, nice, cgpa)


def docx(text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(
            "word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
        )
    return out.getvalue()


def test_parse_jd_splits_must_and_nice_and_joins_alternatives():
    jd = screen.samples()["jd"]
    r = screen.parse_jd(jd)
    assert r.must[:5] == ["Data Analysis", "SQL", "Excel", "Python", "Power BI or Tableau"]
    assert "B.Tech / B.E. or B.Sc or BCA" in r.must and "Communication" in r.must
    assert r.nice == ["Statistics", "Google Analytics"] and r.min_cgpa == 7.0


@pytest.mark.parametrize(
    ("jd", "must", "nice"),
    [
        ("Skills: C/C++ and HTML, CSS", ["C or C++", "HTML", "CSS"], []),
        ("Must have: Java/Python, React or Angular", ["Java or Python", "React or Angular"], []),
        ("B.E., BCA, MCA with 60%", ["B.Tech / B.E. or BCA or MCA"], []),
        ("Requirements\nPython\nPreferred\nDocker\nKubernetes", ["Python"], ["Docker", "Kubernetes"]),
        ("Python. Knowledge of AWS is a plus.", ["Python"], ["AWS"]),
        ("We want a kind and curious person.", [], []),
    ],
)
def test_parse_jd_cases(jd, must, nice):
    r = screen.parse_jd(jd)
    assert (r.must, r.nice) == (must, nice)


def test_words_that_only_look_like_skills_are_not_matched():
    r = screen.parse_jd("Requirements: react quickly to customer issues, excel at teamwork, go the extra mile.")
    assert r.must == []


def test_requirements_typed_by_hand():
    r = req("python, sql\nKubernetes Operators\n\n,", "react\nPython", "7.5")
    assert r.must == ["Python", "SQL", "Kubernetes Operators"] and r.nice == ["React"] and r.min_cgpa == 7.5
    assert req("x", "", "11").min_cgpa is None and req("x", "", "abc").min_cgpa is None
    assert len(req("\n".join(f"skill{i}" for i in range(100))).must) == screen.MAX_TERMS


def test_screening_ranks_quotes_and_uses_implied_skills():
    s = offerseal.screen_cvs(screen.sample_cvs(), jd=screen.samples()["jd"])
    assert [r.label for r in s.results] == ["sample-cv-meera.txt", "sample-cv-arjun.txt", "sample-cv-farah.txt"]
    meera = s.results[0]
    assert meera.must_found == len(s.requirements.must) and meera.cgpa == 8.1 and meera.cgpa_ok
    sql = next(f for f in meera.must if f.name == "SQL")
    assert sql.found and "PostgreSQL" in sql.quote
    farah = s.results[-1]
    assert farah.cgpa_ok is False and "Python" in farah.missing


def test_implied_skill_is_named():
    s = screen.screen([("a.txt", b"Built dashboards with MySQL")], req("SQL"))
    found = s.results[0].must[0]
    assert found.found and found.via == "MySQL"


def test_word_docx_text_and_custom_terms():
    s = screen.screen([("a.docx", docx("Skills: Kubernetes Operators, Python"))], req("kubernetes operators\nPython"))
    assert s.results[0].must_found == 2


def test_blind_mode_hides_file_names():
    s = screen.screen([("Asha Rao CV.txt", b"Python")], req("Python"), blind=True)
    assert s.results[0].label == "CV 1" and s.results[0].file is None
    assert "Asha" not in screen.csv_text(s)


def test_unreadable_files_are_listed_last_with_a_reason():
    cvs = [("x.exe", b"MZ\x90\x00"), ("big.pdf", b"%PDF" + b"0" * screen.MAX_CV_BYTES), ("ok.txt", b"Python")]
    s = screen.screen(cvs, req("Python"))
    assert s.results[0].label == "ok.txt"
    errors = {r.label: r.error for r in s.results[1:]}
    assert "PDF, Word" in errors["x.exe"] and "over 2 MB" in errors["big.pdf"]


def test_scans_go_to_ocr_and_are_capped(monkeypatch):
    class Out:
        text = "Python developer, CGPA 8"

    calls = []
    monkeypatch.setattr(screen, "extract", lambda data, name: calls.append(name) or Out())
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    s = screen.screen([(f"scan{i}.png", png) for i in range(screen.MAX_OCR_CVS + 1)], req("Python"))
    read = [r for r in s.results if not r.error]
    assert len(calls) == screen.MAX_OCR_CVS and len(read) == screen.MAX_OCR_CVS and all(r.ocr for r in read)
    assert "at a time" in s.results[-1].error


def test_a_server_without_ocr_says_so(monkeypatch):
    from offerseal.extract import OcrUnavailable

    def missing(data, name):
        raise OcrUnavailable("no tesseract")

    monkeypatch.setattr(screen, "extract", missing)
    s = screen.screen([("scan.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20)], req("Python"))
    assert "can't read photos" in s.results[0].error


def test_cv_text_errors():
    with pytest.raises(ExtractError, match="could not be read"):
        screen.cv_text(b"%PDF-1.4 broken", "a.pdf")


def test_csv_cells_cannot_run_as_formulas():
    s = screen.screen([("=HYPERLINK(1).txt", b"Python"), ("+cmd.txt", b"")], req("Python\n-x"))
    rows = screen.csv_text(s).splitlines()
    assert rows[0].startswith("Rank,CV,") and rows[0].endswith("Your decision,Your notes")
    assert all(not line.split(",")[1].startswith(("=", "+", "-", "@")) for line in rows[1:])


# ---- the web pages and the API ----------------------------------------------------------------


@pytest.fixture()
def client():
    return TestClient(create_app())


def test_the_three_steps(client):
    assert "Find the requirements" in client.get("/screen").text
    step2 = client.post("/screen", data={"step": "jd", "jd": screen.samples()["jd"]})
    assert step2.status_code == 200 and "Power BI or Tableau" in step2.text and 'name="cvs"' in step2.text
    files = [("cvs", ("asha.txt", b"Python, SQL, Power BI. B.Sc, CGPA 8.2", "text/plain"))]
    out = client.post("/screen", data={"step": "cvs", "must": "Python\nSQL", "min_cgpa": "7"}, files=files)
    assert out.status_code == 200 and "Shortlist" in out.text and "asha.txt" in out.text
    assert 'id="screen-csv"' in out.text and "data-download-csv" in out.text
    assert out.headers["cache-control"].startswith("no-store")


def test_the_sample_needs_no_files(client):
    out = client.post("/screen", data={"step": "cvs", "sample": "1", "must": "Python"})
    assert out.status_code == 200 and "sample-cv-meera.txt" in out.text and "made up" in out.text


def test_jd_from_a_file(client):
    files = {"jd_file": ("jd.docx", docx("Requirements: Python and Django"), "application/octet-stream")}
    out = client.post("/screen", data={"step": "jd"}, files=files)
    assert out.status_code == 200 and "Django" in out.text


@pytest.mark.parametrize(
    ("data", "files", "message"),
    [
        ({"step": "jd", "jd": " "}, None, "Paste the job description"),
        ({"step": "cvs", "must": "Python"}, None, "Choose the CVs"),
        ({"step": "cvs", "must": ""}, [("cvs", ("a.txt", b"Python", "text/plain"))], "at least one requirement"),
        (
            {"step": "cvs", "must": "Python"},
            [("cvs", (f"{i}.txt", b"Python", "text/plain")) for i in range(25)],
            "at most 20",
        ),
    ],
)
def test_form_errors_are_plain(client, data, files, message):
    out = client.post("/screen", data=data, files=files)
    assert out.status_code == 400 and message in out.text


def test_edit_keeps_the_requirements(client):
    out = client.post("/screen", data={"step": "edit", "must": "Python\nSQL", "nice": "Docker", "min_cgpa": "7"})
    assert out.status_code == 200 and "Python\nSQL</textarea>" in out.text and 'value="7.0"' in out.text


def test_the_page_escapes_file_names(client):
    files = [("cvs", ("<img src=x onerror=alert(1)>.txt", b"Python", "text/plain"))]
    out = client.post("/screen", data={"step": "cvs", "must": "Python"}, files=files)
    assert "<img src=x" not in out.text and "&lt;img src=x" in out.text


def test_api(client):
    files = [("cvs", ("a.txt", b"Python and SQL", "text/plain")), ("cvs", ("b.txt", b"Java", "text/plain"))]
    out = client.post("/api/v1/screen", data={"jd": "Requirements: Python, SQL", "min_cgpa": "7"}, files=files)
    body = out.json()
    assert out.status_code == 200 and body["requirements"]["min_cgpa"] == 7.0
    assert [r["label"] for r in body["results"]] == ["a.txt", "b.txt"] and body["results"][0]["must_found"] == 2
    assert client.post("/api/v1/screen", data={"must": "Python"}).status_code == 422
    assert client.post("/api/v1/screen", data={"jd": "kind people"}, files=files).status_code == 422
    assert client.post("/api/v1/screen", data={}, files=files).status_code == 422


def test_batches_of_cvs_may_be_larger_than_one_upload(client):
    cvs = [("cvs", (f"{i}.txt", b"Python " * 120_000, "text/plain")) for i in range(8)]  # about 6.7 MB in all
    assert client.post("/screen", data={"step": "cvs", "must": "Python"}, files=cvs).status_code == 200
    assert client.post("/check", files={"file": ("a.txt", b"x" * 6_000_000, "text/plain")}).status_code == 413


def test_the_companies_menu_links_to_the_screener(client):
    assert 'href="/screen"' in client.get("/companies").text
    assert 'href="/companies">For companies' in client.get("/").text  # one step from any student page
