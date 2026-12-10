"""Unit tests for the security-critical edges: the network guard, the upload cap, the rate limit, the proxy
rule, the code parser and the official-channel comparisons."""

from __future__ import annotations

import asyncio
import json
import socket

import httpcore
import pytest

from hireproof import engine
from hireproof.online import BlockedAddress, FetchError, HttpcoreOpener, PublicOnlyBackend, SafeFetcher
from hireproof.proof import jws
from hireproof.proof.company import StaticCompanyFiles, parse_file
from hireproof.report import Contact, Document, Status
from hireproof.web.security import BodyLimit, RateLimiter, client_ip

# ---- the network guard --------------------------------------------------------------------------


def _resolve_to(monkeypatch, *addresses):
    def fake(host, port, type=0):
        if not addresses:
            raise OSError("no such host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (a, port)) for a in addresses]

    monkeypatch.setattr(socket, "getaddrinfo", fake)


def test_a_name_that_resolves_to_any_private_address_is_refused(monkeypatch):
    _resolve_to(monkeypatch, "93.184.216.34", "10.0.0.5")  # one public, one private: DNS-rebinding style
    with pytest.raises(BlockedAddress):
        PublicOnlyBackend().connect_tcp("tricky.example", 443)


def test_unresolvable_and_unreachable_hosts(monkeypatch):
    _resolve_to(monkeypatch)
    with pytest.raises(FetchError, match="could not be found"):
        PublicOnlyBackend().connect_tcp("nowhere.example", 443)

    _resolve_to(monkeypatch, "93.184.216.34", "93.184.216.35")
    tried = []

    def refuse(self, address, *a, **kw):
        tried.append(address)
        raise httpcore.ConnectError("refused")

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", refuse)
    with pytest.raises(FetchError, match="could not connect"):
        PublicOnlyBackend().connect_tcp("down.example", 443)
    assert tried == ["93.184.216.34", "93.184.216.35"]  # every public address is tried, by IP, not by name


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (httpcore.ConnectTimeout("t"), "timed out"),
        (httpcore.UnsupportedProtocol("u"), "unsupported address"),
        (httpcore.ReadError("r"), "could not connect"),
        (httpcore.RemoteProtocolError("p"), "could not connect"),
    ],
)
def test_transport_errors_become_plain_reasons(error, reason):
    class Pool:
        def stream(self, *a, **kw):
            raise error

    opener = HttpcoreOpener()
    opener.pool = Pool()
    with pytest.raises(FetchError, match=reason), opener.open("https://x.example/", 1):
        pass


def test_tls_errors_are_never_bypassed():
    import ssl

    class Pool:
        def stream(self, *a, **kw):
            raise ssl.SSLCertVerificationError("bad cert")

    opener = HttpcoreOpener()
    opener.pool = Pool()
    with pytest.raises(FetchError, match="certificate is not valid"), opener.open("https://x.example/", 1):
        pass


def test_the_fetch_deadline_covers_the_whole_download(monkeypatch):
    clock = iter([0.0, 0.0, 0.0, 10.0, 10.0])
    monkeypatch.setattr("hireproof.online.time.monotonic", lambda: next(clock))

    class Opener:
        from contextlib import contextmanager

        @contextmanager
        def open(self, url, timeout):
            yield 200, {}, iter([b"a" * 10, b"b" * 10])

    with pytest.raises(FetchError, match="timed out"):
        SafeFetcher(Opener(), timeout=5).get("https://x.example/file")


# ---- the upload cap, rate limit and proxy rule --------------------------------------------------


def _call(app, chunks: list[bytes], headers=()):
    sent = []

    async def receive():
        body = chunks.pop(0) if chunks else b""
        return {"type": "http.request", "body": body, "more_body": bool(chunks)}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": "/check", "headers": list(headers)}
    asyncio.run(app(scope, receive, send))
    return sent


async def _reads_everything(scope, receive, send):
    while (await receive()).get("more_body"):
        pass
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def test_upload_cap_without_a_content_length():
    """A chunked upload that never says its size is still cut off once it passes the cap."""
    sent = _call(BodyLimit(_reads_everything, limit=10), [b"12345", b"67890", b"overflow"])
    assert sent[0]["status"] == 413
    assert _call(BodyLimit(_reads_everything, limit=10), [b"12345", b"678"])[0]["status"] == 200


def test_upload_cap_trusts_a_declared_size():
    sent = _call(BodyLimit(_reads_everything, limit=10), [b""], headers=[(b"content-length", b"99")])
    assert sent[0]["status"] == 413


def test_rate_limit_window_and_memory_cap(monkeypatch):
    now = [0.0]
    monkeypatch.setattr("hireproof.web.security.time.monotonic", lambda: now[0])
    limiter = RateLimiter(2, window=60)
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a")
    now[0] = 61
    assert limiter.allow("a")  # the window slid on
    for i in range(10_002):
        limiter.allow(f"client-{i}")
    assert len(limiter._hits) <= 10_001  # a flood of addresses can't grow memory without bound


@pytest.mark.parametrize(
    ("forwarded", "trusted", "expected"),
    [
        (["203.0.113.9"], 0, "10.0.0.1"),  # no proxy trusted: the peer, whatever the header says
        (["1.1.1.1, 203.0.113.9"], 1, "203.0.113.9"),  # only the hop our proxy added counts
        (["203.0.113.9"], 2, "10.0.0.1"),  # fewer hops than proxies: don't trust the header
        (["not-an-ip"], 1, "10.0.0.1"),
    ],
)
def test_client_address_behind_proxies(forwarded, trusted, expected):
    assert client_ip("10.0.0.1", forwarded, trusted) == expected


# ---- the code parser ----------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["a+b", "abcde", "ab=c"])
def test_base64url_is_strict(bad):
    with pytest.raises(jws.CodeError):
        jws.b64d(bad)


def _code(header: dict, claims: dict, sig: bytes = b"\0" * 64) -> str:
    part = lambda d: jws.b64e(json.dumps(d).encode())  # noqa: E731
    return f"{part(header)}.{part(claims)}.{jws.b64e(sig)}"


HEADER = {"alg": "EdDSA", "kid": "k1", "typ": jws.TYP}


@pytest.mark.parametrize(
    ("claims", "sig", "message"),
    [
        ({"iss": "example.com", "iat": "yesterday"}, b"\0" * 64, "iat"),
        ({"iss": "example.com", "name": ["a", "list"]}, b"\0" * 64, "name"),
        ({"iss": "example.com", "role": "x" * 301}, b"\0" * 64, "role"),
        ({"iss": "example.com"}, b"\0" * 10, "not an Ed25519 signature"),
    ],
)
def test_malformed_codes_are_refused_before_any_fetch(claims, sig, message):
    with pytest.raises(jws.CodeError, match=message):
        jws.parse(_code(HEADER, claims, sig))


def test_a_code_whose_parts_are_not_objects():
    with pytest.raises(jws.CodeError, match="not a JSON object"):
        jws.parse(f"{jws.b64e(b'[1]')}.{jws.b64e(b'{}')}.{jws.b64e(bytes(64))}")


# ---- official channels: agencies and links the user reports ------------------------------------


@pytest.mark.parametrize(
    ("contact", "listed"),
    [
        (Contact(kind="agency", value="Example Staffing"), True),
        (Contact(kind="agency", value="examplestaffing.example"), True),
        (Contact(kind="agency", value="Quick Jobs Consultancy"), False),
        (Contact(kind="link", value="https://careers.demo.hireproof.test/apply"), True),
        (Contact(kind="link", value="https://demo-hireproof-jobs.example/apply"), False),
    ],
)
def test_reported_agencies_and_links(demo, contact, listed):
    file = demo.file.model_copy(
        update={
            "agencies": parse_file(
                json.dumps(
                    {
                        "organisation": {"name": "x"},
                        "agencies": [{"name": "Example Staffing", "domain": "examplestaffing.example"}],
                    }
                ).encode()
            ).agencies
        }
    )
    files = StaticCompanyFiles({demo.domain: file})
    check = engine.run(Document(company_domain=demo.domain, contacts=[contact], source="recruiter"), files).by_id(
        "official_channels"
    )
    assert check.status == (Status.PASSED if listed else Status.WARNING)
