"""The safe HTTP client for every outbound request.

HTTPS only, public IP addresses only (checked at connect time, on the address actually used),
redirects only within the same registrable domain (at most 3), a size cap and an overall deadline.
"""

from __future__ import annotations

import ipaddress
import socket
import ssl
import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cached_property
from typing import Protocol
from urllib.parse import urljoin, urlsplit

import certifi
import httpcore

from offerseal.proof.domains import plain_domain, site

USER_AGENT = b"OfferSeal/0.1 (verifier)"
REDIRECTS = {301, 302, 303, 307, 308}


class FetchError(Exception):
    def __init__(self, reason: str, *, status: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.status = status


class BlockedAddress(FetchError):
    pass


# Forms that carry or route to another address (6to4, NAT64, IPv4-compatible, site-local) and two IPv4 blocks
# that Python counts as global but no public website uses.
NOT_PUBLIC = [
    ipaddress.ip_network(n)
    for n in ("2002::/16", "64:ff9b::/96", "64:ff9b:1::/48", "::/96", "fec0::/10", "192.0.0.0/24", "192.88.99.0/24")
]


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if any(ip.version == n.version and ip in n for n in NOT_PUBLIC):
        return False
    return ip.is_global and not ip.is_multicast


class PublicOnlyBackend(httpcore.SyncBackend):
    """Resolves the host itself and connects only if every address is public (no DNS-rebinding gap)."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise FetchError("the address could not be found") from exc
        addresses = list(dict.fromkeys(info[4][0] for info in infos))
        if not addresses or not all(is_public(a) for a in addresses):
            raise BlockedAddress("the address is not a public internet address")
        error: Exception | None = None
        for address in addresses:
            try:
                return super().connect_tcp(address, port, timeout, local_address, socket_options)
            except httpcore.ConnectError as exc:
                error = exc
        raise FetchError("could not connect") from error


class Opener(Protocol):
    def open(self, url: str, timeout: float): ...


class HttpcoreOpener:
    def __init__(self, *, public_only: bool = True, user_agent: bytes = USER_AGENT):
        self.public_only = public_only
        self.user_agent = user_agent

    @cached_property
    def pool(self) -> httpcore.ConnectionPool:
        """Made on the first request: loading the certificates takes about 0.3 s, which an offline check never needs."""
        return httpcore.ConnectionPool(
            ssl_context=ssl.create_default_context(cafile=certifi.where()),
            network_backend=PublicOnlyBackend() if self.public_only else None,
            max_connections=10,
            retries=0,
        )

    @contextmanager
    def open(self, url: str, timeout: float) -> Iterator[tuple[int, dict[str, str], Iterator[bytes]]]:
        limits = {"connect": timeout, "read": timeout, "write": timeout, "pool": timeout}
        try:
            with self.pool.stream(
                "GET",
                url,
                headers=[
                    (b"User-Agent", self.user_agent),
                    (b"Accept", b"application/json, application/rdap+json, text/html;q=0.9, */*;q=0.5"),
                ],
                extensions={"timeout": limits},
            ) as response:
                headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in response.headers}
                yield response.status, headers, response.iter_stream()
        except httpcore.TimeoutException as exc:
            raise FetchError("the request timed out") from exc
        except httpcore.UnsupportedProtocol as exc:
            raise FetchError("unsupported address") from exc
        except (httpcore.NetworkError, httpcore.ProtocolError) as exc:
            raise FetchError("could not connect") from exc
        except ssl.SSLError as exc:
            raise FetchError("the HTTPS certificate is not valid") from exc


class SafeFetcher:
    def __init__(
        self,
        opener: Opener | None = None,
        *,
        strict: bool = True,
        max_bytes: int = 64 * 1024,
        timeout: float = 5.0,
        max_redirects: int = 3,
    ):
        self.opener = opener or HttpcoreOpener(public_only=strict)
        self.strict = strict
        self.max_bytes = max_bytes
        self.timeout = timeout
        self.max_redirects = max_redirects

    def _check_url(self, url: str) -> str:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if self.strict and parts.scheme != "https":
            raise FetchError("only HTTPS addresses are fetched")
        if parts.username or parts.password:
            raise FetchError("addresses with a user name are not fetched")
        if self.strict and parts.port not in (None, 443):
            raise FetchError("only the standard HTTPS port is fetched")
        if self.strict and plain_domain(host) != host:
            raise BlockedAddress("only plain domain names are fetched, not IP addresses or localhost")
        return host

    def get(self, url: str) -> bytes:
        owner = site(self._check_url(url))
        deadline = time.monotonic() + self.timeout
        for _ in range(self.max_redirects + 1):
            host = self._check_url(url)
            if self.strict and site(host) != owner:
                raise FetchError("it redirects to another site")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise FetchError("the request timed out")
            with self.opener.open(url, remaining) as (status, headers, chunks):
                if status in REDIRECTS:
                    location = headers.get("location")
                    if not location:
                        raise FetchError("a redirect without a location")
                    url = urljoin(url, location)
                    continue
                if status != 200:
                    raise FetchError(f"the server answered HTTP {status}", status=status)
                length = headers.get("content-length", "")
                if length.isdigit() and int(length) > self.max_bytes:
                    raise FetchError(f"the file is larger than {self.max_bytes // 1024} KB")
                body = bytearray()
                for chunk in chunks:
                    body += chunk
                    if len(body) > self.max_bytes:
                        raise FetchError(f"the file is larger than {self.max_bytes // 1024} KB")
                    if time.monotonic() > deadline:
                        raise FetchError("the request timed out")
                return bytes(body)
        raise FetchError("too many redirects")
