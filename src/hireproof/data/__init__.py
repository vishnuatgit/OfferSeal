"""Reviewed lists used by the checks."""

import json
from functools import cache
from importlib.resources import files


@cache
def load(name: str) -> frozenset[str]:
    text = files(__package__).joinpath(f"{name}.txt").read_text(encoding="utf-8")
    return frozenset(line.strip().lower() for line in text.splitlines() if line.strip() and not line.startswith("#"))


@cache
def brands() -> dict:
    """Big employers and the domains each one hires from, with a dated source for every entry."""
    return json.loads(files(__package__).joinpath("brands.json").read_text(encoding="utf-8"))


@cache
def samples() -> tuple[dict, ...]:
    """The synthetic example offers shown on the site (samples.json)."""
    data = json.loads(files(__package__).joinpath("samples.json").read_text(encoding="utf-8"))
    return tuple(data["samples"])


def sample(sample_id: str) -> dict | None:
    return next((s for s in samples() if s["id"] == sample_id), None)
