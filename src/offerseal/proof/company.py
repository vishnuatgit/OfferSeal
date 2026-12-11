"""The company file, `/.well-known/hiring.json` (spec draft 0.1, docs/hiring-json.md)."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal, Protocol

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from offerseal.online import FetchError, SafeFetcher
from offerseal.proof.jws import CodeError, b64d


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class KeyEntry(_Model):
    kid: str = Field(min_length=1, max_length=64)
    kty: Literal["OKP"] = "OKP"
    crv: Literal["Ed25519"] = "Ed25519"
    x: str = Field(min_length=43, max_length=43)
    status: Literal["active", "retired", "revoked"] = "active"
    from_: str | None = Field(default=None, alias="from")
    until: str | None = None  # for a retired key: the last day it signed letters
    # Roles: who holds the key, and which kinds of document it may sign. A recruiter's or an agency's own key can
    # be limited to interview invitations, so if it leaks it still can't sign an offer. No `docs`: any kind.
    holder: str | None = Field(default=None, max_length=100)
    docs: list[Literal["offer", "interview", "certificate"]] | None = Field(default=None, min_length=1, max_length=3)

    def public_key(self) -> Ed25519PublicKey:
        raw = b64d(self.x)
        if len(raw) != 32:
            raise CodeError("The key in the company file is not an Ed25519 public key.")
        return Ed25519PublicKey.from_public_bytes(raw)


class Phone(_Model):
    number: str = Field(max_length=32)
    channels: list[Literal["call", "whatsapp", "sms"]] = ["call"]


class Agency(_Model):
    name: str = Field(max_length=200)
    domain: str | None = Field(default=None, max_length=253)


class Organisation(_Model):
    name: str = Field(max_length=200)
    cin: str | None = Field(default=None, max_length=32)
    careers_page: str | None = Field(default=None, max_length=500)


class HiringFile(_Model):
    version: str = "0.1"
    updated: str | None = None
    organisation: Organisation
    email_domains: list[str] = Field(default_factory=list, max_length=50)
    phone_numbers: list[Phone] = Field(default_factory=list, max_length=50)
    agencies: list[Agency] = Field(default_factory=list, max_length=100)
    job_portals: list[str] = Field(default_factory=list, max_length=50)
    never_charges_candidates: bool = False
    keys: list[KeyEntry] = Field(default_factory=list, max_length=20)
    # Letters the company has taken back: the `jti` (letter ID) of each, so one letter can be withdrawn
    # without revoking the key that signed it.
    withdrawn_letters: list[Annotated[str, StringConstraints(min_length=1, max_length=64)]] = Field(
        default_factory=list, max_length=1000
    )

    def key(self, kid: str) -> KeyEntry | None:
        return next((k for k in self.keys if k.kid == kid), None)


class CompanyFileError(Exception):
    def __init__(self, reason: str, *, missing: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.missing = missing


class CompanyFiles(Protocol):
    def get(self, domain: str) -> HiringFile: ...


def parse_file(raw: bytes) -> HiringFile:
    try:
        return HiringFile.model_validate(json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CompanyFileError("the company file is not valid JSON") from exc
    except ValidationError as exc:
        raise CompanyFileError("the company file does not follow the hiring.json format") from exc


def well_known_url(domain: str) -> str:
    return f"https://{domain}/.well-known/hiring.json"


class StaticCompanyFiles:
    """Company files given locally (`--key-file`, tests, the app's own demo issuer)."""

    def __init__(self, files: dict[str, Any]):  # hiring files, or colleges' placement files
        self.files = files

    def get(self, domain: str) -> HiringFile:
        if domain not in self.files:
            raise CompanyFileError(f"no company file is known for {domain}", missing=True)
        return self.files[domain]


class OnlineCompanyFiles:
    """Fetches `https://<domain>/.well-known/hiring.json` through the safe fetcher; caches 10 minutes.
    With `url_for` and `parse` it fetches another well-known file the same way (a college's placements.json)."""

    def __init__(
        self,
        fetcher: SafeFetcher | None = None,
        *,
        ttl: float = 180,  # a revoked key or withdrawn letter shows within 3 minutes
        local: dict[str, Any] | None = None,  # hiring files, or colleges' placement files
        url_for: Callable[[str], str] = well_known_url,
        parse: Callable[[bytes], Any] = parse_file,
    ):
        self.fetcher = fetcher or SafeFetcher()
        self.ttl = ttl
        self.local = local or {}
        self.url_for = url_for
        self.parse = parse
        self.fetches = 0
        self._cache: dict[str, tuple[float, HiringFile]] = {}
        self._lock = threading.Lock()
        # When this server first saw each domain's file, and each key in it (wall-clock seconds). Kept in memory
        # only, so it starts again after a restart; it holds public keys' IDs, never anything a student sent.
        self._seen: dict[str, tuple[float, dict[str, float]]] = {}

    def get(self, domain: str) -> HiringFile:
        if domain in self.local:
            return self.local[domain]
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(domain)
            if hit and now - hit[0] < self.ttl:
                return hit[1]
        self.fetches += 1
        try:
            raw = self.fetcher.get(self.url_for(domain))
        except FetchError as exc:
            raise CompanyFileError(exc.reason, missing=exc.status == 404) from exc
        file = self.parse(raw)
        with self._lock:
            if len(self._cache) > 256:
                self._cache.clear()
            self._cache[domain] = (now, file)
            if len(self._seen) > 2000:
                self._seen.clear()
            clock = time.time()
            first, kids = self._seen.setdefault(domain, (clock, {}))
            for key in getattr(file, "keys", []):
                kids.setdefault(key.kid, clock)
        return file

    def key_added(self, domain: str, kid: str) -> float | None:
        """When a key appeared in a domain's file, if this server had already seen that file a day or more
        without it: a key added since is what someone who took over the company's site would add."""
        with self._lock:
            first, kids = self._seen.get(domain, (None, {}))
        added = kids.get(kid)
        if first is None or added is None or added - first < 86_400:
            return None
        return added
