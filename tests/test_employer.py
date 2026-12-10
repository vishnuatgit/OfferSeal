"""The company an offer names, its official website, and whether the offer's addresses are on it."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest
from starlette.testclient import TestClient

from offerseal import employer, engine
from offerseal.checks.more import brands_named
from offerseal.lookups import AgeResult, CompanyResult, OnlineLookups, SiteResult, pick_website, short_name
from offerseal.online import FetchError
from offerseal.report import Document
from offerseal.web.app import create_app


def named(text):
    return [n.name for n in employer.names(text, brands_named(text))]


@pytest.mark.parametrize(
    ("text", "first"),
    [
        (
            "We are pleased to offer you the role of Analyst at Acme Softech Private Limited, Pune.",
            "Acme Softech Private Limited",
        ),
        ("You are selected for the role of Data Analyst at Infosys Limited. Pay Rs 999.", "Infosys Limited"),
        ("Offer from Acme Labs Pvt. Ltd. for the role of intern.", "Acme Labs Pvt Ltd."),
        ("Welcome to Zerodha! Your internship starts on 5 Jan.", "Zerodha"),
        ('From: "Cobalt Systems HR" <hr@cobalt.example>\nHello,\nYour offer is attached.', "Cobalt Systems"),
        ("Wipro Talent Team: we are pleased to offer you the position of Project Engineer at Wipro Limited.", "Wipro"),
    ],
)
def test_names_find_the_employer(text, first):
    assert named(text)[0] == first


def test_names_skip_places_greetings_and_scam_chatter():
    assert named("Hi, part time job, earn 5000 daily. WhatsApp me.") == []
    assert named("Welcome to Bengaluru! Dear Candidate, kindly reply.") == []


def test_similarity_and_short_names():
    assert employer.similarity("Infosys Limited", "Infosys limited") == 1.0
    assert employer.similarity("Acme Softech Private Limited", "Acme Softech") == 1.0
    assert employer.similarity("Zerodha", "Zerodha Broking") == 0.8
    assert employer.similarity("Acme", "Infosys") < 0.6
    assert employer.similarity("", "Infosys") == 0.0
    assert short_name("Zerodha Broking Limited") == "Zerodha"
    assert short_name("IT Solutions Pvt Ltd") is None  # nothing distinctive left: never search for that


def test_pick_website_prefers_the_plain_https_home_page():
    assert pick_website(["http://www.infosys.com/jp", "https://www.infosys.com/"]) == "https://www.infosys.com/"
    assert pick_website(["ftp://x.example", "not a url", None]) is None


# ---- the online lookup, with a fake fetcher ----------------------------------------------------


def ddg(heading, entity="company", site=None, kind="A"):
    return json.dumps(
        {
            "Type": kind,
            "Entity": entity,
            "Heading": heading,
            "AbstractText": f"{heading} is a company.",
            "AbstractSource": "Wikipedia",
            "AbstractURL": f"https://en.wikipedia.org/wiki/{heading}",
            "OfficialWebsite": site,
            "Results": [{"Text": "Official site", "FirstURL": site}] if site else [],
        }
    ).encode()


class Fetcher:
    """Answers by the search words, so tests don't depend on how the URL is spelled."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def get(self, url):
        query = parse_qs(urlsplit(url).query)
        word = (query.get("q") or query.get("search") or query.get("entity") or [""])[0]
        self.asked.append(word)
        answer = self.answers.get(word, b"{}")
        if isinstance(answer, Exception):
            raise answer
        return answer


def lookups(answers, **kw):
    f = Fetcher(answers)
    return OnlineLookups(f, f, min_gap=0, **kw), f


def test_company_lookup_reads_the_official_website():
    live, f = lookups({"Zerodha": ddg("Zerodha", site="https://www.zerodha.com/")})
    found = live.company("Zerodha")
    assert (found.label, found.website, found.domain, found.score) == (
        "Zerodha",
        "https://zerodha.com/",
        "zerodha.com",
        1.0,
    )
    assert found.source == "Wikipedia, via DuckDuckGo" and found.source_url.endswith("/Zerodha")
    live.company("zerodha")
    assert f.asked == ["Zerodha"]  # cached, case ignored


def test_company_lookup_retries_once_with_the_short_name():
    live, f = lookups({"Zerodha": ddg("Zerodha", site="https://zerodha.com/")})
    found = live.company("Zerodha Broking Limited")
    assert found.name == "Zerodha Broking Limited" and found.website == "https://zerodha.com/"
    assert f.asked == ["Zerodha Broking Limited", "Zerodha"]


@pytest.mark.parametrize(
    "answer",
    [
        ddg("Pune", entity="location", site="https://pune.gov.in/"),  # a place, not an employer
        ddg("Infosys Prize", site="https://infosys-prize.example/"),  # too far from the name asked
        ddg("Acme", kind="D"),  # a list of meanings, not one answer
        b"{}",
    ],
)
def test_company_lookup_ignores_answers_that_are_not_this_company(answer):
    live, _ = lookups({"Acme": answer})
    assert live.company("Acme").website is None


def test_company_lookup_failures_are_results():
    live, _ = lookups({"Acme": FetchError("the request timed out")})
    assert live.company("Acme").error == "the request timed out"
    live, _ = lookups({"Cobalt": b"not json"})
    assert live.company("Cobalt").error == "the answer could not be read"


def test_wikidata_is_used_only_with_a_contact(monkeypatch):
    monkeypatch.delenv("OFFERSEAL_CONTACT", raising=False)
    assert OnlineLookups(min_gap=0).wikidata_fetcher is None
    monkeypatch.setenv("OFFERSEAL_CONTACT", "ops@cobalt.example")
    assert OnlineLookups(min_gap=0).wikidata_fetcher is not None
    search = {
        "search": [
            {"id": "Q1", "label": "Cobalt Prize", "description": "award given by Cobalt"},
            {"id": "Q2", "label": "Cobalt Systems", "description": "Indian software company"},
        ]
    }
    claims = {
        "claims": {
            "P856": [
                {"rank": "deprecated", "mainsnak": {"datavalue": {"value": "https://old-cobalt.example/"}}},
                {"rank": "normal", "mainsnak": {"datavalue": {"value": "https://www.cobalt.example/"}}},
            ]
        }
    }
    wiki = Fetcher({"Cobalt Systems": json.dumps(search).encode(), "Q2": json.dumps(claims).encode()})
    live = OnlineLookups(Fetcher({}), Fetcher({}), min_gap=0, wikidata_fetcher=wiki)
    found = live.company("Cobalt Systems")
    assert (found.item, found.website, found.source) == ("Q2", "https://cobalt.example/", "Wikidata")
    assert found.source_url == "https://www.wikidata.org/wiki/Q2"


def test_wikidata_skips_weak_or_odd_matches():
    weak = {"search": [{"id": "Q9", "label": "Blue Whale", "description": "software company"}]}
    odd = {"search": [{"id": "bad id", "label": "Cobalt", "description": "software company"}]}
    for answer in (weak, odd):
        live = OnlineLookups(
            Fetcher({}), Fetcher({}), min_gap=0, wikidata_fetcher=Fetcher({"Cobalt": json.dumps(answer).encode()})
        )
        assert live.company("Cobalt").website is None


# ---- the report -------------------------------------------------------------------------------


class Fake:
    def __init__(self, found=None):
        self.found, self.asked = found, []

    def domain_age(self, domain):
        return AgeResult(domain, error="not looked up in tests")

    def website(self, domain):
        return SiteResult(domain, loaded=True, found=("careers",))

    def company(self, name):
        self.asked.append(name)
        return self.found or CompanyResult(name)


def zerodha(name="Zerodha Broking Limited"):
    return CompanyResult(
        name,
        label="Zerodha",
        website="https://zerodha.com/",
        domain="zerodha.com",
        score=0.8,
        source="Wikipedia, via DuckDuckGo",
        source_url="https://en.wikipedia.org/wiki/Zerodha",
    )


OFFER = "You are selected for the role of Analyst at Zerodha Broking Limited. Write to {email} to accept."


@pytest.mark.parametrize(
    ("email", "agrees", "free"),
    [
        ("hr@zerodha.com", "same", []),
        ("hr@careers.zerodha.com", "same", []),
        ("hr@zerodha.in", "similar", []),
        ("hr.zerodha@gmail.com", "differs", ["gmail.com"]),
        ("hr@zerodha-jobs.in", "differs", []),
    ],
)
def test_the_report_compares_the_offer_with_the_official_website(email, agrees, free):
    fake = Fake(zerodha())
    report = engine.run(Document(text=OFFER.format(email=email)), lookups=fake)
    c = report.company
    assert fake.asked == ["Zerodha Broking Limited"]
    assert (c.label, c.domain, c.agrees, c.free_mail, c.confidence) == (
        "Zerodha",
        "zerodha.com",
        agrees,
        free,
        "possible",
    )
    assert any(
        "with Zerodha through contact details on its official website, https://zerodha.com/" in s
        for s in report.next_steps
    )


def test_listed_brands_use_the_checked_list_and_are_not_searched():
    fake = Fake()
    report = engine.run(
        Document(text="Wipro Talent Team: you are selected. Write to hr@wipro-careers.in"), lookups=fake
    )
    assert fake.asked == [] and report.company.source == "OfferSeal's checked list"
    assert report.company.confidence == "listed" and report.company.agrees == "differs"


def test_no_company_or_signed_letters_get_no_card():
    assert engine.run(Document(text="Earn 5000 daily from home, WhatsApp me."), lookups=Fake()).company is None
    assert engine.run(Document(text="")).company is None


def test_offline_reports_still_name_the_company_and_a_search_link():
    c = engine.run(Document(text=OFFER.format(email="hr@zerodha.in"))).company
    assert c.named == "Zerodha Broking Limited" and not c.looked_up and c.website is None
    assert c.search_url == "https://duckduckgo.com/?q=Zerodha+Broking+Limited+official+website"


def test_a_slow_company_search_never_holds_up_the_report(monkeypatch):
    import time

    class Slow(Fake):
        def company(self, name):
            time.sleep(2)
            return zerodha()

    monkeypatch.setattr(engine, "LOOKUP_SECONDS", 0.2)
    c = engine.run(Document(text=OFFER.format(email="hr@zerodha.in")), lookups=Slow()).company
    assert c.looked_up and c.website is None and c.error == "the search took too long"


@pytest.fixture()
def client():
    return lambda found: TestClient(create_app(lookups=Fake(found)))


def card(html):
    start = html.index("company-card")
    return html[start : html.index("</section>", start)]


def test_the_result_page_shows_the_company_card(client):
    html = card(client(zerodha()).post("/check", data={"text": OFFER.format(email="hr.zerodha@gmail.com")}).text)
    assert "Best match" in html and "The offer says" in html and 'href="https://zerodha.com/"' in html
    assert "gmail.com is free email" in html and "a possible match" in html
    assert "duckduckgo.com/?q=Zerodha" in html and 'rel="noopener noreferrer"' in html


def test_the_result_page_when_nothing_is_found(client):
    html = card(client(None).post("/check", data={"text": OFFER.format(email="hr@zerodha.in")}).text)
    assert "couldn't find an official website" in html and "isn't a warning" in html


def test_the_company_card_escapes_what_it_shows(client):
    found = zerodha()
    found = CompanyResult(
        found.name, label="<b>Zerodha</b>", website=found.website, domain=found.domain, score=1.0, source="x"
    )
    html = card(client(found).post("/check", data={"text": OFFER.format(email="hr@zerodha.com")}).text)
    assert "<b>Zerodha</b>" not in html and "&lt;b&gt;Zerodha&lt;/b&gt;" in html
