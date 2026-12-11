"""The online lookups: when a domain was registered (RDAP), whether a company website loads, and a company's
official website (DuckDuckGo's free Instant Answer API, then Wikidata if the operator gives a contact for its
robot policy). Only a company's name is ever sent, never the offer.

Both go through the safe fetcher (HTTPS only, public addresses only, size and time caps). The engine calls
them before the checks run, so every check stays a pure function. A failure is a result, never an exception.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from urllib.parse import quote, urlsplit

from offerseal.online import USER_AGENT, FetchError, HttpcoreOpener, SafeFetcher
from offerseal.proof.domains import plain_domain, registrable

BOOTSTRAP = "https://data.iana.org/rdap/dns.json"
WIKIDATA = "https://www.wikidata.org/w/api.php"
DUCKDUCKGO = "https://api.duckduckgo.com/"
# DuckDuckGo's "Entity" for things that can employ people.
EMPLOYER_ENTITIES = re.compile(r"compan|organi[sz]|business|bank|brand|corporat|startup|universit|institut|agency|ngo")
# Search hits that are organisations, judged by Wikidata's own one-line description.
ORG_WORDS = re.compile(
    r"\b(?:compan(?:y|ies)|corporation|business|firm|enterprise|bank|start-?up|conglomerate|manufacturer|"
    r"organi[sz]ation|consultancy|agency|subsidiary|services?|provider|retailer|platform|brokerage|airline|insurer|"
    r"employer|group|limited|developer|publisher|software|technology|institute|university|college|ngo|foundation)\b",
    re.IGNORECASE,
)
NOT_ORG_WORDS = re.compile(
    r"\b(?:award|prize|theat(?:er|re)|film|album|song|book|novel|episode|given name|family name|surname|village|"
    r"river|mountain|painting|species|disambiguation|category|scholarly|article|human|actor|actress|politician|"
    r"footballer|cricketer|television|series|magazine|building|stadium|software release|video game)\b",
    re.IGNORECASE,
)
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


@dataclass(frozen=True)
class CompanyResult:
    """The best Wikidata match for a company name, and its official website (property P856)."""

    name: str
    label: str | None = None
    description: str | None = None
    item: str | None = None
    website: str | None = None
    domain: str | None = None
    score: float = 0.0
    error: str | None = None
    source: str | None = None
    source_url: str | None = None


class Lookups(Protocol):
    def domain_age(self, domain: str) -> AgeResult: ...

    def website(self, domain: str) -> SiteResult: ...

    def company(self, name: str) -> CompanyResult: ...


GENERIC = re.compile(
    r"\b(?:private|pvt|limited|ltd|llp|inc|corporation|corp|co|company|india|technologies|technology|tech|"
    r"solutions?|services?|software|softech|systems?|consultancy|consulting|consultants|infotech|labs?|broking|"
    r"ventures|enterprises?|global|international|group|digital|it)\b\.?",
    re.IGNORECASE,
)


def short_name(name: str) -> str | None:
    """The name without legal endings and generic words: "Zerodha Broking Limited" -> "Zerodha"."""
    words = " ".join(GENERIC.sub(" ", name).replace(",", " ").split())
    return words if len(words) >= 3 else None


def pick_website(urls: list[str]) -> str | None:
    """The plainest official address: HTTPS first, then the shortest path."""
    good = [u for u in urls if isinstance(u, str) and urlsplit(u).scheme in ("http", "https") and urlsplit(u).hostname]
    good.sort(key=lambda u: (urlsplit(u).scheme != "https", len(urlsplit(u).path.strip("/")), len(u)))
    return good[0] if good else None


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
        wikidata_fetcher: SafeFetcher | None = None,
    ):
        self.fetcher = fetcher or SafeFetcher(max_bytes=512 * 1024, timeout=5.0)
        self.site_fetcher = site_fetcher or SafeFetcher(max_bytes=1024 * 1024, timeout=5.0)
        # Wikimedia's robot policy wants a contact in the User-Agent, so Wikidata is used only when the operator
        # sets OFFERSEAL_CONTACT (an email or URL of their own).
        contact = os.environ.get("OFFERSEAL_CONTACT", "").strip()
        if wikidata_fetcher is None and contact and contact.isascii() and contact.isprintable() and len(contact) < 200:
            opener = HttpcoreOpener(user_agent=USER_AGENT + b" (" + contact.encode("ascii") + b")")
            wikidata_fetcher = SafeFetcher(opener, max_bytes=256 * 1024, timeout=5.0)
        self.wikidata_fetcher = wikidata_fetcher
        self.skip = set(skip)
        self.min_gap = min_gap
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}
        self._bootstrap: tuple[float, dict[str, str]] | None = None
        self._ages: dict[str, tuple[float, AgeResult]] = {}
        self._sites: dict[str, tuple[float, SiteResult]] = {}
        self._companies: dict[str, tuple[float, CompanyResult]] = {}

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

    def company(self, name: str) -> CompanyResult:
        key = name.lower()
        hit = self._companies.get(key)
        if hit and time.monotonic() - hit[0] < 86400:
            return hit[1]
        try:
            out = self._duckduckgo(name)
            short = short_name(name)
            if not out.website and short and short.lower() != name.lower():
                out = dataclasses.replace(self._duckduckgo(short), name=name)
            if not out.website and self.wikidata_fetcher is not None:
                out = self._wikidata(name)
        except FetchError as exc:
            out = CompanyResult(name, error=exc.reason)
        except (ValueError, TypeError, AttributeError, KeyError):
            out = CompanyResult(name, error="the answer could not be read")
        self._companies[key] = (time.monotonic(), out)
        return out

    def _duckduckgo(self, name: str) -> CompanyResult:
        """DuckDuckGo's Instant Answer: the company's Wikipedia summary and its official website, if it has one."""
        from offerseal.employer import similarity

        url = f"{DUCKDUCKGO}?q={quote(name[:80])}&format=json&no_html=1&skip_disambig=1"
        d = json.loads(self._get(self.fetcher, url))
        heading = str(d.get("Heading") or "")
        if d.get("Type") != "A" or not EMPLOYER_ENTITIES.search(str(d.get("Entity") or "").lower()):
            return CompanyResult(name)
        score = similarity(name, heading)
        if score < 0.6:
            return CompanyResult(name)
        official = [d.get("OfficialWebsite")] + [
            r.get("FirstURL")
            for r in d.get("Results") or []
            if str(r.get("Text", "")).lower().startswith("official site")
        ]
        return self._result(
            name,
            heading,
            str(d.get("AbstractText") or "")[:300] or None,
            official,
            score,
            source=f"{d.get('AbstractSource') or 'Wikipedia'}, via DuckDuckGo",
            source_url=str(d.get("AbstractURL") or "") or None,
        )

    def _wikidata(self, name: str) -> CompanyResult:
        """Search Wikidata for the name, keep hits that are organisations, take the closest, read its website."""
        from offerseal.employer import similarity

        fetcher = self.wikidata_fetcher
        if fetcher is None:  # only called when there is one
            return CompanyResult(name)
        query = f"action=wbsearchentities&search={quote(name[:80])}&language=en&uselang=en&type=item&limit=7"
        hits = json.loads(self._get(fetcher, f"{WIKIDATA}?{query}&format=json")).get("search") or []
        best: tuple[float, dict] | None = None
        for h in hits:
            description = str(h.get("description") or "")
            if NOT_ORG_WORDS.search(description) or not ORG_WORDS.search(description):
                continue
            alias = str((h.get("match") or {}).get("text") or "")
            score = max(similarity(name, str(h.get("label") or "")), similarity(name, alias))
            if best is None or score > best[0]:
                best = (score, h)
        if best is None or best[0] < 0.6:
            return CompanyResult(name)
        score, h = best
        item = str(h.get("id") or "")
        if not re.fullmatch(r"Q\d{1,12}", item):
            return CompanyResult(name)
        claims_url = f"{WIKIDATA}?action=wbgetclaims&entity={item}&property=P856&format=json"
        claims = json.loads(self._get(fetcher, claims_url)).get("claims", {}).get("P856", [])
        urls = [
            c.get("mainsnak", {}).get("datavalue", {}).get("value")
            for c in claims
            if isinstance(c, dict) and c.get("rank") != "deprecated"
        ]
        out = self._result(
            name,
            str(h.get("label") or ""),
            str(h.get("description") or "") or None,
            urls,
            score,
            source="Wikidata",
            source_url=f"https://www.wikidata.org/wiki/{item}",
        )
        return dataclasses.replace(out, item=item)

    @staticmethod
    def _result(name, label, description, urls, score, *, source, source_url) -> CompanyResult:
        website = pick_website([u for u in urls if u])
        host = plain_domain(urlsplit(website).hostname) if website else None
        if host and host.startswith("www."):
            host = host[4:]
        return CompanyResult(
            name,
            label=label or None,
            description=description,
            website=f"https://{host}/" if host else None,
            domain=registrable(host) if host else None,
            score=score,
            source=source,
            source_url=source_url,
        )
