"""Internships, fellowships and open-source programs for students, grouped by the current month.

Windows are typical (they repeat each year around the same months) and approximate; the official page
has this year's exact dates. The data is curated by hand in offerseal/data/opportunities.json, never
scraped. ``apply_months`` lists the months a student normally applies (1 = January).
"""

from __future__ import annotations

import datetime
import functools
import json
from importlib.resources import files

# An apply window up to this many months ahead still counts as "opening soon".
SOON_MONTHS = 3


@functools.lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads(files("offerseal.data").joinpath("opportunities.json").read_text(encoding="utf-8"))


def _months_ahead(current: int, months: list[int]) -> int:
    """Smallest number of months from ``current`` forward (wrapping past December) to any apply month."""
    return min((m - current) % 12 for m in months)


def this_month(today: datetime.date | None = None) -> dict:
    """Group the programs by how they relate to ``today``'s month, soonest first within each group."""
    today = today or datetime.date.today()
    data = _data()
    open_now: list[dict] = []
    soon: list[dict] = []
    later: list[dict] = []
    for p in data["programs"]:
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
        "count": len(data["programs"]),
    }
