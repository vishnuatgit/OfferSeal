"""The nine phase-two checks: each fires on what it should and stays quiet on genuine letters."""

from __future__ import annotations

import json
import string
import time
from datetime import UTC, datetime, timedelta

import pytest
from stdnum.in_ import gstin

from eval.fixtures import seed_dirs, seed_report
from hireproof import engine
from hireproof.lookups import AgeResult, OnlineLookups, SiteResult
from hireproof.online import FetchError
from hireproof.report import Document, EmailInfo, PdfInfo, Severity, Status

NEW = {
    "brand_impersonation",
    "lookalike_domain",
    "company_ids",
    "government_claim",
    "missing_identity",
    "pdf_metadata",
    "email_auth",
    "domain_age",
    "website",
}


def check(cid: str, text: str = "", lookups=None, **doc):
    return engine.run(Document(text=text, **doc), lookups=lookups).by_id(cid)


def notes(c) -> str:
    return " ".join([*(e.note or "" for e in c.evidence), *c.notes, c.reason or ""])


def valid_gstin(prefix: str) -> str:
    return next(prefix + c for c in string.digits + string.ascii_uppercase if gstin.is_valid(prefix + c))


# ---- brand_impersonation ------------------------------------------------------------------------


def test_big_name_from_gmail_is_serious():
    c = check(
        "brand_impersonation",
        "Congratulations! You have been selected for the role of Data Analyst at Wipro. "
        "Reply to hr.wipro.india@gmail.com to accept.",
    )
    assert c.status == Status.WARNING and c.severity == Severity.SERIOUS and "wipro.com" in notes(c)


def test_big_name_from_its_own_domain_passes():
    c = check("brand_impersonation", "You have been selected for the role at Wipro. Reply to careers@wipro.com.")
    assert c.status == Status.PASSED


def test_same_name_other_ending_is_only_a_caution():
    c = check("brand_impersonation", "You have been selected for the role at Wipro. Reply to careers@wipro.in.")
    assert c.status == Status.WARNING and c.severity == Severity.CAUTION


@pytest.mark.parametrize(
    "text",
    [
        "We are pleased to offer you the role at Cobalt Labs. Interviews are on Google Meet and Microsoft Teams. "
        "Write to talent@cobalt.example.",
        "You will be deployed at our client Accenture. Contact hr@staffco.example for joining.",
        "Our team uses Amazon Web Services. Send your documents to hr@cobalt.example before joining.",
    ],
)
def test_products_and_clients_are_not_the_employer(text):
    assert check("brand_impersonation", text).status == Status.NOT_APPLICABLE


# ---- lookalike_domain ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "hint"),
    [
        ("Register at https://wipro-careers.in/apply today.", "wipro"),
        ("Write to hr@capgemlni.com with your documents.", "capgemini.com"),
        ("Apply on https://amazonhiring.com/form now.", "amazon"),
        ("Fill the form at https://wipro.com.jobs-portal.in/offer.", "jobs-portal.in"),
        ("Send your CV to hr@deloite.com.", "deloitte.com"),
    ],
)
def test_lookalikes_are_serious(text, hint):
    c = check("lookalike_domain", text)
    assert c.status == Status.WARNING and c.severity == Severity.SERIOUS and hint in notes(c)


def test_a_companys_own_services_are_not_lookalikes():
    c = check(
        "lookalike_domain", "Download it from https://s3.amazonaws.com/x.pdf or https://lh3.googleusercontent.com/a."
    )
    assert c.status == Status.PASSED


def test_the_website_typed_in_is_checked_too():
    c = check("lookalike_domain", company_domain="techmahindra-hr.com")
    assert c.status == Status.WARNING


# ---- company_ids --------------------------------------------------------------------------------


def test_valid_ids_pass_with_what_they_say():
    c = check("company_ids", f"CIN: U72900KA2019PTC123456\nGSTIN: {valid_gstin('29AABCN1234F1Z')}\nBengaluru - 560001")
    assert c.status == Status.PASSED and "Karnataka" in notes(c) and "private company" in notes(c)


def test_wrong_gstin_check_digit_is_serious():
    good = valid_gstin("29AABCN1234F1Z")
    bad = good[:-1] + ("A" if good[-1] != "A" else "B")
    c = check("company_ids", f"GSTIN: {bad}")
    assert c.status == Status.WARNING and c.severity == Severity.SERIOUS and "check digit" in notes(c)


def test_gstin_state_and_pan_mismatches_are_cautions():
    text = f"GSTIN: {valid_gstin('27AABCN1234F1Z')}\nPAN: AABCN9999F\nOffice: 4th Floor, MG Road, Bengaluru - 560001"
    c = check("company_ids", text)
    assert c.severity == Severity.CAUTION and "Maharashtra" in notes(c) and "AABCN1234F" in notes(c)


def test_new_or_impossible_cin_years_are_cautions():
    year = datetime.now().year
    assert check("company_ids", f"CIN: U72900KA{year}PTC123456").severity == Severity.CAUTION
    assert "can't be right" in notes(check("company_ids", f"CIN: U72900KA{year + 3}PTC123456"))
    assert "CIN format" in notes(check("company_ids", "CIN: U72900KA2019PTC12"))


def test_no_ids_is_not_applicable():
    assert check("company_ids", "Welcome to the team.").status == Status.NOT_APPLICABLE


# ---- government_claim ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "You are selected for the PM Internship Scheme. Pay Rs. 500 to confirm.",
        "This internship is run under the Ministry of Electronics and IT.",
        "Sarkari naukri: government jobs for freshers, apply today.",
    ],
)
def test_government_claims_are_cautions(text):
    c = check("government_claim", text)
    assert c.status == Status.WARNING and c.severity == Severity.CAUTION


def test_advice_pointing_to_the_real_portal_is_not_a_claim():
    text = "Apply for AICTE internships only through https://internship.aicte-india.org."
    assert check("government_claim", text).status == Status.PASSED


# ---- missing_identity ---------------------------------------------------------------------------


def test_formal_letter_with_no_company_details():
    c = check("missing_identity", "Dear Ravi, we are pleased to offer you the post of Data Entry Operator.")
    assert c.status == Status.WARNING and c.severity == Severity.CAUTION


def test_any_address_website_or_number_is_enough():
    base = "Dear Ravi, we are pleased to offer you the post of Analyst. "
    for extra in ("Plot 12, Sector 5, Noida", "Visit https://cobalt.example", "Write to hr@cobalt.example", "CIN: x"):
        assert check("missing_identity", base + extra).status == Status.PASSED, extra
    assert check("missing_identity", "hi, job available, reply fast").status == Status.NOT_APPLICABLE


# ---- pdf_metadata (never a warning) -------------------------------------------------------------


def test_pdf_details_are_information_only():
    made = datetime(2026, 12, 1, 10, tzinfo=UTC)
    pdf = PdfInfo(producer="Canva", creator="Canva", created=made, modified=made + timedelta(days=3))
    c = check("pdf_metadata", "Offer letter", pdf=pdf)
    assert c.status == Status.PASSED and "online design tool" in notes(c) and "3 days after" in notes(c)
    assert check("pdf_metadata", "Offer letter").status == Status.NOT_APPLICABLE


# ---- email_auth ---------------------------------------------------------------------------------


def mail(**kw) -> EmailInfo:
    return EmailInfo(**({"sender": "hr@cobalt.example", "auth_results": "mx; spf=pass; dkim=pass; dmarc=pass"} | kw))


def test_email_auth_results():
    assert check("email_auth", "x", email=mail()).status == Status.PASSED
    failed = check("email_auth", "x", email=mail(auth_results="mx; spf=fail; dkim=none; dmarc=fail"))
    assert failed.severity == Severity.CAUTION and "DMARC failed" in notes(failed)
    replies = check("email_auth", "x", email=mail(reply_to="joining.desk@gmail.com"))
    assert replies.status == Status.WARNING and "replies go to another domain" in notes(replies)
    assert check("email_auth", "x", email=mail(auth_results=None)).status == Status.UNVERIFIED
    assert check("email_auth", "x").status == Status.NOT_APPLICABLE


# ---- domain_age and website, with lookups that never touch the network ------------------------


class Fake:
    def __init__(self, days: dict[str, int | None] | None = None, site: SiteResult | None = None, delay: float = 0):
        self.days, self.site, self.delay, self.asked = days or {}, site, delay, []

    def domain_age(self, domain):
        self.asked.append(domain)
        time.sleep(self.delay)
        days = self.days.get(domain)
        if days is None:
            return AgeResult(domain, error="the registry has no record of it")
        return AgeResult(domain, created=datetime.now(UTC) - timedelta(days=days))

    def website(self, domain):
        return self.site or SiteResult(domain, loaded=True, found=("careers",))


OFFER = "Selected! Write to hr@cobalt-hiring.example and see https://cobalt-hiring.example/join for joining."


@pytest.mark.parametrize(("days", "severity"), [(5, Severity.SERIOUS), (90, Severity.CAUTION)])
def test_new_domains_are_flagged(days, severity):
    c = check("domain_age", OFFER, lookups=Fake({"cobalt-hiring.example": days}))
    assert c.status == Status.WARNING and c.severity == severity and "registered" in notes(c)


def test_old_domains_pass_and_unknown_ones_are_unverified():
    assert check("domain_age", OFFER, lookups=Fake({"cobalt-hiring.example": 4000})).status == Status.PASSED
    assert check("domain_age", OFFER, lookups=Fake({})).status == Status.UNVERIFIED
    assert check("domain_age", OFFER).reason == "Online checks are off."


def test_free_mail_and_big_employers_are_not_looked_up():
    fake = Fake({})
    check("domain_age", "Write to x@gmail.com or careers@wipro.com, or hr@new-co.example.", lookups=fake)
    assert fake.asked == ["new-co.example"]


def test_slow_lookups_never_hold_up_the_report(monkeypatch):
    monkeypatch.setattr(engine, "LOOKUP_SECONDS", 0.2)
    started = time.monotonic()
    c = check("domain_age", OFFER, lookups=Fake({"cobalt-hiring.example": 5}, delay=2))
    assert time.monotonic() - started < 1.5 and c.status == Status.UNVERIFIED and "too long" in c.reason


def test_website_results():
    site = SiteResult("cobalt-hiring.example", loaded=True)
    assert check("website", OFFER, lookups=Fake(site=site)).severity == Severity.CAUTION
    assert check("website", OFFER, lookups=Fake()).status == Status.PASSED
    down = SiteResult("cobalt-hiring.example", error="could not connect")
    assert check("website", OFFER, lookups=Fake(site=down)).status == Status.UNVERIFIED


# ---- the real lookups, with a fake fetcher ------------------------------------------------------


class Fetcher:
    def __init__(self, pages: dict[str, bytes | int]):
        self.pages, self.urls = pages, []

    def get(self, url):
        self.urls.append(url)
        page = self.pages.get(url, 404)
        if isinstance(page, int):
            raise FetchError(f"the server answered HTTP {page}", status=page)
        return page


BOOT = json.dumps({"services": [[["example"], ["https://rdap.example.net/"]]]}).encode()


def test_rdap_lookup_reads_the_registration_date():
    rdap = json.dumps({"events": [{"eventAction": "registration", "eventDate": "2026-11-30T10:00:00Z"}]}).encode()
    f = Fetcher({"https://data.iana.org/rdap/dns.json": BOOT, "https://rdap.example.net/domain/new.example": rdap})
    live = OnlineLookups(f, f, min_gap=0)
    assert live.domain_age("new.example").created == datetime(2026, 11, 30, 10, tzinfo=UTC)
    assert live.domain_age("gone.example").error == "the registry has no record of it"
    assert "no public lookup" in live.domain_age("x.zz").error
    live.domain_age("new.example")
    assert f.urls.count("https://data.iana.org/rdap/dns.json") == 1  # cached


def test_website_lookup_reads_two_pages_at_most():
    f = Fetcher({"https://a.example/": b"<a href=/jobs>Jobs</a>", "https://b.example/": b"<p>hi</p>"})
    live = OnlineLookups(f, f, min_gap=0)
    assert live.website("a.example").found == ("jobs",)
    assert live.website("b.example") == SiteResult("b.example", loaded=True)
    assert live.website("c.example").error.startswith("the server answered")
    assert f.urls.count("https://b.example/careers") == 1


# ---- genuine samples stay quiet ------------------------------------------------------------------


@pytest.mark.parametrize("folder", [d for d in seed_dirs() if "genuine" in d.name], ids=lambda p: p.name)
def test_no_new_check_fires_on_a_genuine_sample(folder):
    fired = {c.id for c in seed_report(folder).checks if c.status == Status.WARNING}
    allowed = {"company_ids"} if folder.name == "seed-genuine-019" else set()  # a very new company: expected caution
    assert not (fired & NEW) - allowed


def test_the_sender_of_an_email_file_counts_as_company_identity():
    """An offer uploaded as .eml: the From address is a contact, not text, but still says who the company is."""
    from hireproof.report import Contact

    text = "Offer letter. We are happy to offer you the role of Analyst. Reply to accept."
    alone = engine.run(Document(text=text)).by_id("missing_identity")
    sent = engine.run(
        Document(text=text, contacts=[Contact(kind="email", value="talent@bluecrate.example", channel="email")])
    ).by_id("missing_identity")
    free = engine.run(
        Document(text=text, contacts=[Contact(kind="email", value="hr.desk@gmail.com", channel="email")])
    ).by_id("missing_identity")
    assert alone.status == Status.WARNING and sent.status == Status.PASSED and free.status == Status.WARNING
