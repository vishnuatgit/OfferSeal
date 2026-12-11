"""AI rewrites of a CV's weak lines and a summary for one job: optional, and off unless the server is set up
for it and the student asks.

- On only when OFFERSEAL_GROQ_KEY is set (a free Groq API key) and the student ticks the box for this check.
- Sends only the lines to rewrite (at most five), the job's title, duties and skills, and short facts from the CV
  (its skill names, degree and project lines), with emails, phone numbers and links removed. Never the whole
  CV, and never the student's name.
- Every rewrite and the summary are checked before they're shown: they may not add a number, a skill or a tool
  the CV didn't have, so the AI can't invent achievements. Where a number would help it writes [number].
- Free-tier thrift: small requests, low reasoning effort, the next model when one is rate-limited (each Groq
  model has its own limits), Groq's retry-after honoured, and a daily cap (OFFERSEAL_AI_DAILY) so one busy day
  can't use up the free plan.
- Nothing is stored or logged here; only counts and timing are logged.
"""

from __future__ import annotations

import json
import logging
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

import certifi

from offerseal import __version__
from offerseal.screen import known
from offerseal.text import EMAIL, PHONE

log = logging.getLogger("offerseal.rewrite")
KEY_ENV = "OFFERSEAL_GROQ_KEY"
MODEL_ENV = "OFFERSEAL_GROQ_MODEL"  # one model, or several separated by commas, tried in order
DEFAULT_MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")  # Groq production models, read 11 Dec 2026
DAILY_ENV = "OFFERSEAL_AI_DAILY"
DEFAULT_DAILY = 300  # checks a day; Groq's base limit for these models is 200K tokens a day each
URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_LINES = 5
TIMEOUT = 20
LINK = re.compile(r"\bhttps?://\S+|\bwww\.\S+|(?<![\w.-])[\w-]{1,63}\.(?:com|in|io|dev|me|org|net)/\S*", re.I)
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
PUFFERY = re.compile(
    r"\b(?:passionate|hard[\s-]?working|dynamic|go[\s-]getter|team\s+player|(?:quick|fast|rapid)\s+learn\w*|"
    r"self[\s-]motivated|results?[\s-]oriented|detail[\s-]oriented|enthusiastic|strong\s+teamwork|"
    r"excellent\s+communication|eager\s+to\s+learn)\b",
    re.I,
)
SYSTEM = (
    "You help a student or fresher tailor their CV to one job. "
    "Task 1: rewrite each item in `lines`. Start with a strong past-tense verb, say what the student did, name a "
    "tool only if the line names it, and keep any result the line states. Where the line really is about the "
    "same work as one of the job's duties, use the job's words. Natural English with articles, not "
    "telegraphic, at most 28 words each. "
    "Task 2, only if `want_summary` is true: write a summary for the top of the CV, at most 2 sentences and 40 "
    'words, using only `cv_facts`. Begin with who the student is (for example "B.Sc Statistics graduate"), '
    "then what they have done that fits the job, and mention the job's title. No first person, and no soft "
    "claims like passionate, hard-working, quick learner or team player. "
    "Never add facts, numbers, tools, skills, companies or results that the input doesn't state. Where a number "
    "would make a line stronger, write [number] for the student to fill in. "
    'Reply with JSON only: {"rewrites": [{"id": 0, "text": "..."}], "summary": "..."}'
)


class RewriteError(Exception):
    """The AI service couldn't be reached or answered badly. The rest of the check stands."""


class RateLimited(RewriteError):
    def __init__(self, wait: float):
        super().__init__("rate limited")
        self.wait = wait


class BadRequest(RewriteError):
    pass


class DailyLimit(RewriteError):
    """Today's cap is used up."""


@dataclass
class Result:
    pairs: list[tuple[str, str]] = field(default_factory=list)  # (CV line, rewrite) that passed the check
    summary: str | None = None
    model: str | None = None


_lock = threading.Lock()
_day = ""
_used = 0
_resting: dict[str, float] = {}  # model -> time.monotonic() when it may be tried again


def available() -> bool:
    return bool(os.environ.get(KEY_ENV, "").strip())


def _models() -> list[str]:
    names = os.environ.get(MODEL_ENV, "").strip()
    return [m.strip() for m in names.split(",") if m.strip()] if names else list(DEFAULT_MODELS)


def _cap() -> int:
    try:
        return int(os.environ.get(DAILY_ENV, "") or DEFAULT_DAILY)
    except ValueError:
        return DEFAULT_DAILY


def _left() -> bool:
    """Whether today's cap (UTC) has room for one more check. Nothing is counted until a model answers."""
    global _day, _used
    today = time.strftime("%Y-%m-%d", time.gmtime())
    with _lock:
        if today != _day:
            _day, _used = today, 0
        return _used < _cap()


def _spend() -> bool:
    """Counts one answered check against today's cap; False when the cap was already used up."""
    global _used
    room = _left()
    with _lock:
        _used += 1
    return room


def redact(line: str, owner: str = "") -> str:
    """The line without emails, phone numbers, links or the CV owner's name (each part of it)."""
    for rx in (EMAIL, LINK, PHONE):
        line = rx.sub("[removed]", line)
    parts = [p for p in re.findall(r"[^\W\d_]{3,}", owner or "") if p.lower() not in NOT_NAMES]
    if parts:
        line = re.sub(r"(?<!\w)(?:" + "|".join(map(re.escape, parts)) + r")(?!\w)", "[name]", line, flags=re.I)
    return line


NOT_NAMES = frozenset({"resume", "curriculum", "vitae", "synthetic", "example", "profile", "cv"})


def _terms(text: str) -> set[str]:
    return {t.name for t in known() if t.pattern.search(text)}


NUMBER_WORDS = re.compile(
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|"
    r"hundred|thousand|lakh|crore|million|dozen|half|double|twice|triple)\b",
    re.IGNORECASE,
)
LEAD_WORDS = re.compile(
    r"\b(?:led|lead|leading|managed|managing|headed|spearheaded|directed|supervised|mentored|owned|architected|"
    r"founded|co-?founded|oversaw)\b",
    re.IGNORECASE,
)
ABBREVIATIONS = {
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "nlp": "natural language processing",
    "ui": "user interface",
    "ux": "user experience",
    "db": "database",
    "hr": "human resources",
}
_CAPITAL = re.compile(r"(?<![.!?;:]\s)(?<!^)\b[A-Z][\w&.+#-]*")


def adds_claims(original: str, new: str) -> bool:
    """Whether `new` claims more than `original`: a number word ("two years"), a leading role ("led") or a name
    (a capitalised word mid-sentence, such as an employer or college) that `original` doesn't have."""
    had = original.lower()
    if {w.lower() for w in NUMBER_WORDS.findall(new)} - {w.lower() for w in NUMBER_WORDS.findall(original)}:
        return True
    if LEAD_WORDS.search(new) and not LEAD_WORDS.search(original):
        return True
    known_words = set(re.findall(r"[\w&.+#-]+", had))
    for m in _CAPITAL.finditer(new.strip()):
        word = m.group(0).rstrip(".,")
        lower = word.lower()
        if lower not in known_words and lower not in had and ABBREVIATIONS.get(lower, "\0") not in had:
            return True
    return False


def faithful(original: str, new: str) -> bool:
    """True when `new` adds no number, skill or tool, name, leading role or contact details to `original`."""
    new = new.strip()
    if not new or len(new) > 300 or new == original.strip() or EMAIL.search(new) or LINK.search(new):
        return False
    if not set(NUMBER.findall(new)) <= set(NUMBER.findall(original)):
        return False
    if PUFFERY.search(new) and not PUFFERY.search(original):
        return False
    if adds_claims(original, new):
        return False
    return _terms(new) <= _terms(original)


def summary_ok(summary: str, facts_text: str) -> bool:
    """A summary may only use the CV's facts: no new number, skill or tool, no contact details, no puffery."""
    words = summary.split()
    if not 8 <= len(words) <= 55 or len(summary) > 400 or PUFFERY.search(summary):
        return False
    if any(rx.search(summary) for rx in (EMAIL, LINK, PHONE)):
        return False
    if not set(NUMBER.findall(summary)) <= set(NUMBER.findall(facts_text)):
        return False
    if adds_claims(facts_text, summary):
        return False
    return _terms(summary) <= _terms(facts_text)


def _post(body: dict, key: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        # Groq's Cloudflare front refuses Python's default user agent with a 403 (error 1010).
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": f"OfferSeal/{__version__}",
        },
        method="POST",
    )
    context = ssl.create_default_context(cafile=certifi.where())  # certificates are always checked
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:  # noqa: S310 - fixed https URL
            return response.read(256 * 1024)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            try:
                wait = float(exc.headers.get("retry-after") or 60)
            except ValueError:
                wait = 60.0
            raise RateLimited(min(max(wait, 1.0), 3600.0)) from exc
        if exc.code == 400:
            raise BadRequest("400") from exc
        raise RewriteError(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RewriteError(type(exc).__name__) from exc


def _facts_text(facts: dict, lines: list[str]) -> str:
    """What a summary may draw on: the CV's facts, and the job's title, which the summary names."""
    parts = [facts.get("title", ""), *facts.get("cv_skills", []), *facts.get("degree", []), *facts.get("projects", [])]
    parts += lines
    return "\n".join(redact(p, facts.get("owner", "")) for p in parts)


def rewrite(lines: list[str], facts: dict | None = None, *, post=None, timeout: float = TIMEOUT) -> Result:
    """Rewrites of `lines` and, when `facts` has CV facts, a summary; both checked. Raises DailyLimit when
    today's cap is used, and RewriteError when the service fails or every model is resting."""
    key = os.environ.get(KEY_ENV, "").strip()
    facts = facts or {}
    lines = list(dict.fromkeys(line for line in lines if line.strip()))[:MAX_LINES]
    want_summary = bool(facts.get("cv_skills") or facts.get("projects"))
    if not key or not (lines or want_summary):
        return Result()
    if not _left():
        raise DailyLimit("today's AI limit is used up")
    owner = facts.get("owner", "")  # used only to take the name out; never sent
    sent = [redact(line, owner) for line in lines]
    payload = {
        "job": {
            "title": redact(facts.get("title", "")),
            "duties": [redact(d) for d in facts.get("duties", [])],
            "skills": facts.get("job_skills", []),
        },
        "lines": [{"id": i, "line": line} for i, line in enumerate(sent)],
        "want_summary": want_summary,
        "cv_facts": {
            "skills": facts.get("cv_skills", []),
            "degree": facts.get("degree", []),
            "projects": [redact(p, owner) for p in facts.get("projects", [])],
        },
    }
    started = time.perf_counter()
    failure: RewriteError | None = None
    for model in _models():
        with _lock:
            if _resting.get(model, 0) > time.monotonic():
                continue
        if failure is not None and time.perf_counter() - started > timeout:
            break  # one model failed slowly: don't keep the student waiting for another
        body = {
            "model": model,
            "temperature": 0.2,
            "max_tokens": 900,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
        }
        if model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"  # fewer hidden tokens: the free plan counts them
        try:
            raw = (post or _post)(body, key, timeout)
        except RateLimited as exc:
            with _lock:
                _resting[model] = time.monotonic() + exc.wait
            continue
        except BadRequest:
            if "reasoning_effort" not in body:
                continue
            body.pop("reasoning_effort")
            try:
                raw = (post or _post)(body, key, timeout)
            except (RateLimited, BadRequest):
                continue
            except RewriteError as exc:
                failure = exc
                continue
        except RewriteError as exc:  # a server error or a timeout: the next model may still answer
            failure = exc
            continue
        _spend()  # counted only once a model has answered (that is what uses the free quota)
        result = _read(raw, lines, sent, _facts_text(facts, lines) if want_summary else "")
        result.model = model
        log.info(
            "rewrite model=%s lines=%d kept=%d summary=%s ms=%d",
            model,
            len(lines),
            len(result.pairs),
            result.summary is not None,
            (time.perf_counter() - started) * 1000,
        )
        return result
    raise failure or RewriteError("every AI model is busy")


def _read(raw: bytes, lines: list[str], sent: list[str], facts_text: str) -> Result:
    try:
        content = json.loads(raw)["choices"][0]["message"]["content"]
        answer = json.loads(content)
        items = answer.get("rewrites", [])
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise RewriteError("the answer wasn't in the expected form") from exc
    out = Result()
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        i, text = item.get("id"), item.get("text")
        if (
            isinstance(i, int)
            and not isinstance(i, bool)
            and 0 <= i < len(lines)
            and isinstance(text, str)
            and faithful(sent[i], text)
        ):
            out.pairs.append((lines[i], " ".join(text.split())))
    summary = answer.get("summary")
    if facts_text and isinstance(summary, str) and summary_ok(summary, facts_text):
        out.summary = " ".join(summary.split())
    return out
