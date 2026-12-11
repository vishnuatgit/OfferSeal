"""A Telegram bot: forward an offer, a screenshot or a PDF to it and it replies with the check.

Telegram posts each message to /telegram/<secret> with the secret in a header too. The reply goes back in the
answer to that post, so the bot never calls Telegram to send. A photo or file is fetched once through getFile,
read in memory and dropped. Set TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET; scripts/telegram_webhook.py
tells Telegram where to post."""

from __future__ import annotations

import json
from urllib.parse import quote

from offerseal.online import FetchError, SafeFetcher
from offerseal.report import Report, Status

API = "https://api.telegram.org"
MAX_FILE = 5 * 1024 * 1024
MAX_REPLY = 3900  # Telegram allows 4096 characters
FILE_TYPES = ("application/pdf", "image/", "message/rfc822")

HELP = (
    "Send me a job offer and I'll check it for warning signs, with the exact words quoted.\n\n"
    "You can paste the text, forward the WhatsApp or email message, or send a screenshot or the PDF. "
    "Nothing you send is stored.\n\nThis is not a verdict: confirm with the company on its own website."
)


class Bot:
    def __init__(self, token: str, fetcher: SafeFetcher | None = None):
        self.token = token
        self.fetcher = fetcher or SafeFetcher(max_bytes=MAX_FILE, timeout=20)

    def download(self, file_id: str) -> bytes:
        """A file the user sent, by its Telegram file_id. The token is in the address, so errors never quote it."""
        try:
            meta = json.loads(self.fetcher.get(f"{API}/bot{self.token}/getFile?file_id={quote(file_id, safe='')}"))
        except (FetchError, ValueError) as exc:
            raise FetchError("Telegram didn't hand over the file") from exc
        path = (meta.get("result") or {}).get("file_path") if meta.get("ok") else None
        if not isinstance(path, str) or ".." in path:
            raise FetchError("Telegram didn't hand over the file")
        return self.fetcher.get(f"{API}/file/bot{self.token}/{quote(path)}")


def pick_file(message: dict) -> tuple[str, str] | str | None:
    """(file_id, file name) for the photo or document in a message; a reason string if it can't be read."""
    photos = [p for p in message.get("photo") or [] if isinstance(p, dict) and isinstance(p.get("file_id"), str)]
    if photos:
        best = max(photos, key=lambda p: (_number(p.get("file_size")), _number(p.get("width"))))
        return best["file_id"], "photo.jpg"
    doc = message.get("document")
    if isinstance(doc, dict) and isinstance(doc.get("file_id"), str):
        if _number(doc.get("file_size")) > MAX_FILE:
            return "That file is over 5 MB. Send a screenshot of the offer instead."
        mime = str(doc.get("mime_type") or "")
        name = str(doc.get("file_name") or "file")
        if not mime.startswith(FILE_TYPES) and not name.lower().endswith((".pdf", ".eml", ".png", ".jpg", ".jpeg")):
            return "I can read PDFs, screenshots, photos and email files (.eml). Or paste the offer's text."
        return str(doc.get("file_id", "")), name
    return None


def _number(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def reply_text(report: Report, titles: dict[str, str], site: str | None) -> str:
    warnings = [c for c in report.checks if c.status == Status.WARNING]
    # The headline already says "too little text", "couldn't be read" or "does not prove the offer is real".
    lines = [report.proof.text + ".", report.warnings.text.rstrip(".") + "."]
    serious = [c for c in warnings if c.severity == "serious"]
    for c in serious + [c for c in warnings if c not in serious]:
        level = "serious" if c in serious else "caution"
        quote_ = f': "{c.evidence[0].quote[:160]}"' if c.evidence else ""
        lines.append(f"- {titles.get(c.id, c.title)} ({level}){quote_}")
    if report.company and report.company.domain:
        lines.append(f"\nThe official website we found for {report.company.named}: {report.company.domain}")
    if report.next_steps:
        lines.append("\nWhat to do: " + report.next_steps[0])
    if report.complaint:
        lines.append("Lost money or shared details? Call 1930 or report at cybercrime.gov.in.")
    lines.append("\nNot a verdict." + (f" The full check, with every sign explained: {site}" if site else ""))
    text = "\n".join(lines)
    return text if len(text) <= MAX_REPLY else text[: MAX_REPLY - 1] + "…"


def answer(chat_id: int, text: str, reply_to: int | None = None) -> dict:
    """The webhook's answer: Telegram sends it as the bot's message."""
    out = {"method": "sendMessage", "chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    if reply_to:
        out["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
    return out
