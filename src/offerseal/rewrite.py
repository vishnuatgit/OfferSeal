"""AI rewrites of a CV's weak lines: optional, and off unless the server is set up for it and the student asks.

- On only when OFFERSEAL_GROQ_KEY is set (a free Groq API key) and the student ticks the box for this check.
- Sends only the lines to rewrite (at most five), with emails, phone numbers and links removed, plus the job
  description. Never the whole CV, and never the student's name.
- Every rewrite is checked before it is shown: it may not add a number, a skill or a tool the line didn't have,
  so the AI can't invent achievements. Where a number would help it writes [number] for the student to fill in.
- Nothing is stored or logged here; only the status and timing are logged.
"""

from __future__ import annotations

import json
import logging
import os
import re
import ssl
import time
import urllib.error
import urllib.request

import certifi

from offerseal.screen import known
from offerseal.text import EMAIL, PHONE

log = logging.getLogger("offerseal.rewrite")
KEY_ENV = "OFFERSEAL_GROQ_KEY"
MODEL_ENV = "OFFERSEAL_GROQ_MODEL"
DEFAULT_MODEL = "openai/gpt-oss-120b"
URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_LINES = 5
TIMEOUT = 20
LINK = re.compile(r"\bhttps?://\S+|\bwww\.\S+|(?<![\w.-])[\w-]{1,63}\.(?:com|in|io|dev|me|org|net)/\S*", re.I)
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
SYSTEM = (
    "You improve lines from a student's CV for one job. Rewrite each line so it starts with a strong verb, says "
    "what the student did and why it mattered, and uses the job's words where the line really is about that work. "
    "Keep each under 30 words. Never add facts, numbers, tools, skills, companies or results that the line does "
    "not already state. Where a number would make the line stronger, write [number] for the student to fill in. "
    'Reply with JSON only: {"rewrites": [{"id": <the line\'s id>, "text": "<the new line>"}]}'
)


class RewriteError(Exception):
    """The AI service couldn't be reached or answered badly. The rest of the check stands."""


def available() -> bool:
    return bool(os.environ.get(KEY_ENV, "").strip())


def redact(line: str) -> str:
    """The line without emails, phone numbers or links."""
    for rx in (EMAIL, LINK, PHONE):
        line = rx.sub("[removed]", line)
    return line


def _terms(text: str) -> set[str]:
    return {t.name for t in known() if t.pattern.search(text)}


def faithful(original: str, new: str) -> bool:
    """True when `new` adds no number, skill or tool, and no contact details, to `original`."""
    new = new.strip()
    if not new or len(new) > 300 or new == original.strip() or EMAIL.search(new) or LINK.search(new):
        return False
    if not set(NUMBER.findall(new)) <= set(NUMBER.findall(original)):
        return False
    return _terms(new) <= _terms(original)


def _post(body: dict, key: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    context = ssl.create_default_context(cafile=certifi.where())  # certificates are always checked
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:  # noqa: S310 - fixed https URL
            return response.read(256 * 1024)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RewriteError(type(exc).__name__) from exc


def rewrite(lines: list[str], job: str, *, post=None, timeout: float = TIMEOUT) -> list[tuple[str, str]]:
    """(original line, rewrite) pairs that passed the check. Raises RewriteError when the service fails."""
    key = os.environ.get(KEY_ENV, "").strip()
    lines = list(dict.fromkeys(line for line in lines if line.strip()))[:MAX_LINES]
    if not key or not lines:
        return []
    sent = [redact(line) for line in lines]
    body = {
        "model": os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL,
        "temperature": 0.2,
        "max_tokens": 1200,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": json.dumps(
                    {"job": job[:4000], "lines": [{"id": i, "line": line} for i, line in enumerate(sent)]},
                    ensure_ascii=False,
                ),
            },
        ],
    }
    started = time.perf_counter()
    raw = (post or _post)(body, key, timeout)
    try:
        content = json.loads(raw)["choices"][0]["message"]["content"]
        items = json.loads(content).get("rewrites", [])
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise RewriteError("the answer wasn't in the expected form") from exc
    out = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        i, text = item.get("id"), item.get("text")
        known_line = isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(lines)
        if known_line and isinstance(text, str) and faithful(sent[i], text):
            out.append((lines[i], " ".join(text.split())))
    log.info("rewrite lines=%d kept=%d ms=%d", len(lines), len(out), (time.perf_counter() - started) * 1000)
    return out
