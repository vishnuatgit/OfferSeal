"""The warning-sign checks that read the offer's words. Each quotes the sentence that triggered it."""

from __future__ import annotations

import re
from bisect import bisect_right

from offerseal.checks import Context, quote, register, result, scan, warn_or_pass
from offerseal.data import load
from offerseal.report import CheckResult, Evidence, Severity, Status
from offerseal.text import AMOUNT, EMAIL, PHONE, host_of, links, sentence_at

IC = re.IGNORECASE


def rx(pattern: str, flags: int = IC) -> re.Pattern[str]:
    return re.compile(pattern, flags)


# ---- shared helpers -------------------------------------------------------------------------------

CONTACT_WORDS = rx(
    r"\b(?:from|reply|replies|contact|write|send|sent|mail us|email us|e-mail us|mail me|email me|e-mail me|"
    r"reach|submit|forward|revert|"
    r"queries|questions|recruit\w*|hr|whatsapp|call|message|ping|sms|helpline|bhej\w*)\b"
)
HEADER_LINE = rx(r"^[ \t]*(?:from|reply-to|sender)[ \t]*:", IC | re.M)
RECIPIENT_LINE = rx(r"^[ \t]*(?:to|cc|bcc)[ \t]*:", IC | re.M)


def contact_matches(text: str, pattern: re.Pattern[str]) -> list[re.Match[str]]:
    """Emails or numbers given as a way to reach the sender, not the candidate's own details."""
    out = []
    # Lines and sentences are each read once, however many matches they hold (a pasted list of 10,000 emails
    # would otherwise be read 10,000 times).
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    lines: dict[int, tuple[bool, bool]] = {}
    about_contact: dict[tuple[int, int], bool] = {}
    for m in pattern.finditer(text):
        i = bisect_right(starts, m.start()) - 1
        if i not in lines:
            line = text[starts[i] : starts[i + 1] - 1 if i + 1 < len(starts) else len(text)]
            lines[i] = (bool(RECIPIENT_LINE.match(line)), bool(HEADER_LINE.match(line)))
        recipient, header = lines[i]
        if recipient:
            continue
        span = sentence_at(text, m.start())
        if span not in about_contact:
            about_contact[span] = bool(CONTACT_WORDS.search(text[span[0] : span[1]]))
        if header or about_contact[span]:
            out.append(m)
    return out


def contact_emails(text: str) -> list[re.Match[str]]:
    return contact_matches(text, EMAIL)


def contact_phones(text: str) -> list[re.Match[str]]:
    return contact_matches(text, PHONE)


# ---- fee_request ----------------------------------------------------------------------------------

PAY_VERB = r"(?:pay|paid|deposit|transfer|send|remit|jama|bhej\w*|bhar\w*|credit (?:it|the amount))"
FEE_TERM = rx(r"\b(?:fees?|charges?|deposit|refundable|paise|paisa)\b")
FEE_AMOUNT = rx(AMOUNT.pattern)
FEE_PURPOSE = rx(
    r"\b(?:registration|training|joining|onboarding|kit|verification|processing|security|laptop|uniform|"
    r"id card|certificate|interview|confirmation|application|seat booking)\b[^.\n]{0,50}?(?:" + AMOUNT.pattern + r")"
)
FEE_NOT = rx(
    r"\b(?:no|not|never|zero|nil|without|free of|nahi|nahin)\b[^.\n]{0,40}\b(?:fees?|charges?|cost|payment|"
    r"deposit|money|amount|paise|pay|buy|purchase)\b|\bfree of (?:cost|charge)\b|"
    r"\b(?:do|does|will|shall) not (?:charge|ask)|"
    r"\b(?:don't|won't|never) (?:charge|ask)|\bno need to pay\b|\bneed not pay\b|\breimburs\w*|\bstipend\b|\bsalary\b|"
    r"\bctc\b|\ballowance\b|\bbonus\b|\bper (?:month|annum)\b|\bwe will pay\b|\byou will (?:receive|be paid)\b|"
    r"\b(?:company|we|employer|organi[sz]ation|firm)\s+(?:will|shall|would)\s+(?:also\s+)?(?:pay|reimburse|transfer|"
    r"send|bear)\b|\bpay(?:s|ing)?\s+you\b|\b(?:borne|covered|paid|sponsored)\s+by\s+(?:the\s+)?(?:company|us|"
    r"employer|organi[sz]ation)\b|\b(?:medical|health|group|life|accident|term)\s+insurance\b|\bmediclaim\b"
)


# "Pay Rs 999 for processing", "transfer Rs 4,999 as onboarding amount", "299 rupaye UPI karo".
PAY_AMOUNT = rx(r"\b(?:pay|transfer|send|deposit|remit|bhej\w*|jama kar\w*)\b[^.\n]{0,30}(?:" + AMOUNT.pattern + r")")
UPI_AMOUNT = rx(
    # "send 499 on GPay": a bare number, sent to a payment app
    r"\b(?:send|pay|transfer|deposit)(?:ing)?\s{1,3}(?:rs\.?\s?|₹\s?)?\d{2,6}\b[^.\n]{0,20}"
    r"\b(?:upi|gpay|google pay|phonepe|paytm)\b|"
    r"(?:" + AMOUNT.pattern + r")[^.\n]{0,25}\b(?:upi|gpay|google pay|phonepe|paytm)\b|"
    r"\b(?:gpay|google pay|phonepe|paytm)\b[^.\n]{0,25}(?:" + AMOUNT.pattern + r")"
)
BUY = rx(
    r"\b(?:buy|purchase|kharid\w*)\b[^.\n]{0,30}\b(?:starter kit|kit|course|training|package|membership|id card)\b"
)
# Overseas job scams: "Visa processing and medical charges 15000 only".
OVERSEAS = rx(
    r"\b(?:visa|medical|air ?tickets?|emigration|agent|documentation)\b[^.\n]{0,25}\b(?:fees?|charges?|cost)\b"
)
NUMBER_ONLY = rx(r"\b(?<![\d,])\d[\d,]{2,15}\s?(?:/-)?\s?only\b")
# Devanagari (no \b: vowel signs are not word characters in Python's regex).
DEV_FEE = re.compile(r"फीस|शुल्क|जमा\s*कर|भुगतान")
DEV_FEE_NOT = re.compile(r"(?:कोई|बिना)\s*(?:फीस|शुल्क)|(?:फीस|शुल्क)\s*नहीं|निःशुल्क|मुफ्त|वेतन")
DEV_FEE_ALSO = re.compile(AMOUNT.pattern + r"|भेज|₹|\d{2,}", re.IGNORECASE)


def _one_per_sentence(text: str, evidence: list[Evidence]) -> list[Evidence]:
    seen, out = set(), []
    for ev in sorted(evidence, key=lambda ev: ev.start or 0):
        span = sentence_at(text, ev.start or 0)
        if span not in seen:
            seen.add(span)
            out.append(ev)
    return out


# A fee named with its amount ("Registration fee Rs 1,499", "Rs 499 processing charges") is a fee even when the
# sentence also mentions pay ("refundable after first salary"): only saying there is no fee cancels it.
FEE_KIND = (
    r"(?:registration|processing|joining|training|kit|security|verification|onboarding|activation|application|"
    r"enrol(?:l)?ment|admission|id card|uniform)"
)
FEE_NAMED = rx(
    r"\b" + FEE_KIND + r"\s+(?:fees?|charges?|amount|deposit)\b[^.\n]{0,25}?(?:₹|\brs\.?|\binr\b|\brupees\b)\s?\d|"
    r"(?:₹|\brs\.?|\binr\b)\s?\d[\d,]{0,12}(?:/-)?\s+(?:as\s+)?(?:a\s+|the\s+)?"
    + FEE_KIND
    + r"\s+(?:fees?|charges?|amount|"
    r"deposit)\b"
)
FEE_NEGATED = rx(
    r"\b(?:no|not|never|zero|nil|without|free of|nahi|nahin)\b[^.\n]{0,40}\b(?:fees?|charges?|cost|payment|"
    r"deposit|money|amount|paise|pay|buy|purchase)\b|\bfree of (?:cost|charge)\b|\b(?:do|does|will|shall) not "
    r"(?:charge|ask)|\b(?:don't|won't|never) (?:charge|ask)|\bno need to pay\b|\bneed not pay\b|\breimburs\w*|"
    r"\b(?:borne|covered|paid|sponsored)\s+by\s+(?:the\s+)?(?:company|us|employer|organi[sz]ation)\b"
)


def fee_evidence(text: str) -> list[Evidence]:
    also = rx(AMOUNT.pattern + "|" + r"\b" + PAY_VERB + r"\b|" + NUMBER_ONLY.pattern)
    return _one_per_sentence(
        text,
        scan(text, [FEE_TERM, OVERSEAS], unless=FEE_NOT, also=also)
        + scan(text, [FEE_NAMED], unless=FEE_NEGATED)
        + scan(text, [FEE_PURPOSE, PAY_AMOUNT, UPI_AMOUNT, BUY], unless=FEE_NOT)
        + scan(text, [DEV_FEE], unless=DEV_FEE_NOT, also=DEV_FEE_ALSO),
    )


@register
def fee_request(ctx: Context) -> CheckResult:
    return warn_or_pass(
        "fee_request",
        "Money asked of the candidate",
        fee_evidence(ctx.text),
        Severity.SERIOUS,
        "Genuine employers do not charge candidates for registration, training, kits or deposits. "
        "A fee, even a 'refundable' one, is the most common sign of a job scam in India.",
        "No request for a fee or deposit found.",
    )


# ---- easy_money -----------------------------------------------------------------------------------

EARN = r"(?:earn\w*|kama\w*|income|make)"
PER_DAY = r"(?:per day|a day|/day|daily|every day|per week|weekly|roz|rozana|har din)"
TASKS = [
    # "Like YouTube videos and earn Rs 50 per video", "rate hotels", "review products", "prepaid tasks"
    rx(
        r"\b(?:subscribe|follow|rate|review|rating|watch)\w*\b[^.\n]{0,40}\b(?:videos?|youtube|posts?|pages?|"
        r"products?|hotels?|restaurants?|apps?|movies?|channels?|reels?)\b"
    ),
    # "like our videos", but not "companies like Example build apps" or "you'd like to build products"
    rx(
        r"(?<!would )(?<!'d )(?<!\u2019d )\blik(?:e|es|ed|ing)\b(?!\s+to\b)\s+(?:[^.\n]{0,30}\b)?(?:videos?|"
        r"youtube|posts?|pages?|channels?|reels?)\b"
    ),
    rx(r"\bper\s+(?:like|video|task|review|rating|click|post|follow)\b"),
    rx(
        r"\b(?:prepaid|merchant|premium|vip)\s+tasks?\b|\b(?:recharge|deposit|top[- ]?up)\b[^.\n]{0,40}\b(?:unlock|"
        r"tasks?|commission|withdraw\w*)\b|\bunlock\b[^.\n]{0,30}\b(?:commission|earnings?|withdraw\w*)\b"
    ),
]
# Money for the person doing it. Whole words: "learn more" is not "earn", and "a payments app" is not a payment.
TASK_ALSO = rx(
    r"\b(?:earn\w*|kama\w*|income)\b|\bmake\s+(?:money|\d)|\bpaid\b|\bcommission\b|\bpay(?:out|ment)?\b|"
    + AMOUNT.pattern
)
EASY = [
    # "Earn Rs 3000-8000 daily", "earn 5000 daily", "Rs 800-1500 daily kamaiye"
    rx(r"\b" + EARN + r"\b[^.\n]{0,40}\d[\d,]{0,15}[^.\n]{0,25}\b" + PER_DAY + r"\b"),
    rx(r"(?<![\d,])\d[\d,]{0,15}\s?(?:-|to|se)\s?\d[\d,]{0,15}\s?(?:rs\.?|rupees|/-)?\s{0,3}" + PER_DAY + r"\b"),
    rx(r"\b(?:no|zero|bina|without)\s+(?:any\s+)?investment\b"),
    rx(r"\bghar\s+baithe\b|\bdaily\s+(?:payout|payment|income|earning)s?\b"),
]
EASY_NOT = rx(r"\bstipend\b|\bsalary\b|\bctc\b|\bper (?:month|annum)\b")

# Too good to be true: simple work (data entry, typing jobs) offered at a monthly pay few such jobs reach.
SIMPLE_WORK = rx(
    r"\bdata[- ]entry\b|\btyping\s+(?:jobs?|work)\b|\bsimple\s+typing\b|\bcopy[- ]?paste\s+(?:jobs?|work)\b|"
    r"\bform[- ]filling\b|\bcaptcha\s+(?:entry|typing|jobs?|work)\b|\bsms[- ]sending\b|\bad[- ]posting\b"
)
PER_MONTH = rx(r"\bper\s+month\b|/\s?(?:month|mo)\b|\ba\s+month\b|\bmonthly\b")
# Rupee amounts only: "Rs 45,000", "80,000" (Indian or Western commas), "45k"; never a bare phone number.
MONTH_AMOUNT = rx(r"(?:₹|\brs\.?|\binr)\s?(\d[\d,]{0,9})|(?<![\d,])(\d{1,3}(?:,\d{2,3})+)(?![\d,])|\b(\d{2,3})\s?k\b")
HIGH_MONTHLY = 40_000  # rupees a month; a fresher's data-entry job pays far less


SKILLED_ROLE = rx(
    r"\b(?:engineers?|developers?|analysts?|managers?|designers?|scientists?|consultants?|architects?|accountants?|"
    r"specialists?)\b"  # not "executive", "associate" or "intern": "data entry executive" is still data entry
)


def simple_work_pay(text: str) -> list[Evidence]:
    """Simple work in the same sentence as the pay, or as the job itself (named in the opening, with no skilled
    role there: "Software engineer ... you will also do data entry" is not a data-entry job)."""
    head = text[:300]
    job = None if SKILLED_ROLE.search(head) else SIMPLE_WORK.search(head)
    found, seen = [], set()
    for m in PER_MONTH.finditer(text):
        start, end = sentence_at(text, m.start())
        if (start, end) in seen:  # each sentence once, however often it says "monthly"
            continue
        seen.add((start, end))
        work = SIMPLE_WORK.search(text, start, end) or job
        if not work:
            continue
        top = 0
        for a in MONTH_AMOUNT.finditer(text, start, end):
            raw, kilo = (a.group(1) or a.group(2) or "").replace(",", ""), a.group(3)
            top = max(top, int(kilo) * 1000 if kilo else int(raw) if raw.isdigit() else 0)
        if top >= HIGH_MONTHLY:
            found.append(quote(text, m.start(), m.end(), note=f"for {work.group(0).lower()} work"))
    return _one_per_sentence(text, found)


@register
def easy_money(ctx: Context) -> CheckResult:
    title = "Easy money or paid tasks"
    tasks = scan(ctx.text, TASKS, unless=EASY_NOT, also=TASK_ALSO)
    if tasks:
        return result(
            "easy_money",
            title,
            Status.WARNING,
            severity=Severity.SERIOUS,
            why="Being paid to like videos, rate hotels or review products is how task scams start: small payouts "
            "first, then a 'deposit' or 'recharge' to unlock bigger tasks or your commission, which never comes.",
            evidence=_one_per_sentence(ctx.text, tasks + scan(ctx.text, EASY, unless=EASY_NOT))[:8],
        )
    easy, pay = scan(ctx.text, EASY, unless=EASY_NOT), simple_work_pay(ctx.text)
    why = (
        "Promises of thousands of rupees a day from home, with no investment and no interview, are how many "
        "work-from-home scams find people. Real jobs state a monthly salary or stipend."
    )
    if pay:
        why = (
            "Simple work such as data entry or typing rarely pays this much, least of all to freshers. Pay that is "
            "too good to be true is how many work-from-home scams find people. "
            + ("Promises of easy daily money are another such sign." if easy else "")
        ).strip()
    return warn_or_pass(
        "easy_money",
        title,
        _one_per_sentence(ctx.text, easy + pay),
        Severity.CAUTION,
        why,
        "No promise of easy daily money, paid tasks or unusually high pay for simple work found.",
    )


# ---- payment_details ------------------------------------------------------------------------------

UPI_HANDLES = (
    "okaxis|okhdfcbank|okicici|oksbi|ybl|ibl|axl|paytm|apl|upi|pthdfc|ptsbi|ptyes|ptaxis|yapl|ikwik|"
    "freecharge|jupiteraxis|fbl|kotak|icici|sbi|hdfcbank|axisbank|axisb|pnb|boi|barodampay|unionbank|"
    "idfcbank|indus|federal|timecosmos|waaxis|waicici|wahdfcbank|wasbi|abfspay|naviaxis|superyes"
)
PAYMENT = [
    rx(r"(?<![a-z0-9._-])[a-z0-9_][a-z0-9._-]{1,63}@(?:" + UPI_HANDLES + r")\b(?!\.[a-z])"),
    rx(r"\bupi\s{0,3}(?:id|address)?\s{0,3}[:\-]?\s{0,3}[a-z0-9._-]{2,64}@[a-z]{2,24}\b(?!\.[a-z])"),
    rx(r"\b(?:a/?c|account)\s*(?:no\.?|number|#)?\s*[:\-]?\s*\d[\d \-]{7,20}\d\b"),
    rx(r"\bupi://\S+"),
    rx(r"\b(?:scan|use)\b[^.\n]{0,30}\bqr\b[^.\n]{0,40}\b(?:pay|payment|fees?|deposit|amount)\b"),
]
IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
BANK_WORDS = rx(r"\b(?:ifsc|bank|a/?c|account|beneficiary)\b")


@register
def payment_details(ctx: Context) -> CheckResult:
    evidence = scan(ctx.text, PAYMENT) + scan(ctx.text, [IFSC], also=BANK_WORDS)
    for m in links(ctx.text):
        if host_of(m.group(0)) in load("payment_hosts"):
            evidence.append(quote(ctx.text, m.start(), m.end(), "a payment-collection link"))
    seen, unique = set(), []
    for ev in sorted(evidence, key=lambda ev: ev.start or 0):
        if ev.quote not in seen:
            seen.add(ev.quote)
            unique.append(ev)
    return warn_or_pass(
        "payment_details",
        "Payment details inside an offer",
        unique,
        Severity.SERIOUS,
        "An offer letter has no reason to carry a UPI ID, a bank account, an IFSC or a payment link. "
        "These are where scammers ask for the money.",
        "No UPI ID, bank account or payment link found.",
    )


# ---- sensitive_request ----------------------------------------------------------------------------

ASK = (
    r"(?:share|send|provide|tell|give|forward|enter|submit|upload|reply with|mention|bhej\w*|bata\w*|"
    r"de do|dijiye|dena)"
)
# What scammers ask for: OTPs, PINs, passwords, card details.
BANK_SECRETS = (
    r"(?:otp|one[- ]time password|upi pin|atm pin|m-?pin|\bpin\b|cvv|passwords?|net ?banking (?:login|credentials|"
    r"id|password)|login credentials|card (?:number|details))"
)
SECRET_ASK = rx(r"\b" + ASK + r"\b[^.\n]{0,50}" + BANK_SECRETS + r"|" + BANK_SECRETS + r"[^.\n]{0,40}\b" + ASK + r"\b")
# "Share this code with our HR on call": an OTP by another name.
CODE_ASK = rx(
    r"\b(?:share|tell|read out|send|forward|give|bata\w*)\b[^.\n]{0,25}\b(?:this|the|that|your)\s+(?:\d[- ]digit\s+)?"
    r"(?:verification\s+|joining\s+|activation\s+|security\s+)?code\b"
)
CODE_CONTEXT = rx(r"\b(?:call|hr|phone|sms|receiv\w*|activat\w*|verif\w*|whatsapp|otp)\b")
DEV_SECRET = re.compile(r"(?:ओटीपी|OTP|पिन|पासवर्ड)[^।.\n]{0,30}(?:बताएं|बताइए|बताओ|भेजें|भेजिए|भेजो|शेयर|दें|दीजिए)")
NEGATION = rx(r"\b(?:never|do not|don't|dont|not|mat|nahi|nahin|won't|will not|no one|nobody)\b")
ID_ASK = [
    rx(r"\b" + ASK + r"\b[^.\n]{0,60}\b(?:aadhaa?r|pan card|pan number|passport|voter id)\b"),
    rx(r"\b(?:aadhaa?r|pan card|pan number|passport|voter id)\b[^.\n]{0,60}\b" + ASK + r"\b"),
    re.compile(r"\b(?:send|share|upload|submit)\b[^.\n]{0,60}\bPAN\b"),
]
AFTER_JOINING = rx(
    r"\b(?:on (?:your |the )?(?:date of |day of )?joining|joining day|first day|after (?:you )?join\w*|"
    r"during onboarding|onboarding (?:formalities|process|documents)|post[- ]joining|background verification|"
    r"joining formalities)\b"
)


@register
def sensitive_request(ctx: Context) -> CheckResult:
    title = "Asks for secrets or identity documents"
    secrets = _one_per_sentence(
        ctx.text,
        scan(ctx.text, [SECRET_ASK, DEV_SECRET], unless=NEGATION)
        + scan(ctx.text, [CODE_ASK], unless=NEGATION, also=CODE_CONTEXT),
    )
    if secrets:
        return result(
            "sensitive_request",
            title,
            Status.WARNING,
            severity=Severity.SERIOUS,
            why="No employer ever needs your OTP, PIN, CVV or banking password. Sharing one lets someone take "
            "money from your account.",
            evidence=secrets,
        )
    ids = [] if AFTER_JOINING.search(ctx.text) else scan(ctx.text, ID_ASK, unless=NEGATION)
    return warn_or_pass(
        "sensitive_request",
        title,
        ids,
        Severity.CAUTION,
        "Copies of Aadhaar or PAN are normally collected after you join, during onboarding. Asked for before "
        "any interview, they can be misused for loans or SIM cards in your name.",
        "No request for OTPs, PINs, passwords or early identity documents found.",
    )


# ---- free_mail_sender -----------------------------------------------------------------------------


@register
def free_mail_sender(ctx: Context) -> CheckResult:
    free = load("free_mail")
    evidence = [
        quote(ctx.text, m.start(), m.end(), f"{m.group(1).lower()} is a free email service")
        for m in contact_emails(ctx.text)
        if m.group(1).lower() in free
    ]
    for c in ctx.doc.contacts:
        if c.kind == "email" and c.value.rsplit("@", 1)[-1].lower() in free:
            evidence.append(Evidence(quote=c.value, note="the address that contacted you is a free email service"))
    return warn_or_pass(
        "free_mail_sender",
        "Sent from a free email address",
        evidence,
        Severity.CAUTION,
        "Companies usually hire from an address on their own domain. Anyone can open a Gmail or Yahoo account "
        "in a company's name. Some genuine startups do use Gmail, so treat this as a reason to check, not proof.",
        "No offer contact on a free email service found.",
    )


# ---- pressure_language ----------------------------------------------------------------------------

PRESSURE = [
    rx(r"\bwithin\s+(?:the\s+next\s+)?(?:[1-9]|[1-6]\d|7[0-2])\s*(?:hours?|hrs?|minutes?|mins?)\b"),
    rx(r"\bvalid\s+(?:only\s+)?(?:for\s+)?(?:[1-9]|[1-6]\d|7[0-2])\s*(?:hours?|hrs?)\b"),
    rx(r"\b(?:today only|only today|today itself|by today|before (?:tonight|midnight)|aaj hi|abhi turant)\b"),
    rx(
        r"\b(?:pay|confirm|respond|reply|accept|deposit|send|join)\w*\b[^.\n]{0,25}\b(?:immediately|urgently|asap|"
        r"right now|turant|jaldi)\b"
    ),
    rx(
        r"\blimited\s+(?:seats?|slots?|positions?|vacanc\w+|openings?)\b|\bonly\s+\d+\s+(?:seats?|slots?)\s+"
        r"(?:left|remaining)\b|\bseats? (?:are )?filling (?:up )?fast\b"
    ),
    rx(
        r"\b(?:do not|don't|dont)\s+(?:share|tell|inform|disclose)\b[^.\n]{0,40}\b(?:anyone|anybody|friends|family|"
        r"parents|college|placement cell)\b|\bkeep (?:this|it) (?:a )?secret\b|\bkisi ko (?:mat|na)\b"
    ),
    rx(r"\b(?:final|last)\s+(?:reminder|chance|warning|notice)\b"),
    rx(r"\b\d+\s+(?:seats?|slots?)\s+only\b|\bonly\s+\d+\s+(?:seats?|slots?)\b"),
    re.compile(r"किसी\s*को\s*(?:न|ना|मत)\s*बता|सीमित\s*सीट"),
    rx(r"\b(?:cancel\w*|withdraw\w*|forfeit\w*)\b[^.\n]{0,60}\b(?:pay|payment|fees?|deposit)\b"),
    # Hinglish: "24 ghante ke andar", "warna seat cancel ho jayegi", "sirf aaj tak".
    rx(r"\b(?:[1-9]|[1-6]\d|7[0-2])\s*(?:ghante|ghanton|ghanta)\s+(?:ke\s+)?(?:andar|bhitar|mein|me)\b"),
    rx(r"\b(?:warna|nahi\s+to|nahin\s+to)\b[^.\n]{0,40}\b(?:cancel\w*|radd|khatam|chali\s+jayegi)\b"),
    rx(r"\bsirf\s+aaj\b|\baaj\s+tak\s+hi\b"),
    re.compile(r"(?<!\d)\d{1,2}\s*घंटे\s*(?:के\s*)?(?:अंदर|भीतर)|वरना|केवल\s*आज"),
]
# "Do not share your password with anyone" is safety advice, not secrecy.
PRESSURE_NOT = rx(r"\b(?:terms|compensation|salary|ctc|remuneration|confidential|passwords?|otp|pin|cvv|credentials)\b")


@register
def pressure_language(ctx: Context) -> CheckResult:
    return warn_or_pass(
        "pressure_language",
        "Pressure to decide fast or keep it secret",
        scan(ctx.text, PRESSURE, unless=PRESSURE_NOT),
        Severity.CAUTION,
        "A deadline of hours, 'limited seats' or 'do not tell anyone' leaves no time to check. Genuine offers "
        "usually give days to accept and never ask you to hide them from family or your college.",
        "No pressure or secrecy language found.",
    )


# ---- chat_only_process ----------------------------------------------------------------------------

CHAT = [
    rx(r"\b(?:no|without(?:\s+any)?|bina)\s+(?:an?\s+)?(?:interview|test|exam|assessment)\b"),
    rx(r"\binterview\s+(?:ki\s+)?(?:zaroorat|jarurat)\s+nahi"),
    rx(r"\bdirect(?:ly)?\s+(?:selection|selected|joining|hiring)\b"),
    rx(r"\bselected\s+(?:directly|(?:on the basis of|based on) your (?:resume|cv|profile))\b"),
    rx(r"\btelegram\s+(?:group|channel)\b|\bt\.me/\S+"),
    rx(
        r"\b(?:join\w*|onboarding|training|interview|induction|orientation|tasks?)\b[^.\n]{0,50}\b(?:on|via|through|"
        r"over|in)\s+(?:our\s+)?(?:whatsapp|telegram)\b"
    ),
    rx(r"\b(?:only|sirf)\s+(?:on\s+|via\s+|through\s+)?(?:whatsapp|telegram)\b"),
    rx(r"\b(?:join|contact|message|ping|add)\w*\b[^.\n]{0,30}\btelegram\b"),
]


WHATSAPP_GROUP = rx(r"\bwhatsapp\s+(?:group|channel)\b")
# Genuine companies do use a WhatsApp group for joining updates and batch announcements.
GROUP_NOT = rx(r"\b(?:updates?|announcements?|alumni|batch|cohort|joining date|reporting time|venue)\b")


@register
def chat_only_process(ctx: Context) -> CheckResult:
    return warn_or_pass(
        "chat_only_process",
        "Selected without an interview, or hired over chat",
        _one_per_sentence(ctx.text, scan(ctx.text, CHAT) + scan(ctx.text, [WHATSAPP_GROUP], unless=GROUP_NOT)),
        Severity.CAUTION,
        "Real hiring has an interview or a test, and onboarding happens through company email and systems. "
        "Selection with no interview, or joining only over WhatsApp or Telegram, is how most task and "
        "'work from home' scams run.",
        "No sign of a chat-only or interview-free process.",
    )


# ---- risky_links ----------------------------------------------------------------------------------

APK = rx(r"(?<![\w-])[\w-]{1,100}\.apk\b")
FORM_HOSTS = ("forms.gle", "docs.google.com")


@register
def risky_links(ctx: Context) -> CheckResult:
    evidence: list[Evidence] = []
    serious = False
    for m in links(ctx.text):
        link, host = m.group(0), host_of(m.group(0))
        note = None
        if link.lower().startswith("upi://") or host in load("payment_hosts"):
            note, serious = "a payment link", True
        elif ".apk" in link.lower():
            note, serious = "a direct app download (.apk) from outside the Play Store", True
        elif host in load("shorteners"):
            note = "a link shortener hides where the link really goes"
        elif host in FORM_HOSTS and (host == "forms.gle" or "/forms" in link):
            note = "a Google Form used for 'registration'"
        if note:
            evidence.append(quote(ctx.text, m.start(), m.end(), note))
    for m in APK.finditer(ctx.text):
        if not any(ev.start is not None and ev.start <= m.start() < (ev.end or 0) for ev in evidence):
            evidence.append(quote(ctx.text, m.start(), m.end(), "an app file (.apk) to install"))
            serious = True
    return warn_or_pass(
        "risky_links",
        "Risky links",
        evidence,
        Severity.SERIOUS if serious else Severity.CAUTION,
        "Payment links and .apk files can take money or install apps that read your SMS and OTPs. Shortened "
        "links and Google Forms hide who is really collecting your details.",
        "No payment links, app downloads, shorteners or registration forms found.",
    )
