"""What a visitor sees first: the extra help on the home page, sharing a result, and a company's badge."""

import html
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from offerseal.proof import keys
from offerseal.web.app import create_app

SCAM = "You are selected. Pay a registration fee of Rs 1,499 to fictional.secretword@ybl within 24 hours."


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(), base_url="https://offerseal.example")


def block(page: str, element_id: str) -> str:
    return html.unescape(re.search(rf'id="{element_id}"[^>]*>(.*?)</(?:code|pre)>', page, re.S).group(1))


def test_home_shows_the_extra_help_and_every_link_works(client):
    page = client.get("/").text
    section = page.split('id="more-help"')[1].split("</section>")[0]
    links = re.findall(r'href="(/[^"#]*)', section)
    assert {"/learn", "/ats", "/hi", "/college", "/demo"} == set(links)
    assert all(client.get(link).status_code == 200 for link in links)
    assert 'id="paid"' in client.get("/learn").text
    assert re.search(r"<button[^>]*data-install hidden>", section)  # shown only where the browser can install it


def test_a_shared_result_never_carries_the_offers_words(client):
    page = client.post("/check", data={"text": SCAM}).text
    summary = block(page, "share-summary")
    assert "Fees or deposits" in summary or "Money" in summary
    assert "Not a verdict" in summary and summary.splitlines()[-1] == "Check an offer, free: https://offerseal.example/"
    assert "secretword" not in summary and "1,499" not in summary
    assert re.search(r'data-share-result="share-summary" hidden', page)


@pytest.mark.parametrize("promise", [True, False])
def test_a_company_gets_a_badge_that_only_invites_a_check(client, promise):
    public = json.dumps(keys.jwk_entry(keys.new_key(), "2026-12"), default=str)
    form = {"name": "Example Labs", "domain": "example.com", "key": public, "action": "preview"}
    if promise:
        form["never_charges"] = "on"
    page = client.post("/companies", data=form).text
    badge, line = block(page, "badge-html"), block(page, "badge-line")
    assert badge.startswith('<a href="https://offerseal.example/v"') and badge.endswith("</a>")
    assert "src=" not in badge and "<script" not in badge and "url(" not in badge  # loads nothing, tracks nobody
    assert "Check our offer letters" in badge and "verified" not in badge.lower()
    sealed = "This letter is sealed. To check that we sent it and that nothing was changed, scan its QR code or open "
    sealed += "https://offerseal.example/v."
    assert line == sealed + (" We never ask candidates for money." if promise else "")


def test_install_line_and_readme_links_go_to_places_that_exist(client):
    """`offerseal` isn't on PyPI yet, and a stranger could take the name: send nobody there until it is ours.
    PyPI will show the same README, where a link such as docs/api.md, or a picture beside it, would be broken."""
    page = client.get("/companies").text
    assert "git+https://github.com/vishnuatgit/OfferSeal" in page
    assert not re.search(r"pipx? install offerseal", page)
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)\s]+)\)", readme) + re.findall(r'(?:src|href)="([^"]+)"', readme)
    assert links and [link for link in links if not link.startswith(("https://", "#", "mailto:"))] == []
