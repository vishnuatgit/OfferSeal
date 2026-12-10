"""Security headers, a per-client rate limit and a request-body cap."""

from __future__ import annotations

import ipaddress
import threading
import time
from collections import deque

from starlette.types import ASGIApp, Message, Receive, Scope, Send

CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'; manifest-src 'self'"
)
HEADERS = {
    "content-security-policy": CSP,
    "strict-transport-security": "max-age=31536000; includeSubDomains",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "cross-origin-opener-policy": "same-origin",
}


class SecurityHeaders:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        method = scope["method"]

        async def wrapped(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.decode().lower() not in HEADERS]
                headers += [(k.encode(), v.encode()) for k, v in HEADERS.items()]
                if method == "POST":
                    headers.append((b"cache-control", b"no-store"))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, wrapped)


class StaticCache:
    """Static files whose URL carries a version (?v=...) never change, so browsers may keep them for a year."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        versioned = scope["type"] == "http" and b"v=" in scope.get("query_string", b"")

        async def wrapped(message: Message) -> None:
            if versioned and message["type"] == "http.response.start" and message.get("status") == 200:
                message["headers"] = [
                    *message.get("headers", []),
                    (b"cache-control", b"public, max-age=31536000, immutable"),
                ]
            await send(message)

        await self.app(scope, receive, wrapped)


class _TooLarge(Exception):
    pass


class BodyLimit:
    """Refuses request bodies over `limit` bytes, whether or not Content-Length is sent."""

    def __init__(self, app: ASGIApp, limit: int, paths: dict[str, int] | None = None):
        self.app = app
        self.limit = limit
        self.paths = paths or {}  # larger limits for a few paths, such as a batch of CVs

    async def _reject(self, send: Send) -> None:
        body = b"Too large: uploads are limited to 5 MB, or 20 MB for a batch of CVs."
        await send(
            {"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"text/plain; charset=utf-8")]}
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self.paths.get(scope.get("path", ""), self.limit)
        length = dict(scope.get("headers", [])).get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            return await self._reject(send)
        total = 0
        started = False

        async def limited() -> Message:
            nonlocal total
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > limit:
                    raise _TooLarge
            return message

        async def tracked(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, limited, tracked)
        except _TooLarge:
            if not started:
                await self._reject(send)


class RateLimiter:
    """Sliding window: at most `limit` requests per `window` seconds per client."""

    def __init__(self, limit: int, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def key(client: str) -> str:
        """One bucket per IPv4 address, and per /64 for IPv6: one home or phone gets a whole /64 to rotate through."""
        try:
            ip = ipaddress.ip_address(client)
        except ValueError:
            return client
        if ip.version == 6:
            if ip.ipv4_mapped:
                return str(ip.ipv4_mapped)
            return str(ipaddress.ip_network(f"{ip}/64", strict=False))
        return str(ip)

    def allow(self, client: str) -> bool:
        now = time.monotonic()
        client = self.key(client)
        with self._lock:
            if len(self._hits) > 10_000:
                # Forget only clients that have been quiet for a whole window, never everyone at once.
                for old in [k for k, v in self._hits.items() if not v or now - v[-1] > self.window]:
                    del self._hits[old]
                if len(self._hits) > 10_000:  # still full: drop the half seen least recently
                    by_age = sorted(self._hits, key=lambda k: self._hits[k][-1])
                    for old in by_age[: len(by_age) // 2]:
                        del self._hits[old]
            hits = self._hits.setdefault(client, deque())
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


def client_ip(peer: str | None, forwarded: list[str], trusted_proxies: int) -> str:
    """Each proxy appends the address it saw to X-Forwarded-For, so only the last `trusted_proxies`
    entries can be trusted; anything to their left is client-supplied and can be forged."""
    peer = peer or "unknown"
    if trusted_proxies <= 0:
        return peer
    hops = [h.strip() for h in ",".join(forwarded).split(",") if h.strip()]
    if len(hops) < trusted_proxies:
        return peer
    try:
        return str(ipaddress.ip_address(hops[-trusted_proxies]))
    except ValueError:
        return peer
