"""Every regular expression runs in about linear time on hostile input, so a short paste can't stall the server.

Python's regex engine backtracks: a pattern like `\\d[\\d,]*\\s?rs` is quadratic on "1,1,1,...". This test runs every
compiled pattern in the package (and the generated brand and skill patterns) over inputs built to trigger that,
and fails if any one takes too long. Linear patterns take well under a millisecond here.
"""

import importlib
import re
import time

import pytest

from hireproof import screen
from hireproof.checks.more import brand_list

N = 3000
LIMIT = 0.05  # seconds for one pattern over one input; a quadratic pattern takes many times this

MODULES = [
    "hireproof.text",
    "hireproof.checks",
    "hireproof.checks.signs",
    "hireproof.checks.more",
    "hireproof.checks.proof",
    "hireproof.checks.network",
    "hireproof.engine",
    "hireproof.extract",
    "hireproof.employer",
    "hireproof.lookups",
    "hireproof.screen",
    "hireproof.proof.jws",
    "hireproof.proof.domains",
    "hireproof.web.app",
]


def rep(unit: str) -> str:
    return (unit * (N // len(unit) + 1))[:N]


INPUTS = {
    "digits": "1" * N,
    "digit-space": rep("1 "),
    "a.": rep("a."),
    "a-": rep("a-"),
    "letters": "a" * N,
    "spaces": "a" + " " * N,
    "dots": "a" + "." * N,
    "a@": rep("a@"),
    "www.": rep("www."),
    "http": rep("http://a"),
    "slash": rep("a.b/"),
    "1.": rep("1."),
    "1,": rep("1,"),
    "Rs": rep("Rs "),
    "Rs1": rep("Rs 1 "),
    "pay": rep("pay "),
    "account": rep("account "),
    "CAPS": "A" * N,
    "AB": rep("AB"),
    "emails": rep("a@a.a "),
    "A1": rep("A1"),
    "newlines": "a" + "\n" * N + "b",
    "newline-spaces": rep("\n "),
    "CIN": rep("CIN "),
    "fee": rep("fee "),
    "earn": rep("earn 1 "),
    "words": rep("a "),
    "under": rep("a_"),
    "<w:t ": rep("<w:t "),
    "tabs": rep("\t"),
    "Devanagari": rep("शुल्क "),
    "rupees": rep("₹1,"),
    "percent": rep("1%"),
    "colon": rep("a:"),
}


def patterns():
    seen = {}
    for name in MODULES:
        module = importlib.import_module(name)
        for key, value in vars(module).items():
            values = value if isinstance(value, (list, tuple)) else [value]
            for i, item in enumerate(values):
                if isinstance(item, re.Pattern) and item.pattern not in seen:
                    seen[item.pattern] = (f"{name}.{key}" + (f"[{i}]" if values is value else ""), item)
    for brand in brand_list():
        seen.setdefault(brand.pattern.pattern, (f"brand:{brand.name}", brand.pattern))
    for term in screen.known():
        seen.setdefault(term.pattern.pattern, (f"skill:{term.name}", term.pattern))
    return list(seen.values())


PATTERNS = patterns()


@pytest.mark.parametrize(("name", "pattern"), PATTERNS, ids=[n for n, _ in PATTERNS])
def test_pattern_is_linear(name, pattern):
    slow = []
    for label, text in INPUTS.items():
        started = time.perf_counter()
        for _ in pattern.finditer(text):
            pass
        took = time.perf_counter() - started
        if took > LIMIT:
            slow.append(f"{label}: {took:.2f}s")
            break  # one slow input is enough to fail, and keeps a failing run short
    assert not slow, f"{name} is slow on hostile input: {', '.join(slow)}"


@pytest.mark.parametrize("unit", ["1", "1,", "a.", "a-", "\n", "₹1,", "earn 1 ", "a@a.a ", "<w:t "])
def test_the_whole_engine_is_fast_on_the_largest_hostile_paste(unit):
    from hireproof import engine
    from hireproof.report import Document

    text = (unit * (100_000 // len(unit) + 1))[:100_000]
    started = time.perf_counter()
    engine.run(Document(text=text))
    assert time.perf_counter() - started < 6
