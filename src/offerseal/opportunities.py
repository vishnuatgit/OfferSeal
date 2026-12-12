"""Internships, fellowships and open-source programs for students, grouped by the current month and,
optionally, personalised by graduation year.

Windows are typical (they repeat each year around the same months) and approximate; the official page
has this year's exact dates. The data is curated by hand in offerseal/data/opportunities.json, never
scraped. ``apply_months`` lists the months a student normally applies (1 = January); ``years`` lists the
current study years a programme suits (1 = first year ... 4 = final year, 5 = recent graduate / fresher).
"""

from __future__ import annotations

import datetime
import functools
import json
from importlib.resources import files

# An apply window up to this many months ahead still counts as "opening soon".
SOON_MONTHS = 3

# Study-year labels, 1 = first year ... 5 = recent graduate. A four-year degree is assumed.
STUDY_LABELS = {1: "first-year", 2: "second-year", 3: "third-year", 4: "final-year", 5: "recent graduate"}


@functools.lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads(files("offerseal.data").joinpath("opportunities.json").read_text(encoding="utf-8"))


def _months_ahead(current: int, months: list[int]) -> int:
    """Smallest number of months from ``current`` forward (wrapping past December) to any apply month."""
    return min((m - current) % 12 for m in months)


def _academic_year_start(today: datetime.date) -> int:
    """The calendar year the current Indian academic year began in (it runs about July to May)."""
    return today.year if today.month >= 6 else today.year - 1


def study_year(grad_year: int, today: datetime.date) -> int:
    """Current study year for someone graduating in ``grad_year`` (1..4), 5 if they have graduated.

    Assumes a four-year degree. Years far in the future are clamped to the first year.
    """
    raw = _academic_year_start(today) + 5 - grad_year
    if raw >= 5:
        return 5  # graduated / fresher
    return max(raw, 1)


def _parse_grad(grad_year: str | int | None, today: datetime.date) -> int | None:
    """Coerce a graduation year from the query string, ignoring anything out of a sane range."""
    if grad_year is None or grad_year == "":
        return None
    try:
        gy = int(grad_year)
    except (TypeError, ValueError):
        return None
    start = _academic_year_start(today)
    return gy if start - 5 <= gy <= start + 8 else None


def this_month(today: datetime.date | None = None, grad_year: str | int | None = None) -> dict:
    """Group the programs by how they relate to ``today``'s month, soonest first within each group.

    If ``grad_year`` is given, the list is filtered to programs that suit the student's current study year.
    """
    today = today or datetime.date.today()
    data = _data()
    programs = data["programs"]
    start = _academic_year_start(today)
    grad_options = list(range(start + 1, start + 6))  # the five upcoming graduation years

    student = None
    gy = _parse_grad(grad_year, today)
    if gy is not None:
        sy = study_year(gy, today)
        programs = [p for p in programs if sy in p["years"]]
        student = {"grad_year": gy, "study_year": sy, "label": STUDY_LABELS.get(sy, "student")}

    open_now: list[dict] = []
    soon: list[dict] = []
    later: list[dict] = []
    for p in programs:
        months = p["apply_months"]
        item = {**p, "rolling": len(months) >= 12, "ahead": _months_ahead(today.month, months)}
        if today.month in months:
            open_now.append(item)
        elif item["ahead"] <= SOON_MONTHS:
            soon.append(item)
        else:
            later.append(item)
    soon.sort(key=lambda p: (p["ahead"], p["name"]))
    later.sort(key=lambda p: (p["ahead"], p["name"]))
    groups = [g for g in (("Open now", open_now), ("Opening soon", soon), ("Later in the year", later)) if g[1]]
    return {
        "month_name": today.strftime("%B"),
        "checked": data["checked"],
        "groups": groups,
        "count": len(programs),
        "total": len(data["programs"]),
        "student": student,
        "grad_options": grad_options,
        "grad_graduated": start,
    }
