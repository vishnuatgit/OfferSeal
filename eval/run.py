"""The harness. Run: python -m eval.run [--gate] [--update-baseline]

Prints the signed-letter fixture results, then recall, false alarms, precision, the share of "could not
verify" results and the p95 time on the seed set. Every number here comes from SYNTHETIC samples and says
nothing about real-world accuracy.

--gate              exit 1 if any fixture fails, if the seed results are worse than eval/baseline.json (more
                    scams missed, more false alarms, or more misses for any one check), or if they fall below
                    the fixed floors: at least 90% of scams warned about, at most 5% of genuine offers flagged.
                    CI runs this.
--need-ocr          with --gate, also fail when the screenshot samples can't be read (no Tesseract here).
--update-baseline   record the current results as the new baseline (do this when a change makes them better).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

from eval.fixtures import fixture_dirs, load_seed, run_fixture, seed_dirs, seed_report
from offerseal.report import Status

BASELINE = Path(__file__).parent / "baseline.json"
FLOORS = {"recall": 0.9, "false_alarm_rate": 0.05}  # absolute, whatever the baseline says


def measure() -> dict:
    fixtures = [run_fixture(d) for d in fixture_dirs()]
    from offerseal.extract import tesseract_cmd

    scams = caught = genuine = false_alarms = unverified = skipped = 0
    groups: dict[str, Counter[str]] = {}
    hits: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    details: list[str] = []
    times: list[float] = []
    for folder in seed_dirs():
        meta, _text = load_seed(folder)
        if meta.get("form") == "screenshot" and tesseract_cmd() is None:
            skipped += 1
            continue
        started = time.perf_counter()
        report = seed_report(folder)
        times.append(time.perf_counter() - started)
        unverified += any(c.status == Status.UNVERIFIED for c in report.checks)
        fired = {c.id for c in report.checks if c.status == Status.WARNING}
        expected = set(meta["expected_signals"])
        for group in {meta.get("language"), meta.get("form")} - {None, "english"}:
            g = groups.setdefault(group, Counter())
            if meta["label"] == "genuine":
                g["genuine"] += 1
                g["false_alarms"] += bool(fired - expected)
            else:
                g["scams"] += 1
                g["caught"] += bool(fired)
        for s in expected:
            totals[s] += 1
            hits[s] += s in fired
        if meta["label"] == "genuine":
            genuine += 1
            if fired - expected:
                false_alarms += 1
                details.append(f"  false alarm  {meta['id']}: {', '.join(sorted(fired - expected))}")
        else:
            scams += 1
            caught += bool(fired)
            if expected - fired:
                details.append(f"  missed       {meta['id']}: {', '.join(sorted(expected - fired))}")
    times.sort()
    return {
        "fixtures": {"passed": sum(r.ok for r in fixtures), "total": len(fixtures)},
        "failed_fixtures": [f"{r.id}  {r.case}" for r in fixtures if not r.ok],
        "scams": {"total": scams, "caught": caught},
        "genuine": {"total": genuine, "false_alarms": false_alarms},
        "missed_signals": {s: totals[s] - hits[s] for s in sorted(totals)},
        "signal_totals": {s: totals[s] for s in sorted(totals)},
        "unverified": unverified,
        "skipped_screenshots": skipped,
        "groups": {k: dict(v) for k, v in sorted(groups.items())},
        "p95_ms": round(1000 * times[max(0, int(0.95 * len(times)) - 1)], 1) if times else 0.0,
        "details": details,
    }


def show(m: dict) -> None:
    f, s, g = m["fixtures"], m["scams"], m["genuine"]
    flagged = s["caught"] + g["false_alarms"]
    total = s["total"] + g["total"]
    print("OfferSeal harness. All samples are SYNTHETIC.\n")
    print(f"Signed-letter fixtures: {f['passed']}/{f['total']} give their expected result")
    for line in m["failed_fixtures"]:
        print(f"  FAIL {line}")
    print("\nSeed set (synthetic)")
    print(f"  scams with at least one warning:      {s['caught']}/{s['total']}")
    print(f"  genuine offers with a false alarm:    {g['false_alarms']}/{g['total']}")
    print(f"  precision (flagged that are scams):   {s['caught']}/{flagged}")
    print(f"  with a 'could not verify' result:     {m['unverified']}/{total}")
    print(f"  p95 time per sample (offline):        {m['p95_ms']} ms")
    for name, g in m["groups"].items():
        print(
            f"  {name:<10} scams warned {g.get('caught', 0)}/{g.get('scams', 0)}, "
            f"genuine flagged {g.get('false_alarms', 0)}/{g.get('genuine', 0)}"
        )
    if m["skipped_screenshots"]:
        print(f"  screenshots skipped (no Tesseract here): {m['skipped_screenshots']}")
    print("  per-check recall on expected signals:")
    for sig, n in m["signal_totals"].items():
        print(f"    {sig:<20} {n - m['missed_signals'][sig]}/{n}")
    if m["details"]:
        print("\n".join(["", "Details:", *m["details"]]))


def worse(m: dict, base: dict) -> list[str]:
    """What got worse than the baseline. Adding samples is fine; missing more of them is not."""
    problems = []
    if m["failed_fixtures"]:
        problems.append(f"{len(m['failed_fixtures'])} signed-letter fixture(s) fail")
    missed, was_missed = m["scams"]["total"] - m["scams"]["caught"], base["scams"]["total"] - base["scams"]["caught"]
    if missed > was_missed:
        problems.append(f"scams with no warning: {missed}, was {was_missed}")
    if m["genuine"]["false_alarms"] > base["genuine"]["false_alarms"]:
        problems.append(f"false alarms: {m['genuine']['false_alarms']}, was {base['genuine']['false_alarms']}")
    for sig, n in m["missed_signals"].items():
        if n > base["missed_signals"].get(sig, 0):
            problems.append(f"{sig} missed {n} time(s), was {base['missed_signals'].get(sig, 0)}")
    s, g = m["scams"], m["genuine"]
    if s["total"] and s["caught"] / s["total"] < FLOORS["recall"]:
        problems.append(f"scams warned about: {s['caught']}/{s['total']}, below the floor of {FLOORS['recall']:.0%}")
    if g["total"] and g["false_alarms"] / g["total"] > FLOORS["false_alarm_rate"]:
        problems.append(
            f"genuine offers flagged: {g['false_alarms']}/{g['total']}, above the floor of "
            f"{FLOORS['false_alarm_rate']:.0%}"
        )
    return problems


def record(m: dict) -> None:
    keep = ("fixtures", "scams", "genuine", "missed_signals")
    data = {"recorded": date.today().isoformat(), "synthetic": True, **{k: m[k] for k in keep}}
    BASELINE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"\nRecorded the baseline in {BASELINE.name}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.run", description=__doc__.split("\n\n")[0])
    parser.add_argument("--gate", action="store_true", help="fail if results are worse than eval/baseline.json")
    parser.add_argument("--update-baseline", action="store_true", help="record the current results as the baseline")
    parser.add_argument("--need-ocr", action="store_true", help="with --gate, fail if screenshots were skipped")
    a = parser.parse_args(argv)
    m = measure()
    show(m)
    if a.update_baseline:
        record(m)
    if a.gate:
        base = json.loads(BASELINE.read_text(encoding="utf-8"))
        problems = worse(m, base)
        if a.need_ocr and m["skipped_screenshots"]:
            problems.append(f"{m['skipped_screenshots']} screenshot sample(s) skipped: Tesseract was not found")
        print(f"\nGate against the baseline of {base['recorded']}: {'FAILED' if problems else 'passed'}")
        for p in problems:
            print(f"  worse: {p}")
        return 1 if problems else 0
    return 1 if m["failed_fixtures"] else 0


if __name__ == "__main__":
    sys.exit(main())
