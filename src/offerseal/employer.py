"""Which company an offer names, and the company's real website.

`names` finds the employer's name in the text without any network: a name on OfferSeal's checked list,
a name with a legal ending ("Acme Softech Pvt Ltd"), a sender's display name, or "Welcome to Acme".
`best_match` joins that with the online lookup (Wikidata) into what the report shows.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from urllib.parse import quote_plus

from offerseal.data import load
from offerseal.proof.domains import registrable, site, within
from offerseal.report import CompanyMatch, Evidence
from offerseal.text import sentence_at

LEGAL = r"(?:Private\s+Limited|Pvt\.?\s*Ltd\.?|Pvt\.?\s+Limited|Limited|Ltd\.?|LLP|Inc\.?|Corporation|Corp\.?)"
WORD = r"(?:[A-Z][A-Za-z0-9&'’.\-]*|&|of|and)"
NAME = rf"{WORD}(?:[ \t]+{WORD}){{0,5}}"
WITH_LEGAL = re.compile(rf"\b({NAME})[ \t,]+({LEGAL})(?![A-Za-z])")
# "Welcome to Acme Softech", "join Acme Labs", "on behalf of Acme": a capitalised name after the phrase.
PHRASE = re.compile(
    rf"\b(?:[Ww]elcome to|[Jj]oin(?:ing)?|[Oo]n behalf of|[Pp]osition (?:of [^.\n]{{2,40}}? )?(?:at|with)|"
    rf"[Rr]ole (?:of [^.\n]{{2,40}}? )?(?:at|with)|[Ii]nternship (?:at|with)|[Oo]ffer from)\s+(?:the\s+)?({NAME})"
)
# A job post names its company in its own way: "About Acme", "At Acme, we...", "Acme is an equal opportunity...".
IN_A_POST = re.compile(
    rf"^[ \t]*(?:About|Why(?:[ \t]+[Jj]oin)?|Life[ \t]+at)[ \t]+({NAME})[ \t]*[:?]?[ \t]*$|"
    rf"\bAt[ \t]+({NAME}),[ \t]+(?:we|our|you|the)\b|"
    rf"^[ \t]*({NAME})[ \t]+is[ \t]+(?:proud\b|committed\b|an?[ \t]+equal\b)",
    re.MULTILINE,
)
NOT_A_COMPANY = re.compile(
    r"^(?:us|you|me|it|(?:the\s+|this\s+|our\s+|your\s+)?(?:role|job|team|company|position|internship|opportunity|program(?:me)?|"
    r"work|candidate|project|organi[sz]ation|business|culture|department))$",
    re.IGNORECASE,
)
A_TEAM = re.compile(r"[ \t]{1,3}(?:teams?|org|group|department|program(?:me)?|community)\b", re.IGNORECASE)
SENDER = re.compile(r"^From:[ \t]*\"?([^<\"\n]{2,80}?)\"?[ \t]*<", re.MULTILINE)
# Words that start a sentence or name a role, place or date, not a company.
NOT_NAME = {
    "dear",
    "the",
    "from",
    "to",
    "at",
    "with",
    "join",
    "welcome",
    "congratulations",
    "regards",
    "hr",
    "team",
    "offer",
    "letter",
    "subject",
    "re",
    "fwd",
    "m/s",
    "m/s.",
    "mr",
    "ms",
    "mrs",
    "dr",
    "our",
    "your",
    "this",
    "we",
    "you",
    "please",
    "kindly",
    "sincerely",
    "warm",
    "best",
    "thanks",
    "thank",
    "candidate",
    "date",
    "ref",
    "and",
    "of",
}
ROLE_WORDS = {
    "hr",
    "talent",
    "team",
    "recruitment",
    "recruiting",
    "careers",
    "career",
    "hiring",
    "acquisition",
    "department",
    "desk",
    "cell",
    "people",
    "human",
    "resources",
    "admin",
    "office",
    "noreply",
    "no-reply",
    "jobs",
}
PLACES = {
    "india",
    "bengaluru",
    "bangalore",
    "mumbai",
    "pune",
    "delhi",
    "new",
    "hyderabad",
    "chennai",
    "kolkata",
    "noida",
    "gurgaon",
    "gurugram",
    "ahmedabad",
    "kochi",
    "jaipur",
    "lucknow",
    "indore",
    "chandigarh",
    "coimbatore",
    "remote",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
    "us",
    "dubai",
}
STRIP = re.compile(r"\b(?:private|pvt|limited|ltd|llp|inc|corporation|corp|co|company|the|india)\b\.?")


@dataclass(frozen=True)
class Named:
    """A company name found in the offer, with the words around it."""

    name: str
    evidence: Evidence
    score: int
    brand: object | None = None  # a checks.more.Brand when the name is on OfferSeal's checked list


def key(name: str) -> str:
    """A name reduced for comparing: lower case, without legal endings, punctuation or extra spaces."""
    name = STRIP.sub(" ", name.lower())
    return " ".join(re.sub(r"[^a-z0-9& ]+", " ", name).split())


def similarity(a: str, b: str) -> float:
    ka, kb = key(a), key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    ratio = SequenceMatcher(None, ka, kb).ratio()
    words_a, words_b = set(ka.split()), set(kb.split())
    if words_a <= words_b or words_b <= words_a:  # "Infosys" and "Infosys BPM"
        ratio = max(ratio, 0.8 if len(words_a ^ words_b) == 1 else 0.7)
    return round(ratio, 2)


def _clean(raw: str) -> str | None:
    # A name ends at its legal ending ("... Pvt. Ltd."), or else at the end of its sentence.
    legal = re.search(rf"\b{LEGAL}(?![A-Za-z])", raw)
    raw = raw[: legal.end()] if legal else re.split(r"\.\s", raw)[0]
    words = raw.replace("\t", " ").split()
    while words and words[0].lower().strip(",.:") in NOT_NAME:
        words.pop(0)
    while words and words[-1].lower().strip(",.:") in ROLE_WORDS | NOT_NAME:
        words.pop()
    if not words or all(w.lower().strip(",.") in PLACES for w in words):
        return None
    name = re.split(r"['’]s\s", " ".join(words))[0].strip(" ,.-")  # "Acme's Data Platform" is Acme
    if NOT_A_COMPANY.match(name):
        return None
    return name if 2 <= len(name) <= 80 and any(c.isalpha() for c in name) else None


def names(text: str, brands: Sequence[tuple[object, Evidence]] | None = None) -> list[Named]:
    """Company names in the offer, most likely first. Names on OfferSeal's list come first."""
    found: dict[str, Named] = {}

    def add(name: str | None, start: int, end: int, score: int, brand: object | None = None) -> None:
        if not name:
            return
        k = key(name)
        if not k or k in PLACES:
            return
        s, e = sentence_at(text, start)
        ev = Evidence(quote=text[s:e].strip()[:240], match=text[start:end], start=start, end=end)
        old = found.get(k)
        if old is None:
            found[k] = Named(name, ev, score, brand)
        else:
            found[k] = Named(old.name, old.evidence, old.score + score, old.brand or brand)

    for brand, ev in brands or []:
        add(getattr(brand, "name", None), ev.start or 0, ev.end or 0, 100, brand)
    head_end = len("\n".join(text.splitlines()[:3]))
    for m in WITH_LEGAL.finditer(text):
        name = _clean(m.group(1))
        if name:
            legal = " ".join(m.group(2).split())
            add(f"{name} {legal}", m.start(1), m.end(2), 4 + (m.start() < head_end))
    for m in SENDER.finditer(text):
        add(_clean(m.group(1)), m.start(1), m.end(1), 2)
    for m in PHRASE.finditer(text):
        if "'s " in m.group(1).replace("’", "'") or not A_TEAM.match(text, m.end(1)):  # "join the Data team"
            add(_clean(m.group(1)), m.start(1), m.end(1), 2)
    for m in IN_A_POST.finditer(text):
        n = next(i for i in (1, 2, 3) if m.group(i))
        add(_clean(m.group(n)), m.start(n), m.end(n), 3)
    return sorted(found.values(), key=lambda n: -n.score)


def search_url(name: str) -> str:
    return "https://duckduckgo.com/?q=" + quote_plus(f"{name} official website")


# Words too common in company names to tie a name to a domain ("Example Systems" -> "example", not "systems").
GENERIC = frozenset(
    [
        "technologies",
        "technology",
        "tech",
        "solutions",
        "solution",
        "services",
        "service",
        "systems",
        "system",
        "labs",
        "lab",
        "global",
        "consulting",
        "consultants",
        "software",
        "softwares",
        "infotech",
        "info",
        "it",
        "group",
        "enterprises",
        "enterprise",
        "industries",
        "international",
        "digital",
        "and",
        "&",
        "of",
        "hr",
        "careers",
        "jobs",
    ]
)


def name_in_domains(name: str, hosts: list[str]) -> bool:
    """Whether any domain carries the company's name: a distinctive word ("acme" in acme-hr.example), the whole
    name run together, or its initials ("tcs" for Tata Consultancy Services)."""
    words = key(name).replace("&", " ").split()
    if not words:
        return True  # nothing to compare: say nothing
    distinctive = [w for w in words if w not in GENERIC and len(w) >= 3]
    initials = "".join(w[0] for w in words if w not in ("and", "of"))
    joined = "".join(words)
    for host in hosts:
        label = site(host).split(".")[0].replace("-", "")
        if any(w in label for w in distinctive) or joined in label or (len(initials) >= 2 and initials in label):
            return True
    return False


def compare(match: CompanyMatch, hosts: list[str]) -> CompanyMatch:
    """Whether the email addresses and links in the offer are on the company's official domains."""
    hosts = list(dict.fromkeys(h for h in hosts if h))
    if not match.domains:
        # No official website known: still say if no address carries the company's name or initials. Many
        # companies do use another domain, so this is a prompt to look it up, never a warning on its own.
        own = [h for h in hosts if not is_free_mail(h)]
        absent = bool(own) and not name_in_domains(match.label or match.named, own)
        return match.model_copy(update={"offer_domains": hosts[:6], "agrees": "name_absent" if absent else "none"})
    if not hosts:
        return match.model_copy(update={"agrees": "none"})
    official = [site(d) for d in match.domains]
    other = [h for h in hosts if not (within(h, match.domains) or site(h) in official)]
    if not other:
        return match.model_copy(update={"offer_domains": hosts[:6], "agrees": "same"})
    names = {d.split(".")[0] for d in official}
    free = [h for h in other if is_free_mail(h)]
    similar = not free and all(site(h).split(".")[0] in names for h in other)
    return match.model_copy(
        update={"offer_domains": other[:6], "agrees": "similar" if similar else "differs", "free_mail": free[:3]}
    )


def is_free_mail(host: str) -> bool:
    return registrable(host) in load("free_mail") or host in load("free_mail")


def best_match(named: list[Named], looked_up: dict, online: bool) -> CompanyMatch | None:
    """What the report says about the company: the first name, and its official website if one was found."""
    if not named:
        return None
    first = named[0]
    match = CompanyMatch(named=first.name, quote=first.evidence.quote, search_url=search_url(first.name))
    brand = first.brand
    if brand is not None:
        domains = list(getattr(brand, "domains", ()))
        return match.model_copy(
            update={
                "label": getattr(brand, "name", first.name),
                "website": f"https://{domains[0]}/" if domains else None,
                "domain": domains[0] if domains else None,
                "domains": domains,
                "source": "OfferSeal's checked list",
                "source_url": getattr(brand, "source", None),
                "confidence": "listed",
            }
        )
    if not online:
        return match
    match = match.model_copy(update={"looked_up": True})
    found = looked_up.get(first.name)
    if found is None:
        return match
    if found.error:
        return match.model_copy(update={"error": found.error})
    if not found.website:
        return match
    return match.model_copy(
        update={
            "label": found.label,
            "description": found.description,
            "website": found.website,
            "domain": found.domain,
            "domains": [found.domain] if found.domain else [],
            "source": found.source,
            "source_url": found.source_url,
            "confidence": "strong" if found.score >= 0.85 else "possible",
        }
    )
