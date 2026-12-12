"""Text normalisation and the small parsers every check shares."""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

# Zero-width characters, bidi controls and the BOM: invisible, and used to split keywords apart.
_INVISIBLE = dict.fromkeys(
    [0x00AD, 0x180E, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, *range(0x202A, 0x202F), *range(0x2066, 0x206A)]
)


def normalise(text: str) -> str:
    """NFKC, invisible characters removed, line endings unified. Offsets in reports refer to this text."""
    text = unicodedata.normalize("NFKC", text or "").translate(_INVISIBLE)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[ \t\f\v]+", " ", text).strip()


def fold(text: str) -> str:
    """NFKC, casefold and collapse whitespace, for comparisons."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


def has_words(needle: str, text: str) -> bool:
    """Whether folded `needle` appears in folded `text` as whole words: "Ravi" is not found in "Ravina"."""
    needle = fold(needle)
    return bool(needle) and re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", text) is not None


EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9_%+-][A-Za-z0-9._%+-]{0,63}@"
    r"([A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){0,8}\.[A-Za-z]{2,24})\b"
)
URL = re.compile(r"(?:https?://|upi://|www\.)[^\s<>\"'()\[\]]+", re.IGNORECASE)
BARE_LINK = re.compile(r"(?<![\w.-])(?:[a-z0-9-]{1,63}\.){1,8}[a-z]{2,24}/[^\s<>\"'()\[\]]*", re.IGNORECASE)
# An Indian mobile: "90000 00011", "+91-9000000011", and with +91 in any grouping ("+91 900 000 0011").
PHONE = re.compile(
    r"(?<![\d+])(?:(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}|\(?\+91\)?[ -]{0,2}[6-9]\d(?:[ -]?\d){8})(?!\d)"
)
AMOUNT = re.compile(
    r"(?:₹|\brs\.?|\binr)\s?\d[\d,]{0,15}(?:\.\d{1,2})?|"
    r"\b(?<![\d,.])\d[\d,]{0,15}(?:\.\d{1,2})?\s?(?:/-|rupees?|rupaye|rupay|rupiya|\brs\b|\binr\b|रुपये|रुपए|रु\.?)",
    re.IGNORECASE,
)


# A full stop after "Rs", "No", "Pvt" and the like does not end a sentence.
_ABBREVIATIONS = ("rs", "no", "mr", "ms", "mrs", "dr", "pvt", "ltd", "st", "sr", "jr", "vs", "etc", "nos", "approx")
_BOUNDARY = re.compile("".join(rf"(?<!\b{a})" for a in _ABBREVIATIONS) + r"[.!?](?=\s)|[।॥]|\n+", re.IGNORECASE)


def sentences(text: str) -> list[tuple[int, int]]:
    """Spans of sentences and lines, so a negation is only read in its own sentence."""
    spans, start = [], 0
    for m in _BOUNDARY.finditer(text):
        end = m.end()
        if text[start:end].strip():
            spans.append((start, end))
        start = end
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


# The sentences of the text being checked, split once for the whole check (see sentence_scope).
_SCOPE: ContextVar[tuple[str, list[int], list[tuple[int, int]]] | None] = ContextVar("sentences", default=None)


@contextmanager
def sentence_scope(text: str) -> Iterator[None]:
    """Split `text` into sentences once while a check runs, instead of once per match: a text with thousands of
    emails or amounts would otherwise take minutes. Nothing outlives the block, so no offer is kept."""
    spans = sentences(text)
    token = _SCOPE.set((text, [s for s, _ in spans], spans))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def sentence_at(text: str, pos: int) -> tuple[int, int]:
    scope = _SCOPE.get()
    if scope is not None and scope[0] is text:
        starts, spans = scope[1], scope[2]
        i = bisect_right(starts, pos) - 1
        if i >= 0 and spans[i][0] <= pos < spans[i][1]:
            return spans[i]
        return 0, len(text)
    for s, e in sentences(text):
        if s <= pos < e:
            return s, e
    return 0, len(text)


def digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def phone_key(value: str) -> str:
    """The last 10 digits: the Indian mobile number without +91 or a leading 0."""
    return digits(value)[-10:]


def links(text: str) -> list[re.Match[str]]:
    found = list(URL.finditer(text))
    covered = [(m.start(), m.end()) for m in found]
    for m in BARE_LINK.finditer(text):
        if not any(s <= m.start() < e for s, e in covered) and "@" not in text[max(0, m.start() - 1) : m.start()]:
            found.append(m)
    return sorted(found, key=lambda m: m.start())


def host_of(link: str) -> str:
    link = re.sub(r"^[a-z]+://", "", link.strip(), flags=re.IGNORECASE)
    return link.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].split(":", 1)[0].lower().rstrip(".")
