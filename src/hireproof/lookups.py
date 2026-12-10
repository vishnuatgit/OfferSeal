"""The two online lookups: when a domain was registered (RDAP) and whether a company website loads.

Both go through the safe fetcher (HTTPS only, public addresses only, size and time caps). The engine calls
them before the checks run, so every check stays a pure function. A failure is a result, never an exception.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from urllib.parse import urlsplit

from hireproof.online import FetchError, SafeFetcher

BOOTSTRAP = "https://data.iana.org/rdap/dns.json"
SITE_WORDS = re.compile(r"\b(?:careers?|jobs|join us|work with us|contact(?: us)?|hiring)\b", re.IGNORECASE)


@dataclass(frozen=True)
class AgeResult:
    domain: str
    created: datetime | None = None
    error: str | None = None
    skipped: bool = False


@dataclass(frozen=True)
class SiteResult:
    domain: str
    loaded: bool = False
    found: tuple[str, ...] = ()
    error: str | None = None


class Lookups(Protocol):
    def domain_age(self, domain: str) -> AgeResult: ...

    def website(self, domain: str) -> SiteResult: ...


def registration_date(rdap: dict) -> datetime | None:
    for event in rdap.get("events") or []:
        if isinstance(event, dict) and event.get("eventAction") == "registration":
            try:
                return datetime.fromisoformat(str(event.get("eventDate", "")).replace("Z", "+00:00"))
            except ValueError:
                return None
    return None


class OnlineLookups:
    """Live lookups with caches (a day for registration dates, ten minutes for websites) and a per-host pace."""

    def __init__(
        self,
        fetcher: SafeFetcher | None = None,
        site_fetcher: SafeFetcher | None = None,
        *,
        skip: set[str] | frozenset[str] = frozenset(),
        min_gap: float = 0.25,
    ):
        self.fetcher = fetcher or SafeFetcher(max_bytes=512 * 1024, timeout=5.0)
        self.site_fetcher = site_fetcher or SafeFetcher(max_bytes=1024 * 1024, timeout=5.0)
        self.skip = set(skip)
        self.min_gap = min_gap
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}
        self._bootstrap: tuple[float, dict[str, str]] | None = None
        self._ages: dict[str, tuple[float, AgeResult]] = {}
        self._sites: dict[str, tuple[float, SiteResult]] = {}

    def _pace(self, url: str) -> None:
        """At most one request every `min_gap` seconds to any one host."""
        host = urlsplit(url).hostname or ""
        with self._lock:
            wait = self._last.get(host, 0) + self.min_gap - time.monotonic()
            self._last[host] = time.monotonic() + max(wait, 0)
        if wait > 0:
            time.sleep(wait)

    def _get(self, fetcher: SafeFetcher, url: str) -> bytes:
        self._pace(url)
        return fetcher.get(url)

    def rdap_base(self, tld: str) -> str | None:
        now = time.monotonic()
        if self._bootstrap is None or now - self._bootstrap[0] > 86400:
            data = json.loads(self._get(self.fetcher, BOOTSTRAP))
            table = {}
            for tlds, urls in data.get("services", []):
                https = [u for u in urls if u.startswith("https://")]
                for name in tlds:
                    if https:
                        table[name.lower()] = https[0]
            self._bootstrap = (now, table)
        return self._bootstrap[1].get(tld.lower())

    def domain_age(self, domain: str) -> AgeResult:
        if domain in self.skip:
            return AgeResult(domain, skipped=True)
        hit = self._ages.get(domain)
        if hit and time.monotonic() - hit[0] < 86400:
            return hit[1]
        try:
            base = self.rdap_base(domain.rsplit(".", 1)[-1])
            if base is None:
                out = AgeResult(domain, error=f"the .{domain.rsplit('.', 1)[-1]} registry has no public lookup service")
            else:
                created = registration_date(json.loads(self._get(self.fetcher, base.rstrip("/") + "/domain/" + domain)))
                out = AgeResult(domain, created=created, error=None if created else "the registry gives no date")
        except FetchError as exc:
            reason = "the registry has no record of it" if exc.status == 404 else exc.reason
            out = AgeResult(domain, error=reason)
        except (ValueError, TypeError, AttributeError):
            out = AgeResult(domain, error="the registry's answer could not be read")
        self._ages[domain] = (time.monotonic(), out)
        return out

    def website(self, domain: str) -> SiteResult:
        if domain in self.skip:
            return SiteResult(domain, loaded=True, found=("demo",))
        hit = self._sites.get(domain)
        if hit and time.monotonic() - hit[0] < 600:
            return hit[1]
        out = self._website(domain)
        self._sites[domain] = (time.monotonic(), out)
        return out

    def _website(self, domain: str) -> SiteResult:
        """The homepage, then /careers if the homepage names no careers or contact page: two pages at most."""
        try:
            home = self._get(self.site_fetcher, f"https://{domain}/").decode("utf-8", "replace")
        except FetchError as exc:
            return SiteResult(domain, error=exc.reason)
        found = tuple(sorted({m.group(0).lower() for m in SITE_WORDS.finditer(home)}))
        if found:
            return SiteResult(domain, loaded=True, found=found)
        try:
            self._get(self.site_fetcher, f"https://{domain}/careers")
            return SiteResult(domain, loaded=True, found=("/careers",))
        except FetchError:
            return SiteResult(domain, loaded=True)
