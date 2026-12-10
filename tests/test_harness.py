"""The CI accuracy gate: it fails when results get worse than the recorded baseline, not when samples are added."""

import copy

from eval.run import measure, worse

BASE = {
    "fixtures": {"passed": 28, "total": 28},
    "scams": {"total": 20, "caught": 20},
    "genuine": {"total": 20, "false_alarms": 0},
    "missed_signals": {"fee_request": 0, "risky_links": 1},
}


def _now(**changes):
    m = copy.deepcopy(BASE) | {"failed_fixtures": []}
    for key, value in changes.items():
        m[key] = value
    return m


def test_same_or_better_passes():
    assert worse(_now(), BASE) == []
    assert worse(_now(missed_signals={"fee_request": 0, "risky_links": 0}), BASE) == []
    assert worse(_now(scams={"total": 25, "caught": 25}), BASE) == []  # more samples, all caught


def test_each_kind_of_regression_fails():
    assert worse(_now(failed_fixtures=["proof-003"]), BASE)
    assert worse(_now(scams={"total": 21, "caught": 20}), BASE)  # a new scam that is missed
    assert worse(_now(genuine={"total": 20, "false_alarms": 1}), BASE)
    assert worse(_now(missed_signals={"fee_request": 1, "risky_links": 1}), BASE)


def test_the_real_set_meets_its_baseline():
    import json
    from pathlib import Path

    base = json.loads((Path(__file__).parents[1] / "eval" / "baseline.json").read_text(encoding="utf-8"))
    assert base["synthetic"] is True
    assert worse(measure(), base) == []
