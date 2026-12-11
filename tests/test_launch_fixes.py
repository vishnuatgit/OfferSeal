"""Fixes before launch: a sealed PDF, stricter claim matching, codes that sign too little."""

import io

import pytest
from pypdf import PdfReader, PdfWriter

from offerseal import engine, extract
from offerseal.proof import jws, stamp
from offerseal.proof.company import StaticCompanyFiles
from offerseal.report import Document, Status
from offerseal.text import fold, has_words
from offerseal.web.demo import CLAIMS, KID

LETTER_LINES = [
    "OfferSeal Demo Labs (fictional) - a made-up company for tests",
    "Dear Ananya Rao,",
    "We are pleased to offer you the role of Software Engineering Intern,",
    "starting on 11 January 2027, with a monthly stipend of Rs 25,000.",
]


def text_pdf(lines=LETTER_LINES) -> bytes:
    """A one-page PDF with real text, built by hand so the test needs nothing else."""
    body = "BT /F1 12 Tf 60 780 Td 16 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> "
        b"/Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(body) + body.encode("latin-1") + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.7\n")
    offsets = []
    for n, obj in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % n + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    out.write(b"".join(b"%010d 00000 n \n" % o for o in offsets))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


def seal(demo, original: bytes, **claims) -> tuple[str, bytes]:
    fields = {"iss": demo.domain, **CLAIMS, "pdf_sha256": stamp.fingerprint(original), "pdf_bytes": len(original)}
    code = jws.sign({**fields, **claims}, demo.key, KID)
    link = f"https://offerseal.example/v#{code}"
    return link, stamp.stamp(original, link)


def check_file(demo, data: bytes):
    doc = extract.to_document(extract.extract(data, "letter.pdf"))
    report = engine.run(doc, StaticCompanyFiles({demo.domain: demo.file}))
    return report, {c.id: c for c in report.checks}


# ---- a sealed PDF ---------------------------------------------------------------------------------------------


def test_stamping_keeps_the_original_bytes_and_repeats_exactly(demo):
    original = text_pdf()
    link, sealed = seal(demo, original)
    assert sealed.startswith(original) and len(sealed) > len(original)
    assert stamp.stamp(original, link) == sealed
    assert "Ananya Rao" in PdfReader(io.BytesIO(sealed)).pages[0].extract_text()


def test_the_exact_sealed_pdf_passes(demo):
    original = text_pdf()
    _, sealed = seal(demo, original)
    report, checks = check_file(demo, sealed)
    assert report.proof.kind == "signed"
    assert checks["claims_match"].status == Status.PASSED
    assert checks["sealed_file"].status == Status.PASSED
    assert "exactly what the company sealed" in checks["sealed_file"].notes[0]


def test_an_edit_saved_on_top_of_the_sealed_pdf_is_not_the_sealed_file(demo):
    original = text_pdf()
    _, sealed = seal(demo, original)
    writer = PdfWriter(io.BytesIO(sealed), incremental=True)  # an editor saving its change after the original
    writer.add_metadata({"/Subject": "changed"})
    out = io.BytesIO()
    writer.write(out)
    edited = out.getvalue()
    assert edited.startswith(sealed)
    _, checks = check_file(demo, edited)
    assert checks["sealed_file"].status == Status.UNVERIFIED
    assert "isn't byte for byte" in checks["sealed_file"].reason


def test_a_copy_of_the_qr_on_another_pdf_is_not_the_sealed_file(demo):
    _, sealed = seal(demo, text_pdf())
    other = text_pdf([*LETTER_LINES, "Pay a refundable deposit of Rs 2,000 before joining."])
    link = extract.extract(sealed, "a.pdf").links[0]  # the QR read off the real sealed letter
    _, checks = check_file(demo, stamp.stamp(other, link))
    assert checks["sealed_file"].status == Status.UNVERIFIED


def test_text_or_a_photo_of_a_sealed_letter_asks_for_the_pdf(demo):
    link, _ = seal(demo, text_pdf())
    report = engine.run(
        Document(text="\n".join(LETTER_LINES), code=link, source="code"),
        StaticCompanyFiles({demo.domain: demo.file}),
    )
    check = {c.id: c for c in report.checks}["sealed_file"]
    assert check.status == Status.UNVERIFIED and "Upload that PDF itself" in check.reason


def test_a_code_without_a_file_fingerprint_skips_the_file_check(demo):
    report = engine.run(
        Document(text=demo.letter(), code=demo.code, source="code"), StaticCompanyFiles({demo.domain: demo.file})
    )
    assert {c.id: c for c in report.checks}["sealed_file"].status == Status.NOT_APPLICABLE


@pytest.mark.parametrize(
    "claims",
    [
        {"pdf_sha256": "x" * 43},  # without its size
        {"pdf_sha256": "short", "pdf_bytes": 10},
        {"pdf_sha256": "x" * 43, "pdf_bytes": "10"},
        {"pdf_sha256": "x" * 43, "pdf_bytes": True},
    ],
)
def test_a_bad_file_fingerprint_is_refused(demo, claims):
    with pytest.raises(jws.CodeError):
        jws.parse(jws.sign({"iss": demo.domain, **CLAIMS, **claims}, demo.key, KID))


def test_a_page_with_a_huge_drawing_is_not_stamped(monkeypatch):
    monkeypatch.setattr(extract, "MAX_PAGE_STREAM", 10)
    with pytest.raises(stamp.StampError, match="too many drawing instructions"):
        stamp.stamp(text_pdf(), "https://offerseal.example/v#x")


# ---- claim matching ------------------------------------------------------------------------------------------


def test_claims_match_whole_words_after_unicode_folding():
    letter = fold("Dear Ravina Kumar, welcome to the café team")
    assert not has_words("Ravi", letter)
    assert has_words("Ravina Kumar", letter)
    assert has_words("CAFE\u0301", letter)  # a decomposed accent is the same as the composed one
    assert not has_words("cafe", letter)
    assert has_words("café", fold("café"))  # but composed and decomposed é are the same
    assert has_words("Ｒａｖｉｎａ", letter)  # full-width letters fold to plain ones


def test_a_name_inside_a_longer_name_is_not_a_match(demo):
    code = jws.sign({"iss": demo.domain, **CLAIMS, "name": "Ananya R"}, demo.key, KID)
    letter = demo.letter().replace("Ananya Rao", "Ananya Rani")
    report = engine.run(Document(text=letter, code=code, source="code"), StaticCompanyFiles({demo.domain: demo.file}))
    match = {c.id: c for c in report.checks}["claims_match"]
    assert match.status == Status.WARNING and "Name: Ananya R" in match.evidence[0].quote


@pytest.mark.parametrize("claims", [{}, {"name": "Ananya Rao"}, {"role": "Intern", "pay": "Rs 25,000"}])
def test_a_code_that_signs_too_little_gets_a_caution(demo, claims):
    code = jws.sign({"iss": demo.domain, "jti": "X1", "iat": CLAIMS["iat"], "doc": "offer", **claims}, demo.key, KID)
    report = engine.run(
        Document(text=demo.letter(), code=code, source="code"), StaticCompanyFiles({demo.domain: demo.file})
    )
    match = {c.id: c for c in report.checks}["claims_match"]
    assert report.proof.kind == "signed"
    assert match.status == Status.WARNING and match.severity == "caution"
    assert "too little" in match.why


# ---- withdrawing one letter ------------------------------------------------------------------------------------


def test_a_withdrawn_letter_says_so(demo):
    file = demo.file.model_copy(update={"withdrawn_letters": [CLAIMS["jti"]]})
    report = engine.run(
        Document(text=demo.letter(), code=demo.code, source="code"), StaticCompanyFiles({demo.domain: file})
    )
    assert report.proof.kind == "mismatch" and report.proof.text == f"Withdrawn by {demo.domain}"
    sig = report.by_id("signature")
    assert sig.status == Status.WARNING and "withdrawn this letter" in sig.why and CLAIMS["jti"] in sig.reason
    assert any("withdrawn this letter" in s for s in report.next_steps)
    other = engine.run(
        Document(text=demo.letter(), code=demo.code, source="code"), StaticCompanyFiles({demo.domain: demo.file})
    )
    assert other.proof.kind == "signed"


def test_the_company_form_adds_withdrawn_letters(demo):
    from offerseal.proof import builder, keys

    form = {
        "name": "Example Ltd",
        "domain": "a.example",
        "key": keys.public_x(demo.key),
        "withdrawn": "abc123\nabc123\nDEMO-0002",
    }
    assert builder.build(form)["withdrawn_letters"] == ["abc123", "DEMO-0002"]
    assert "withdrawn_letters" not in builder.build({**form, "withdrawn": ""})
    with pytest.raises(builder.BuildError, match="withdrawn letter ID"):
        builder.build({**form, "withdrawn": "not a valid id!"})


def test_a_hiring_file_with_too_many_withdrawn_letters_is_refused(demo):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        demo.file.model_validate({**demo.file.model_dump(by_alias=True), "withdrawn_letters": ["x"] * 1001})


# ---- OCR never writes the image to disk -------------------------------------------------------------------------


def test_ocr_sends_the_image_through_a_pipe(monkeypatch):
    import subprocess

    from PIL import Image

    calls = []

    def fake_run(args, **kw):
        calls.append((args, kw))
        return subprocess.CompletedProcess(args, 0, stdout=b"Pay the registration fee of Rs 1850 today " * 3)

    monkeypatch.setattr(extract, "tesseract_cmd", lambda: "tesseract")
    monkeypatch.setattr(subprocess, "run", fake_run)
    text = extract._ocr(Image.new("L", (400, 100), 255), 10)
    args, kw = calls[0]
    assert args[:3] == ["tesseract", "stdin", "stdout"] and kw["input"].startswith(b"\x89PNG")
    assert "registration fee" in text and "shell" not in kw


def test_ocr_failures_say_so(monkeypatch):
    import subprocess

    from PIL import Image

    monkeypatch.setattr(extract, "tesseract_cmd", lambda: "tesseract")
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 1, stdout=b""))
    with pytest.raises(extract.OcrUnavailable):
        extract._ocr(Image.new("L", (400, 100), 255), 10)

    def too_slow(args, **kw):
        raise subprocess.TimeoutExpired(args, 1)

    monkeypatch.setattr(subprocess, "run", too_slow)
    with pytest.raises(extract.OcrUnavailable):
        extract._ocr(Image.new("L", (400, 100), 255), 10)


@pytest.mark.skipif(extract.tesseract_cmd() is None, reason="Tesseract is not installed here")
def test_real_ocr_leaves_the_temp_folder_empty(tmp_path, monkeypatch):
    from PIL import Image, ImageDraw

    for name in ("TMP", "TEMP", "TMPDIR"):
        monkeypatch.setenv(name, str(tmp_path))
    img = Image.new("L", (900, 160), 255)
    ImageDraw.Draw(img).text((20, 60), "Pay the registration fee today", fill=0)
    extract._ocr(img.resize((1800, 320)), 20)
    assert list(tmp_path.iterdir()) == []


# ---- what the AI is sent matches what the form says ------------------------------------------------------------


def test_the_ai_never_gets_the_cvs_owner_name(monkeypatch):
    import json

    from offerseal import ats, rewrite

    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    monkeypatch.setattr(rewrite, "_used", 0)
    cv = (
        "Priya Raman (synthetic example)\npriya.r@mail.example | +91 90000 00012\nB.Tech CSE, 2026\n"
        "Skills: Python, SQL\nProjects:\nResponsible for a library website that Priya built with Raman's club\n"
        "Worked on a sales dashboard for the Priya Raman fan page\n"
    )
    report = ats.scan(cv, "Junior Data Analyst\nMust have: SQL, Python\nYou will build dashboards.")
    assert report.facts["owner"] == "Priya Raman"
    sent = {}

    def post(body, key, timeout):
        sent["body"] = body
        from tests.test_ats import answer

        return answer([])

    rewrite.rewrite(report.rewrite, report.facts, post=post)
    user = sent["body"]["messages"][1]["content"]
    assert "Priya" not in user and "Raman" not in user and "[name]" in user
    assert "owner" not in json.loads(user)["cv_facts"]


def test_the_consent_text_names_everything_sent(client, monkeypatch):
    from offerseal import rewrite

    monkeypatch.setenv(rewrite.KEY_ENV, "test-key-not-real")
    page = client.get("/ats").text
    for part in (
        "up to 5 lines of your CV",
        "project lines",
        "skills and degree",
        "job's title, duties and skills",
        "Your name",
    ):
        assert part in page
    assert "Never your name" not in page


def test_the_scope_doc_lists_exactly_the_checks_that_run():
    import pathlib
    import re

    from offerseal.checks import REGISTRY

    doc = pathlib.Path(__file__).parents[1].joinpath("docs", "scope.md").read_text(encoding="utf-8")
    built = set(re.findall(r"^\| `(\w+)` \|.*\| v0\.1 \|$", doc, re.M))
    assert built == set(REGISTRY)
    assert f"the {len(REGISTRY)} built in v0.1" in doc


def test_the_cv_page_explains_the_match(client):
    from offerseal import ats
    from tests.test_ats import GOOD, JD

    report = ats.scan(GOOD, JD)
    got, possible = report.points
    assert report.match == round(100 * got / possible)
    page = client.post("/ats", data={"jd": JD, "cv_text": GOOD}).text
    assert "How it&#39;s worked out" in page or "How it's worked out" in page
    assert f"Your CV has {got} of {possible}" in page


# ---- CV files: PDF and Word end to end, and the layout checks -------------------------------------------------


def word_cv(paras, header="", tables=0, boxes=0) -> bytes:
    import zipfile

    def p(text):
        return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"

    body = "".join(p(t) for t in paras)
    body += "".join("<w:tbl><w:tr><w:tc>" + p("cell") + "</w:tc></w:tr></w:tbl>" for _ in range(tables))
    body += "".join("<w:r><w:txbxContent>" + p("box") + "</w:txbxContent></w:r>" for _ in range(boxes))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", f"<w:document><w:body>{body}</w:body></w:document>")
        if header:
            z.writestr("word/header1.xml", f"<w:hdr>{p(header)}</w:hdr>")
    return out.getvalue()


CV_LINES = [
    "Meera K (synthetic example)",
    "B.Sc Statistics, 2026, CGPA: 8.1/10",
    "Skills: SQL, Python, Pandas, Power BI, Excel",
    "Projects",
    "Built a sales dashboard in Power BI for 3 college fest teams",
    "Cleaned 2,000 rows of survey data with Pandas and SQL",
]


def test_a_word_cv_is_checked_end_to_end(client):
    from tests.test_ats import JD

    data = word_cv(CV_LINES, header="meera.k@mail.example | +91 90000 00011", tables=2, boxes=1)
    files = {"cv": ("cv.docx", data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
    page = client.post("/ats", data={"jd": JD}, files=files).text
    assert "Move your email and phone out of the header" in page
    assert "2 tables, 1 text box" in page and "Write it as plain lines" in page
    assert "Built a sales dashboard" in page.split('name="cv_text"')[1]  # the text came through


def test_a_word_cv_with_contact_in_the_text_is_fine():
    from offerseal import ats

    lay = ats.layout(word_cv(["meera.k@mail.example", *CV_LINES], header="Page 1"), "docx")
    assert lay.contact_only_in_header is False and lay.tables == 0 and lay.text_boxes == 0


def positioned_pdf(runs, fonts=("Helvetica",)) -> bytes:
    """A one-page PDF with text runs at (x, y), each in font F1, F2..."""
    ops = []
    for i, (x, y, text) in enumerate(runs):
        ops.append(f"BT /F{1 + i % len(fonts)} 10 Tf {x} {y} Td ({text}) Tj ET")
    body = " ".join(ops)
    font_dict = " ".join(f"/F{n} {5 + n} 0 R" for n in range(1, len(fonts) + 1))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << {font_dict} >> >> "
        "/Contents 4 0 R >>".encode(),
        b"<< /Length %d >>\nstream\n" % len(body) + body.encode("latin-1") + b"\nendstream",
        b"<< >>",
        *[f"<< /Type /Font /Subtype /Type1 /BaseFont /{f} >>".encode() for f in fonts],
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.7\n")
    offsets = []
    for n, obj in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % n + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    out.write(b"".join(b"%010d 00000 n \n" % o for o in offsets))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


def test_a_two_column_pdf_is_found():
    from offerseal import ats

    two = [(40, 780 - 20 * i, f"Left column line {i} with words") for i in range(8)]
    two += [(320, 780 - 20 * i, f"Right column line {i} with words") for i in range(8)]
    assert ats.layout(positioned_pdf(two), "pdf").columns is True
    one = [(40, 780 - 20 * i, f"Built a sales dashboard number {i}") for i in range(8)]
    one += [(480, 780 - 20 * i, f"Jun 202{i}") for i in range(8)]  # dates on the right are short
    assert ats.layout(positioned_pdf(one), "pdf").columns is False


def test_fonts_are_counted_by_family():
    from offerseal import ats

    runs = [(40, 780 - 20 * i, f"Line {i} of the CV text") for i in range(6)]
    few = ats.layout(positioned_pdf(runs, ("ABCDEF+Calibri", "Calibri-Bold", "Arial-ItalicMT", "Wingdings")), "pdf")
    assert few.fonts == ["Calibri", "Arial"]
    many = ats.layout(positioned_pdf(runs, ("Calibri", "Arial", "Georgia", "Verdana", "Courier")), "pdf")
    items = {i.name: i for i, _ in ats._layout_items(many)}
    assert items["2 or 3 fonts at most"].ok is False


def test_a_pdf_cv_is_checked_end_to_end(client):
    from tests.test_ats import JD

    runs = [(40, 800 - 18 * i, line) for i, line in enumerate(CV_LINES)]
    files = {"cv": ("cv.pdf", positioned_pdf(runs), "application/pdf")}
    page = client.post("/ats", data={"jd": JD}, files=files).text
    assert "match with the job" in page and "One column" in page
    assert "Built a sales dashboard" in page.split('name="cv_text"')[1]


def test_a_broken_file_has_no_layout_facts():
    from offerseal import ats

    assert ats.layout(b"not a zip", "docx") == ats.Layout()
    assert ats.layout(b"%PDF-1.7 broken", "pdf") == ats.Layout()


# ---- the screener: fair by design --------------------------------------------------------------------------------


def test_requirements_about_a_person_are_left_out():
    from offerseal import screen

    req = screen.requirements_from(
        "SQL\nFemale candidates only\nAge below 25\nPython\nUnmarried", "Hindu preferred\nPower BI\nPhotoshop", ""
    )
    assert "SQL" in req.must and "Python" in req.must and "Power BI" in req.nice
    assert req.left_out == ["Female candidates only", "Age below 25", "Unmarried", "Hindu preferred"]
    assert any("Photoshop" in n for n in req.nice)  # a skill, not a photo
    keep = screen.requirements_from("Single Page Applications\nFair knowledge of Excel\nPhotography", "", "")
    assert keep.left_out == [] and len(keep.must) == 3


def test_the_screener_shows_what_it_left_out(client):
    data = {"step": "cvs", "sample": "1", "must": "SQL\nMale only", "nice": ""}
    page = client.post("/screen", data=data).text
    assert "Left out: &ldquo;Male only&rdquo;" in page


def test_names_towns_and_photos_do_not_change_a_rank():
    from offerseal import screen

    req = screen.requirements_from("SQL\nPython", "Power BI", "")
    body = "B.Sc Statistics, 2026\nSkills: SQL, Python, Power BI\nBuilt a sales dashboard in Power BI\n"
    a = screen.screen_text("Meera K, Pune, Female, 21, Hindu\n" + body, req, "CV 1", None)
    b = screen.screen_text("Arjun S, Patna, Male, 24, Muslim, photo attached\n" + body, req, "CV 2", None)
    assert (a.must_found, a.nice_found) == (b.must_found, b.nice_found)
    assert [f.quote for f in a.must] == [f.quote for f in b.must]
    ranked = screen.rank([b, a])
    assert [r.label for r in ranked] == ["CV 2", "CV 1"]  # a tie keeps the upload order


# ---- AI rewrites may not claim more than the line did ------------------------------------------------------------


@pytest.mark.parametrize(
    ("new", "kept"),
    [
        ("Developed a college library website with friends and seniors.", True),
        ("Developed the College Library website with a team of friends.", True),
        ("Led a team of two to build the college library website.", False),  # a leading role and a number word
        ("Built the college library website for Infosys with friends and seniors.", False),  # a new name
        ("Built the college library website over two months with friends.", False),
        ("Built ML models to predict house prices.", None),  # an abbreviation of words the line had
    ],
)
def test_rewrites_that_claim_more_are_dropped(new, kept):
    from offerseal.rewrite import adds_claims, faithful

    library = "Responsible for making a website for the college library with a team of friends and seniors"
    if kept is None:  # the new-claims filter lets an abbreviation of the line's own words through
        assert not adds_claims("Worked on predicting house prices using machine learning models", new)
    else:
        assert faithful(library, new) is kept


def test_a_summary_with_a_new_employer_is_dropped():
    from offerseal.rewrite import summary_ok

    facts = "Junior Data Analyst\nPython\nSQL\nB.Sc\nBuilt a sales dashboard in Power BI for 3 college fest teams"
    assert summary_ok(
        "B.Sc graduate who built a sales dashboard in Power BI for 3 college fest teams, ready for "
        "a Junior Data Analyst role.",
        facts,
    )
    assert not summary_ok(
        "B.Sc graduate who interned at Deloitte and built a sales dashboard in Power BI for 3 college fest teams.",
        facts,
    )


# ---- OCR tidying and the accuracy floors -------------------------------------------------------------------------


def test_ocr_text_gets_its_rupee_sign_and_sentences_back():
    from offerseal.extract import ocr_tidy

    text = "A one-time kit charge of H2,400 is applicable\nfor your ID card.\nRoom H2 and 2,400 people\nNew line"
    assert ocr_tidy(text) == (
        "A one-time kit charge of ₹2,400 is applicable for your ID card.\nRoom H2 and 2,400 people\nNew line"
    )
    assert ocr_tidy("Fee: %1,49,999 only") == "Fee: ₹1,49,999 only"
    assert ocr_tidy("Model X2,400 units") == "Model X2,400 units"  # inside a word: left alone


def test_the_gate_holds_fixed_floors():
    from eval.run import worse

    base = {"scams": {"total": 10, "caught": 5}, "genuine": {"total": 10, "false_alarms": 5}, "missed_signals": {}}
    m = {
        "failed_fixtures": [],
        "scams": {"total": 10, "caught": 8},
        "genuine": {"total": 10, "false_alarms": 1},
        "missed_signals": {},
    }
    problems = worse(m, base)  # better than a weak baseline, but still below the floors
    assert any("below the floor of 90%" in p for p in problems)
    assert any("above the floor of 5%" in p for p in problems)


def test_hinglish_deadlines_count_as_pressure():
    from offerseal.checks.signs import PRESSURE

    for text in [
        "24 ghante ke andar fee bharo",
        "warna aapki seat cancel ho jayegi",
        "Ye offer sirf aaj tak hai",
        "48 घंटे के अंदर जमा करें",
    ]:
        assert any(p.search(text) for p in PRESSURE), text
    assert not any(p.search("Interview ke baad 2 hafte mein result aayega") for p in PRESSURE)
