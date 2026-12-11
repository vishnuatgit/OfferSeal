import pytest

from eval.fixtures import fixture_dirs, run_fixture
from offerseal import engine
from offerseal.checks.proof import _date_found, _pay_found
from offerseal.proof.company import StaticCompanyFiles
from offerseal.report import Contact, Document, Status
from offerseal.text import fold


@pytest.mark.parametrize("folder", fixture_dirs(), ids=lambda p: p.name)
def test_fixture(folder):
    r = run_fixture(folder)
    assert r.ok, f"{r.case}: expected {r.expected}, got { {k: r.got.get(k) for k in r.expected} }, fetches {r.fetches}"


def test_there_are_enough_fixtures():
    assert len(fixture_dirs()) >= 12


@pytest.mark.parametrize(
    "text",
    ["11 January 2027", "11th Jan 2027", "January 11, 2027", "11/01/2027", "2027-01-11", "11-01-2027", "11 jan. 2027"],
)
def test_date_formats(text):
    assert _date_found("2027-01-11", fold(f"Start: {text}."))


def test_pay_formats():
    assert _pay_found("INR 25,000 per month", "stipend of rs. 25,000 per month")
    assert _pay_found("INR 6,00,000 per annum", "ctc of inr 600000")
    assert not _pay_found("INR 25,000 per month", "stipend of inr 52,000 per month")


def test_demo_letters(demo):
    files = StaticCompanyFiles({demo.domain: demo.file})
    good = engine.run(Document(text=demo.letter(), code=demo.code), files)
    assert good.proof.kind == "signed" and good.warnings.kind == "none"
    assert good.by_id("claims_match").status == Status.PASSED
    edited = engine.run(Document(text=demo.letter(edited=True), code=demo.code), files)
    assert edited.proof.kind == "mismatch"  # never a green "Signed by" on a letter changed after signing
    assert edited.by_id("claims_match").status == Status.WARNING
    only_code = engine.run(Document(code=demo.code), files)
    assert only_code.by_id("claims_match").status == Status.NOT_APPLICABLE


@pytest.mark.parametrize(
    "contact,listed",
    [
        (Contact(kind="phone", value="+91 90000 00000", channel="whatsapp"), True),
        (Contact(kind="phone", value="9000000000"), True),
        (Contact(kind="phone", value="+91 90000 00077", channel="whatsapp"), False),
        (Contact(kind="email", value="careers@demo.offerseal.test"), True),
        (Contact(kind="email", value="demo.labs.hr@gmail.com"), False),
        (Contact(kind="agency", value="Example Staffing (fictional)"), True),
        (Contact(kind="agency", value="Quick Jobs Consultancy"), False),
    ],
)
def test_recruiter_contacts(demo, contact, listed):
    files = StaticCompanyFiles({demo.domain: demo.file})
    result = engine.run(Document(company_domain=demo.domain, contacts=[contact]), files).by_id("official_channels")
    assert result.status == (Status.PASSED if listed else Status.WARNING)


def test_company_without_a_file_is_not_a_warning():
    result = engine.run(Document(company_domain="nofile.example", text="hi"), StaticCompanyFiles({}))
    assert result.by_id("official_channels").status == Status.NOT_APPLICABLE
