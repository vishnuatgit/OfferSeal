"""Regression tests for the pre-release security review: each one is an attack that used to stall or mislead."""

import io
import time
import zipfile

import pytest
from starlette.testclient import TestClient

from offerseal import extract
from offerseal.online import FetchError, SafeFetcher, is_public
from offerseal.proof import jws, keys
from offerseal.proof.company import StaticCompanyFiles
from offerseal.proof.verify import verify_code
from offerseal.report import Status
from offerseal.web.app import create_app
from offerseal.web.security import RateLimiter


def docx_with(xml: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", xml)
    return out.getvalue()


def test_a_tiny_word_file_cannot_stall_the_server():
    data = docx_with("<w:t " * 200_000)
    started = time.perf_counter()
    with pytest.raises(extract.ExtractError):
        extract.extract(data, "bomb.docx")
    assert time.perf_counter() - started < 3


def test_html_full_of_unclosed_comments_is_fast():
    started = time.perf_counter()
    text = extract.html_text("<p>Offer</p>" + "<!--" * 60_000)
    assert time.perf_counter() - started < 1 and text.strip() == "Offer"
    assert extract.html_text("<p>a</p><!-- hidden --><p>b</p>").split() == ["a", "b"]


def test_an_email_with_thousands_of_parts_is_refused_at_once():
    parts = b"".join(b"--b\nContent-Type: text/plain\n\nx\n" for _ in range(5000))
    eml = b"From: a@b.example\nContent-Type: multipart/mixed; boundary=b\n\n" + parts + b"--b--\n"
    started = time.perf_counter()
    with pytest.raises(extract.ExtractError, match="too many parts"):
        extract.extract(eml, "x.eml")
    assert time.perf_counter() - started < 1


def test_a_pdf_page_full_of_drawing_instructions_is_skipped(monkeypatch):
    class Contents:
        def get_data(self):
            return b"0 0 m " * 400_000

    class Page:
        def get_contents(self):
            return Contents()

        def extract_text(self):
            raise AssertionError("a trap page must not be read")

    assert extract.page_text(Page()) == ""


@pytest.mark.parametrize(
    "address",
    ["::127.0.0.1", "2002:7f00:1::", "64:ff9b::7f00:1", "fec0::1", "192.0.0.8", "192.88.99.1", "::ffff:10.0.0.1"],
)
def test_disguised_private_addresses_are_not_public(address):
    assert not is_public(address)


def test_public_addresses_still_are():
    assert is_public("93.184.216.34") and is_public("2606:2800:220:1:248:1893:25c8:1946")


def test_only_the_standard_https_port_is_fetched():
    with pytest.raises(FetchError, match="standard HTTPS port"):
        SafeFetcher().get("https://example.com:8080/.well-known/hiring.json")


def test_ipv4_clients_each_get_their_own_bucket():
    limiter = RateLimiter(1, window=60)
    assert limiter.allow("203.0.113.7") and not limiter.allow("203.0.113.7")
    assert limiter.allow("203.0.113.8") and not limiter.allow("::ffff:203.0.113.8")  # the same address, mapped
    assert RateLimiter.key("not an ip") == "not an ip"


def test_ipv6_clients_share_a_bucket_per_64():
    limiter = RateLimiter(2, window=60)
    assert limiter.allow("2001:db8:1:2::1") and limiter.allow("2001:db8:1:2::ffff")
    assert not limiter.allow("2001:db8:1:2:abcd::9")  # same /64: same bucket
    assert limiter.allow("2001:db8:1:3::1")


def test_too_many_requests_page_has_the_security_headers(monkeypatch):
    monkeypatch.setenv("OFFERSEAL_RATE_LIMIT", "1")
    client = TestClient(create_app(files=StaticCompanyFiles({})))
    client.post("/check", data={"text": "x"})
    slow = client.post("/check", data={"text": "x"})
    assert slow.status_code == 429 and "default-src 'none'" in slow.headers["content-security-policy"]


def _file(key, **extra):
    entry = {"kid": "k1", "kty": "OKP", "crv": "Ed25519", "x": keys.public_x(key)} | extra
    from offerseal.proof.company import HiringFile

    return HiringFile.model_validate(
        {
            "version": "0.1",
            "updated": "2026-12-01",
            "organisation": {"name": "Cobalt (synthetic)"},
            "email_domains": ["cobalt.example"],
            "keys": [entry],
        }
    )


@pytest.mark.parametrize(
    ("entry", "iat", "status", "words"),
    [
        (
            {"status": "retired", "from": "2026-01-01", "until": "2026-06-30"},
            "2026-05-01",
            Status.PASSED,
            "retired key",
        ),
        (
            {"status": "retired", "from": "2026-01-01", "until": "2026-06-30"},
            "2026-09-01",
            Status.WARNING,
            "after its key",
        ),
        ({"status": "active", "from": "2026-12-01"}, "2026-11-01", Status.WARNING, "before its key"),
        ({"status": "active"}, "2026-11-01", Status.PASSED, "Signed by"),
    ],
)
def test_letters_must_be_dated_within_their_keys_dates(entry, iat, status, words):
    from datetime import UTC, datetime

    key = keys.new_key()
    stamp = int(datetime.fromisoformat(iat).replace(tzinfo=UTC).timestamp())
    claims = {"iss": "cobalt.example", "name": "Asha", "role": "Analyst", "start": "2027-01-04", "iat": stamp}
    code = jws.sign(claims, key, "k1")
    out = verify_code(code, StaticCompanyFiles({"cobalt.example": _file(key, **entry)}))
    assert out.status == status and words in out.reason
