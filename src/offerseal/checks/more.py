"""Seven more offline checks: brand names, look-alike domains, company IDs, government claims,
missing company details, PDF details and email sender checks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from stdnum.exceptions import InvalidChecksum, ValidationError
from stdnum.in_ import gstin as gstin_mod
from stdnum.in_ import pan as pan_mod

from offerseal.checks import Context, quote, register, result, scan, warn_or_pass
from offerseal.checks.signs import contact_emails, rx
from offerseal.data import brands, load
from offerseal.proof.domains import registrable, site, within
from offerseal.proof.jws import CODE_IN_TEXT
from offerseal.report import CheckResult, Evidence, Severity, Status
from offerseal.text import EMAIL, host_of, links, sentence_at

NEUTRAL_SUFFIXES = (".gov.in", ".nic.in", ".gov", ".ac.in", ".edu.in", ".edu")


# ---- the domains an offer uses ------------------------------------------------------------------


@dataclass(frozen=True)
class Seen:
    """A domain the offer uses, and where: an email, a link, the sender or the signature."""

    host: str
    kind: str
    evidence: Evidence


def offer_domains(ctx: Context) -> list[Seen]:
    text, out = ctx.text, []
    for m in contact_emails(text):
        out.append(Seen(m.group(1).lower(), "email", quote(text, m.start(), m.end())))
    for m in links(text):
        if CODE_IN_TEXT.search(m.group(0)):
            continue  # a verify link: any verifier may carry the code
        host = host_of(m.group(0))
        if host and not host.endswith(NEUTRAL_SUFFIXES):
            out.append(Seen(host, "link", quote(text, m.start(), m.end())))
    for c in ctx.doc.contacts:
        if c.kind == "email" and "@" in c.value:
            out.append(Seen(c.value.rsplit("@", 1)[1].lower(), "email", Evidence(quote=c.value)))
        elif c.kind == "link" and host_of(c.value):
            out.append(Seen(host_of(c.value), "link", Evidence(quote=c.value)))
    if ctx.proof and ctx.proof.iss:
        out.append(Seen(ctx.proof.iss, "signature", Evidence(quote=f"Signed by {ctx.proof.iss}")))
    unique, keys = [], set()
    for s in out:
        if (s.host, s.evidence.quote) not in keys:
            keys.add((s.host, s.evidence.quote))
            unique.append(s)
    return unique


def label(host: str) -> str:
    """`careers.wipro-hr.co.in` -> `wipro-hr`."""
    return registrable(host).split(".", 1)[0]


# ---- brand_impersonation ------------------------------------------------------------------------

# Product names after a brand are not an employer: "Google Meet", "Microsoft Teams", "Amazon Pay".
PRODUCTS = (
    r"(?!(?i:\s+(?:meet|teams|forms?|drive|docs|sheets|pay|cloud|azure|office|excel|word|outlook|"
    r"web services|aws|prime|gift|vouchers?|play|chrome|classroom|maps|translate|lens|search|ads|analytics|"
    r"certified|certification|scholarship)\b))"
)
EMPLOYER = rx(
    r"\b(?:offer\w*|appoint\w*|join\w*|selected|selection|position|role|employ\w*|recruit\w*|hiring|hire|hr|"
    r"careers?|intern\w*|welcome|on behalf of|onboard\w*|vacanc\w*|opening|placement|interview\w*|candidate|"
    r"salary|ctc|stipend|package|limited|ltd|pvt|private)\b"
)
NOT_EMPLOYER = rx(
    r"\b(?:clients?|customers?|partners?|vendors?|certif\w*|courses?|trained on|tools?|products?|platforms?|"
    r"worked at|previously|ex-|former)\b"
)


@dataclass(frozen=True)
class Brand:
    name: str
    domains: tuple[str, ...]
    pattern: re.Pattern[str]
    source: str


def brand_list() -> list[Brand]:
    return [Brand(b["name"], tuple(b["domains"]), name_pattern(b["aliases"]), b["source"]) for b in brands()["brands"]]


def name_pattern(aliases: list[str]) -> re.Pattern[str]:
    """A company's names as one pattern: short all-capital names (IBM, TechM) only in capitals, the rest in any case."""
    parts = []
    for alias in aliases:
        exact = len(alias) <= 5 and alias[:2].isupper()
        parts.append(("" if exact else "(?i:") + re.escape(alias).replace(r"\ ", r"\s+") + ("" if exact else ")"))
    return re.compile(r"(?<![\w.@-])(?:" + "|".join(parts) + r")(?![\w-])" + PRODUCTS)


# "helps companies like Amazon", "trusted by Google and IBM": named as a customer, not as the employer.
CUSTOMER = re.compile(
    r"\b(?:helps?|helping|trusted\s+by|used\s+by|serv(?:e|es|ing)|powers?|powering|(?:customers|clients)\s+(?:like|include|are))\b"
    r"[^.\n]{0,80}\Z",
    re.IGNORECASE,
)


def employer_mention(
    text: str, pattern: re.Pattern[str], head_end: int | None = None, limit: int | None = None
) -> Evidence | None:
    """Where `pattern` names the employer: in the letterhead, or in a sentence about the job. With `limit`, only
    that many mentions are looked at, for names that come from someone else's file."""
    if head_end is None:
        head_end = len("\n".join(text.splitlines()[:3]))
    for n, m in enumerate(pattern.finditer(text)):
        if limit is not None and n >= limit:
            return None
        s, e = sentence_at(text, m.start())
        sentence = text[s:e]
        if NOT_EMPLOYER.search(sentence) or CUSTOMER.search(text, s, m.start()):
            continue
        if m.start() < head_end or EMPLOYER.search(sentence):
            return quote(text, m.start(), m.end())
    return None


def brands_named(text: str) -> list[tuple[Brand, Evidence]]:
    """Brands named as the employer: in the letterhead, or in a sentence about the job."""
    found = []
    head_end = len("\n".join(text.splitlines()[:3]))
    for brand in brand_list():
        mention = employer_mention(text, brand.pattern, head_end)
        if mention:
            found.append((brand, mention))
    return found


def official(host: str, brand: Brand) -> bool:
    return within(host, list(brand.domains)) or site(host) in brand.domains


def same_name(host: str, brand: Brand) -> bool:
    """`wipro.in` for Wipro: the same name on another ending, which may or may not be theirs."""
    return any(label(host) == label(d) for d in brand.domains)


@register
def brand_impersonation(ctx: Context) -> CheckResult:
    cid, title = "brand_impersonation", "Big company name, other domain"
    named = brands_named(ctx.text)
    if not named:
        return result(cid, title, Status.NOT_APPLICABLE, reason="The offer doesn't name a company on OfferSeal's list.")
    seen = offer_domains(ctx)
    serious, caution, ok = [], [], []
    for brand, _mention in named:
        listed = ", ".join(brand.domains)
        for s in seen:
            if official(s.host, brand):
                ok.append(f"{s.host} is one of {brand.name}'s domains.")
            elif same_name(s.host, brand):
                caution.append(_with_note(s.evidence, f"names {brand.name}, but {s.host} isn't on its list ({listed})"))
            else:
                serious.append(_with_note(s.evidence, f"names {brand.name}, but {brand.name} hires from {listed}"))
    why = (
        "Big companies send offers only from their own domains, and many say so on their websites. An offer that "
        "uses a big company's name but comes from another address, Gmail included, is the most common fake offer."
    )
    if serious or caution:
        severity = Severity.SERIOUS if serious else Severity.CAUTION
        return result(cid, title, Status.WARNING, severity=severity, why=why, evidence=(serious + caution)[:8])
    if not seen:
        names = ", ".join(b.name for b, _ in named)
        return result(cid, title, Status.PASSED, notes=[f"Names {names}, but gives no email or link to compare."])
    return result(cid, title, Status.PASSED, notes=list(dict.fromkeys(ok))[:4])


def _with_note(ev: Evidence, note: str) -> Evidence:
    return ev.model_copy(update={"note": note})


# ---- lookalike_domain ---------------------------------------------------------------------------

# `wiprojobs`, `amazonhiring`: a company name glued to a hiring word. Other glued names (`amazonaws`,
# `googleusercontent`) are often the company's own services, so only hiring words count.
HIRING_WORDS = re.compile(
    r"(?:careers?|jobs?|hr|hiring|recruit\w*|talent|offers?|interns?\w*|apply|onboard\w*|joining|india|official)+"
)
_CONFUSABLE = str.maketrans({"0": "o", "1": "l", "i": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "-": ""})


def skeleton(name: str) -> str:
    return name.lower().replace("rn", "m").replace("vv", "w").translate(_CONFUSABLE)


def one_edit(a: str, b: str) -> bool:
    """True when `a` and `b` differ by exactly one letter added, removed or changed."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1 :] or (len(a) == len(b) and a[i + 1 :] == b[i + 1 :])


def imitates(host: str, real: str) -> str | None:
    """Why `host` looks like the official domain `real`, or None."""
    if within(host, [real]):
        return None
    mine, theirs = label(host), label(real)
    if mine == theirs:
        return None  # same name, other ending: brand_impersonation's caution covers it
    if host.startswith(real + ".") or f".{real}." in f".{host}":
        return f"{host} starts with {real} but is really on {registrable(host)}"
    if len(theirs) >= 4 and (
        theirs in mine.split("-") or (theirs in mine and HIRING_WORDS.fullmatch(mine.replace(theirs, "", 1)))
    ):
        return f"{registrable(host)} uses the name {theirs} but isn't {real}"
    if skeleton(mine) == skeleton(theirs) or (len(theirs) >= 6 and one_edit(mine, theirs)):
        return f"{registrable(host)} looks like {real}, but it's a different domain"
    return None


@register
def lookalike_domain(ctx: Context) -> CheckResult:
    cid, title = "lookalike_domain", "Look-alike domains"
    seen = offer_domains(ctx)
    if ctx.company_domain and all(s.host != ctx.company_domain for s in seen):
        seen.append(Seen(ctx.company_domain, "website", Evidence(quote=ctx.company_domain)))
    free = load("free_mail")
    hosts = [s for s in seen if registrable(s.host) not in free]
    if not hosts:
        return result(cid, title, Status.NOT_APPLICABLE, reason="No email domain or link to compare.")
    evidence = []
    for s in hosts:
        for brand in brand_list():
            if official(s.host, brand):
                break
            why = next((w for d in brand.domains if (w := imitates(s.host, d))), None)
            if why:
                evidence.append(_with_note(s.evidence, why))
                break
    return warn_or_pass(
        cid,
        title,
        evidence,
        Severity.SERIOUS,
        'Scammers register domains that look like a big company\'s: its name with "-careers" or "hr" added, or '
        "one letter swapped, so a quick glance shows the right name. The company itself doesn't use them.",
        f"No look-alike of a listed company's domain among: {', '.join(sorted({registrable(s.host) for s in hosts}))}.",
    )


# ---- company_ids --------------------------------------------------------------------------------

CIN = re.compile(r"\b([LU])(\d{5})([A-Z]{2})(\d{4})([A-Z]{3})(\d{6})\b")
CIN_LABELLED = re.compile(r"\bCIN\b(?:\s*(?:No\.?|Number))?\s*[:.\-]?\s*([A-Z0-9]{12,30})\b")
GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]{3}\b")
GSTIN_LABELLED = re.compile(r"\bGST(?:IN)?\b(?:\s*(?:No\.?|Number))?\s*[:.\-]?\s*([0-9A-Z]{12,18})\b")
PAN = re.compile(r"\bPAN\b(?:\s*(?:No\.?|Number))?\s*[:.\-]?\s*([A-Z0-9]{8,12})\b")
OWNERSHIP = {
    "PTC": "a private company",
    "PLC": "a public company",
    "OPC": "a one-person company",
    "FTC": "a subsidiary of a foreign company",
    "GOI": "a central government company",
    "SGC": "a state government company",
    "NPL": "a not-for-profit company",
}
# GST state codes: https://einvoice1.gst.gov.in/Others/MasterCodes (read 9 Dec 2026).
STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
    "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh",
    "23": "Madhya Pradesh", "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}  # fmt: skip
PLACES = {
    "Karnataka": ("karnataka", "bengaluru", "bangalore", "mysuru", "mysore", "mangaluru"),
    "Maharashtra": ("maharashtra", "mumbai", "pune", "nagpur", "thane", "navi mumbai"),
    "Telangana": ("telangana", "hyderabad", "secunderabad"),
    "Tamil Nadu": ("tamil nadu", "chennai", "coimbatore", "madurai"),
    "Delhi": ("delhi", "new delhi"),
    "Haryana": ("haryana", "gurugram", "gurgaon", "faridabad"),
    "Uttar Pradesh": ("uttar pradesh", "noida", "lucknow", "ghaziabad"),
    "West Bengal": ("west bengal", "kolkata"),
    "Gujarat": ("gujarat", "ahmedabad", "gandhinagar", "surat", "vadodara"),
    "Kerala": ("kerala", "kochi", "thiruvananthapuram", "trivandrum"),
    "Rajasthan": ("rajasthan", "jaipur"),
    "Andhra Pradesh": ("andhra pradesh", "visakhapatnam", "vijayawada"),
    "Madhya Pradesh": ("madhya pradesh", "indore", "bhopal"),
    "Odisha": ("odisha", "bhubaneswar"),
    "Punjab": ("punjab", "mohali", "ludhiana"),
    "Chandigarh": ("chandigarh",),
}


def states_named(text: str) -> set[str]:
    low = text.lower()
    return {state for state, names in PLACES.items() if any(re.search(rf"\b{n}\b", low) for n in names)}


@register
def company_ids(ctx: Context) -> CheckResult:
    cid, title = "company_ids", "Company registration numbers"
    text = ctx.text
    serious: list[Evidence] = []
    caution: list[Evidence] = []
    notes: list[str] = []
    this_year = date.today().year
    seen_any = False

    for m in CIN.finditer(text):
        seen_any = True
        listed, _industry, state, year, kind, _n = m.groups()
        about = f"{'a listed' if listed == 'L' else 'an unlisted'} company, {OWNERSHIP.get(kind, 'type ' + kind)}"
        if int(year) > this_year or int(year) < 1850:
            caution.append(
                quote(text, m.start(), m.end(), f"the CIN says it was registered in {year}, which can't be right")
            )
        elif int(year) >= this_year - 1:
            caution.append(
                quote(text, m.start(), m.end(), f"the CIN says the company was registered in {year}: it's very new")
            )
        notes.append(f"CIN {m.group(0)}: {about}, registered in {state} in {year}.")
    for m in CIN_LABELLED.finditer(text):
        if not CIN.fullmatch(m.group(1)):
            seen_any = True
            caution.append(quote(text, m.start(1), m.end(1), "this doesn't follow the 21-character CIN format"))

    gst_pans = []
    named = states_named(text)
    spans = {m.span(): m.group(0) for m in GSTIN.finditer(text)} | {
        m.span(1): m.group(1) for m in GSTIN_LABELLED.finditer(text)
    }
    for (start, end), value in sorted(spans.items()):
        seen_any = True
        try:
            gstin_mod.validate(value)
        except InvalidChecksum:
            serious.append(
                quote(
                    text,
                    start,
                    end,
                    "the GSTIN's last character (its check digit) is wrong, so it can't be real as written",
                )
            )
            continue
        except ValidationError:
            caution.append(quote(text, start, end, "this doesn't follow the 15-character GSTIN format"))
            continue
        state = STATES.get(value[:2])
        gst_pans.append((value[2:12], start, end))
        notes.append(f"GSTIN {value}: valid check digit, registered in {state or 'code ' + value[:2]}.")
        if state and named and state not in named:
            places = ", ".join(sorted(named))
            caution.append(
                quote(text, start, end, f"the GSTIN is from {state}, but the letter's address is in {places}")
            )
    for m in PAN.finditer(text):
        value = m.group(1)
        seen_any = True
        if not pan_mod.is_valid(value):
            caution.append(quote(text, m.start(1), m.end(1), "this doesn't follow the 10-character PAN format"))
            continue
        for gst_pan, start, end in gst_pans:
            if gst_pan != value:
                caution.append(quote(text, start, end, f"the PAN inside this GSTIN is {gst_pan}, not {value}"))
        notes.append(f"PAN {value}: {pan_mod.info(value)['holder_type'].lower()}.")
    if not seen_any:
        return result(cid, title, Status.NOT_APPLICABLE, reason="No CIN, GSTIN or PAN in the text.")
    if serious or caution:
        return result(
            cid,
            title,
            Status.WARNING,
            severity=Severity.SERIOUS if serious else Severity.CAUTION,
            why="Genuine registration numbers follow fixed formats, and a GSTIN ends in a check digit. Fake letters "
            "often copy a number wrongly or make one up. A very new company can be genuine, but scam companies are "
            "often new. These checks read the numbers only; they don't look the company up.",
            evidence=(serious + caution)[:8],
            notes=notes[:4],
        )
    return result(cid, title, Status.PASSED, notes=notes[:4])


# ---- government_claim ---------------------------------------------------------------------------

GOVERNMENT = [
    rx(
        r"\b(?:govt\.?|government|sarkari|central government|state government)\s+(?:of\s+india\s+)?"
        r"(?:approved\s+|sponsored\s+|backed\s+|authori[sz]ed\s+)?"
        r"(?:internships?|jobs?|naukri|vacanc\w+|recruitment|schemes?|projects?|programmes?|programs?|yojana)\b"
    ),
    rx(
        r"\b(?:aicte|niti aayog|digital india|skill india|startup india|pm|prime minister'?s?|pradhan mantri)\s+"
        r"(?:internships?|schemes?|yojana|recruitment|jobs?|programmes?|programs?)\b"
    ),
    rx(
        r"\b(?:under|by|from|with|for)\s+(?:the\s+)?"
        r"(?:ministry of [a-z &]{3,40}|government of india|govt\.? of india)\b"
    ),
    # "Government of India approved internship", "AICTE certified", "AICTE approved virtual internship"
    rx(
        r"\b(?:government of india|govt\.? of india|government|govt\.?)\s+"
        r"(?:approved|certified|recogni[sz]ed|authori[sz]ed)\b"
    ),
    rx(
        r"\b(?:aicte|ugc|msme|nasscom)[- ](?:approved|certified|recogni[sz]ed)\b(?:\s+\w+){0,2}?\s+"
        r"(?:internships?|programmes?|programs?|courses?|training|certificates?|jobs?)\b|\baicte[- ]certified\b"
    ),
]
# Not a claim: advice pointing to the real portals, a college's own approval ("an AICTE approved institute"),
# a startup's registration, and course credits "as per AICTE guidelines".
GOVERNMENT_NOT = rx(
    r"\b(?:approved|affiliated|recogni[sz]ed|accredited)\b[^.\n]{0,25}\b(?:institutes?|institutions?|colleges?|"
    r"universit\w+|startups?|dpiit)\b|\b(?:institutes?|institutions?|colleges?|universit\w+)\b[^.\n]{0,25}\b"
    r"(?:approved|affiliated|recogni[sz]ed|accredited)\b|\bregistered under\b|\budyam\b|\bas per\b[^.\n]{0,40}"
    r"\bguidelines\b|aicte-india\.org|\.gov\.in|\.nic\.in"
)


@register
def government_claim(ctx: Context) -> CheckResult:
    return warn_or_pass(
        "government_claim",
        "Government or AICTE claims",
        scan(ctx.text, GOVERNMENT, unless=GOVERNMENT_NOT),
        Severity.CAUTION,
        "Fake offers often claim a government, ministry or AICTE link to look official. Real government "
        "internships are listed on official portals and never charge a fee. Check the claim at "
        "factcheck.pib.gov.in (PIB Fact Check) or internship.aicte-india.org.",
        "No claim of a government or AICTE link found.",
    )


# ---- missing_identity ---------------------------------------------------------------------------

FORMAL = [
    rx(
        r"\b(?:offer letter|letter of (?:offer|appointment|intent)|appointment letter|"
        r"offer of (?:employment|internship)|"
        r"(?:we are|i am) (?:pleased|happy|delighted|glad) to (?:offer|inform|appoint|confirm))\b"
    )
]
ADDRESS = rx(
    r"\b(?:road|street|floor|nagar|sector|tower|building|bldg|plot|layout|marg|colony|sez|tech park|it park|"
    r"pin ?code)\b|\brd\.|[-–]\s?[1-9]\d{5}\b"
)
REGISTRATION = rx(r"\b(?:cin|gstin|gst no|llpin|udyam|registration (?:no|number))\b")


@register
def missing_identity(ctx: Context) -> CheckResult:
    cid, title = "missing_identity", "Company details in the letter"
    text = ctx.text
    formal = scan(text, FORMAL)
    if not formal:
        return result(cid, title, Status.NOT_APPLICABLE, reason="This doesn't read like a formal offer letter.")
    free = load("free_mail")
    # The sender of an uploaded email file is a contact, not part of the text: count it too.
    addresses = [m.group(0) for m in EMAIL.finditer(text)]
    addresses += [c.value for c in ctx.doc.contacts if c.kind == "email"]
    company_email = any(a.rpartition("@")[2].lower() not in free for a in addresses)
    has = {
        "address": bool(ADDRESS.search(text)),
        "website": bool(links(text)) or company_email or bool(ctx.company_domain),
        "registration number": bool(REGISTRATION.search(text) or CIN.search(text) or GSTIN.search(text)),
    }
    if any(has.values()):
        return result(
            cid, title, Status.PASSED, notes=[f"Gives a company {', '.join(k for k, v in has.items() if v)}."]
        )
    return result(
        cid,
        title,
        Status.WARNING,
        severity=Severity.CAUTION,
        why="A real offer letter says who the company is: an office address, a website or a registration number such "
        "as a CIN or GSTIN. A letter with none of them can't be traced back to anyone.",
        evidence=[_with_note(formal[0], "no company address, website or registration number anywhere in the letter")],
    )


# ---- pdf_metadata (information only) ------------------------------------------------------------

DESIGN_TOOLS = ("canva", "adobe express", "visme", "vistacreate", "crello", "fotor", "pixlr")
ONLINE_EDITORS = ("ilovepdf", "smallpdf", "sejda", "pdfescape", "pdffiller", "pdf2go", "docfly", "sodapdf")


def _plain_dt(value: datetime) -> datetime:
    return value.replace(tzinfo=None)


@register
def pdf_metadata(ctx: Context) -> CheckResult:
    cid, title = "pdf_metadata", "PDF file details"
    info = ctx.doc.pdf
    if info is None or not any((info.producer, info.creator, info.created, info.modified)):
        return result(cid, title, Status.NOT_APPLICABLE, reason="Not a PDF, or the PDF keeps no details.")
    notes = []
    made_with = " / ".join(dict.fromkeys(v for v in (info.creator, info.producer) if v))
    low = made_with.lower()
    if any(t in low for t in DESIGN_TOOLS):
        notes.append(f"Made with an online design tool ({made_with}). Many genuine small companies use these too.")
    elif any(t in low for t in ONLINE_EDITORS):
        notes.append(f"Passed through an online PDF editor ({made_with}).")
    elif made_with:
        notes.append(f"Made with {made_with}.")
    if info.created and info.modified:
        gap = _plain_dt(info.modified) - _plain_dt(info.created)
        if gap.days >= 1:
            notes.append(
                f"Changed on {info.modified:%d %b %Y}, {gap.days} days after it was made on {info.created:%d %b %Y}."
            )
    elif info.created:
        notes.append(f"Made on {info.created:%d %b %Y}.")
    notes.append("This is shown for information only and is never a warning on its own.")
    return result(cid, title, Status.PASSED, notes=notes)


# ---- email_auth ---------------------------------------------------------------------------------


def auth_values(header: str, method: str) -> list[str]:
    return [v.lower() for v in re.findall(rf"\b{method}\s*=\s*([a-z]+)", header, re.IGNORECASE)]


@register
def email_auth(ctx: Context) -> CheckResult:
    cid, title = "email_auth", "Email sender checks"
    mail = ctx.doc.email
    if mail is None:
        return result(cid, title, Status.NOT_APPLICABLE, reason="Only for email files or pasted email source.")
    sender = (mail.sender or "").rsplit("@", 1)[-1]
    problems: list[Evidence] = []
    if mail.reply_to and sender and site(mail.reply_to.rsplit("@", 1)[-1]) != site(sender):
        problems.append(
            Evidence(
                quote=f"Reply-To: {mail.reply_to}", note=f"replies go to another domain than the sender's ({sender})"
            )
        )
    header = mail.auth_results or ""
    spf, dkim, dmarc = (auth_values(header, m) for m in ("spf", "dkim", "dmarc"))
    summary = f"spf={'/'.join(spf) or 'none'}; dkim={'/'.join(dkim) or 'none'}; dmarc={'/'.join(dmarc) or 'none'}"
    if "fail" in dmarc:
        problems.append(
            Evidence(quote=summary, note=f"DMARC failed: {sender or 'the sender'} doesn't vouch for this email")
        )
    elif {"fail", "softfail"} & set(spf) and "pass" not in dkim:
        problems.append(Evidence(quote=summary, note="SPF failed and there's no valid DKIM signature"))
    elif "fail" in dkim and "pass" not in dkim:
        problems.append(Evidence(quote=summary, note="the DKIM signature doesn't match"))
    why = (
        "Mail servers record whether an email really came from the domain it claims (SPF, DKIM, DMARC). A failure, or "
        "replies sent to a different domain, means the sender may be pretending. Passing only proves the email came "
        "from that domain, not that the domain belongs to the company."
    )
    if problems:
        return result(cid, title, Status.WARNING, severity=Severity.CAUTION, why=why, evidence=problems)
    if not header:
        return result(
            cid,
            title,
            Status.UNVERIFIED,
            reason="The email has no Authentication-Results header. Forwarded emails and copied text lose it.",
        )
    return result(
        cid, title, Status.PASSED, notes=[f"The receiving mail server recorded {summary} for {sender or 'the sender'}."]
    )
