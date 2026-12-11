"""What to send next, written from the offer in memory and shown only to the person who checked it:

- a note asking the company to confirm the offer, through contact details on its own website;
- a complaint draft for cybercrime.gov.in, with the warning signs and the contact details the sender used.

Nothing here is kept. Placeholders in [brackets] are for the person to fill in."""

from __future__ import annotations

import re

from offerseal.data import load
from offerseal.report import Report, Status
from offerseal.text import EMAIL, PHONE, links

# A UPI ID: a handle at a bank's short name, with no dot after the @ (an email address has one).
UPI_ID = re.compile(r"(?<![\w.@-])[\w.-]{2,64}@[a-z]{2,20}(?![\w@-])(?!\.\w)", re.IGNORECASE)
MAX_EACH = 5


def _mail_service(value: str) -> bool:
    """ "john@gmail" at the end of a sentence is an email address cut short, not a UPI ID."""
    handle = value.rsplit("@", 1)[1].lower()
    return any(domain.split(".")[0] == handle for domain in load("free_mail"))


def contacts(text: str) -> dict[str, list[str]]:
    """The email addresses, phone numbers, UPI IDs and links in the offer, at most five of each."""

    def first(items) -> list[str]:
        return list(dict.fromkeys(i for i in items if i))[:MAX_EACH]

    return {
        "Email": first(m.group(0) for m in EMAIL.finditer(text)),
        "Phone": first(re.sub(r"\s+", " ", m.group(0)).strip() for m in PHONE.finditer(text)),
        "UPI ID": first(m.group(0) for m in UPI_ID.finditer(text) if not _mail_service(m.group(0))),
        "Link": first(m.group(0).rstrip(".,;:!?") for m in links(text)),
    }


def _listed(found: dict[str, list[str]], kinds: tuple[str, ...]) -> list[str]:
    return [f"- {kind}: {value}" for kind in kinds for value in found.get(kind, [])]


def confirm_note(company: str, found: dict[str, list[str]]) -> str:
    """A short, polite note to send through the company's own contact details."""
    lines = [
        f"Subject: Please confirm an offer that says it is from {company}",
        "",
        f"Hello {company} hiring team,",
        "",
        f"I received a job offer that says it is from {company}. Before I reply or share any documents, "
        "could you please confirm whether it is genuine?",
    ]
    sent = _listed(found, ("Email", "Phone", "Link"))
    if sent:
        lines += ["", "It came from:", *sent]
    lines += ["", "Thank you,", "[Your name]"]
    return "\n".join(lines)


def complaint(report: Report, found: dict[str, list[str]], company: str | None = None) -> str | None:
    """A complaint draft listing the warning signs with their quotes. None when nothing was found."""
    signs = [c for c in report.checks if c.status == Status.WARNING]
    if not signs:
        return None
    named = f" that used the name {company}" if company else ""
    lines = [
        f"Online job fraud: a job offer{named} with these warning signs.",
        "",
        "What happened: I received a job offer by [email / WhatsApp / SMS / call] on [date].",
        "",
        "Warning signs in the offer:",
    ]
    for check in signs:
        quote = next((e.quote for e in check.evidence if e.quote), None)
        lines.append(f"- {check.title}" + (f': "{quote}"' if quote else ""))
    used = _listed(found, ("Phone", "Email", "UPI ID", "Link"))
    if used:
        lines += ["", "Contact details the sender used:", *used]
    lines += [
        "",
        "What I lost: [amount, date and transaction ID (UTR), or the documents and details I shared]",
    ]
    return "\n".join(lines)


def attach(report: Report, text: str) -> Report:
    """Adds both drafts to a report. A signed letter needs neither: its signature says who sent it."""
    if report.signed:
        return report
    found = contacts(text)
    company = report.company.label or report.company.named if report.company else None
    if company:
        report.confirm_note = confirm_note(company, found)
    report.complaint = complaint(report, found, company)
    return report
