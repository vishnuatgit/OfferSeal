"""Domain names: what counts as a plain domain, and the registrable part of one."""

from __future__ import annotations

import ipaddress
import re
from functools import lru_cache

import tldextract

_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_BLOCKED_SUFFIXES = ("localhost", "local", "internal", "localdomain", "home.arpa", "arpa")
# The bundled public suffix list only: never fetched, never cached to disk.
_extract = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)
# The same list with its private section too (github.io, onrender.com, blogspot.com...), where each customer's
# subdomain belongs to a different owner.
_extract_owner = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True)


def plain_domain(value: str | None) -> str | None:
    """`value` lower-cased if it is a plain public-looking domain name, else None."""
    if not value or len(value) > 253:
        return None
    name = value.strip().lower().rstrip(".")
    if not name or any(c in name for c in "/:@?#[] \\"):
        return None
    try:
        ipaddress.ip_address(name)
        return None
    except ValueError:
        pass
    labels = name.split(".")
    if len(labels) < 2 or not all(_LABEL.match(label) for label in labels) or labels[-1].isdigit():
        return None
    if any(name == s or name.endswith("." + s) for s in _BLOCKED_SUFFIXES):
        return None
    return name


@lru_cache(maxsize=1024)
def registrable(host: str) -> str:
    """`careers.example.co.in` -> `example.co.in`. Unknown suffixes (`.test`) use the last two labels."""
    host = host.lower().rstrip(".")
    ext = _extract(host)
    if ext.suffix and ext.domain:
        return f"{ext.domain}.{ext.suffix}"
    return ".".join(host.split(".")[-2:])


@lru_cache(maxsize=1024)
def site(host: str) -> str:
    """Who owns a host: like `registrable`, but on shared hosts each customer is their own site
    (`alice.github.io` and `bob.github.io` are two sites). Use it for "same owner?" questions; use `registrable`
    for the domain a registry knows (domain age)."""
    host = host.lower().rstrip(".")
    ext = _extract_owner(host)
    if ext.suffix and ext.domain:
        return f"{ext.domain}.{ext.suffix}"
    return registrable(host)


def within(host: str, domains: list[str]) -> bool:
    """True when `host` is one of `domains` or a subdomain of one."""
    host = host.lower().rstrip(".")
    return any(host == d.lower() or host.endswith("." + d.lower()) for d in domains if d)
