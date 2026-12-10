import socket
from contextlib import contextmanager

import pytest

from offerseal.online import BlockedAddress, FetchError, HttpcoreOpener, PublicOnlyBackend, SafeFetcher, is_public
from offerseal.proof.company import CompanyFileError, OnlineCompanyFiles


class Fake:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    @contextmanager
    def open(self, url, timeout):
        self.urls.append(url)
        status, headers, body = self.responses.pop(0)
        yield status, headers, iter([body])


@pytest.fixture()
def no_connect(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a connection was attempted")

    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.9",
        "169.254.169.254",
        "::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "0.0.0.0",
        "100.64.0.1",
    ],
)
def test_private_addresses_are_not_public(address):
    assert not is_public(address)


def test_public_address():
    assert is_public("93.184.215.14")


@pytest.mark.parametrize("address", ["127.0.0.1", "10.1.2.3", "::1"])
def test_no_request_to_private_or_loopback(monkeypatch, no_connect, address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(family, socket.SOCK_STREAM, 6, "", (address, 443))])
    with pytest.raises(BlockedAddress):
        PublicOnlyBackend().connect_tcp("internal.example", 443)
    with pytest.raises(FetchError):
        SafeFetcher().get("https://internal.example/.well-known/hiring.json")


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/x",
        "https://127.0.0.1/x",
        "https://localhost/x",
        "https://user:pw@example.com/x",
        "https://[::1]/x",
    ],
)
def test_refused_urls(no_connect, url):
    with pytest.raises(FetchError):
        SafeFetcher().get(url)


def test_redirect_within_the_same_site_is_followed():
    fake = Fake((301, {"location": "https://www.example.com/h.json"}, b""), (200, {}, b"{}"))
    assert SafeFetcher(fake).get("https://example.com/h.json") == b"{}"
    assert fake.urls[-1] == "https://www.example.com/h.json"


@pytest.mark.parametrize("location", ["https://evil.test/h.json", "https://10.0.0.1/h.json", "http://example.com/h"])
def test_redirect_elsewhere_is_refused(location):
    with pytest.raises(FetchError):
        SafeFetcher(Fake((302, {"location": location}, b""))).get("https://example.com/h.json")


def test_too_many_redirects():
    hop = (302, {"location": "https://example.com/again"}, b"")
    with pytest.raises(FetchError, match="too many"):
        SafeFetcher(Fake(hop, hop, hop, hop)).get("https://example.com/h.json")


def test_size_cap_with_and_without_content_length():
    with pytest.raises(FetchError, match="64 KB"):
        SafeFetcher(Fake((200, {"content-length": "999999"}, b"{}"))).get("https://example.com/h")
    with pytest.raises(FetchError, match="64 KB"):
        SafeFetcher(Fake((200, {}, b"x" * 70_000))).get("https://example.com/h")


def test_company_files_cache_and_404():
    fake = Fake((200, {}, b'{"organisation": {"name": "X"}}'))
    files = OnlineCompanyFiles(SafeFetcher(fake))
    assert files.get("example.com").organisation.name == "X"
    assert files.get("example.com").organisation.name == "X"
    assert len(fake.urls) == 1
    with pytest.raises(CompanyFileError) as err:
        OnlineCompanyFiles(SafeFetcher(Fake((404, {}, b"")))).get("example.com")
    assert err.value.missing


def test_real_opener_against_a_local_server(local_server):
    url = local_server({"/h.json": b'{"ok": true}'})
    assert SafeFetcher(HttpcoreOpener(public_only=False), strict=False).get(url + "/h.json") == b'{"ok": true}'
