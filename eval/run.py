"""The harness. Run: python -m eval.run

Prints the signed-letter fixture results, recall on the seed scams and false alarms on the seed genuine
offers. Every number here comes from SYNTHETIC samples and says nothing about real-world accuracy.
CI runs this but does not gate on it yet.
"""

from __future__ import annotations

import sys
from collections import Counter

from eval.fixtures import fixture_dirs, load_seed, run_fixture, seed_dirs
from hireproof import engine
from hireproof.report import Document, Status


def main() -> int:
    print("HireProof harness. All samples are SYNTHETIC.\n")
    print("Signed-letter fixtures")
    results = [run_fixture(d) for d in fixture_dirs()]
    for r in results:
        mark = "ok  " if r.ok else "FAIL"
        extra = "" if r.ok else f"  expected {r.expected}, got { {k: r.got.get(k) for k in r.expected} }"
        print(f"  {mark} {r.id}  {r.case}{extra}")
    passed = sum(r.ok for r in results)
    print(f"  {passed}/{len(results)} fixtures give their expected result\n")

    scams = caught = 0
    genuine = false_alarms = 0
    signal_hits: Counter[str] = Counter()
    signal_total: Counter[str] = Counter()
    misses: list[str] = []
    for folder in seed_dirs():
        meta, text = load_seed(folder)
        report = engine.run(Document(text=text))
        fired = {c.id for c in report.checks if c.status == Status.WARNING}
        expected = set(meta["expected_signals"])
        for s in expected:
            signal_total[s] += 1
            signal_hits[s] += s in fired
        if meta["label"] == "genuine":
            genuine += 1
            unexpected = fired - expected
            if unexpected:
                false_alarms += 1
                misses.append(f"  false alarm  {meta['id']}: {', '.join(sorted(unexpected))}")
        else:
            scams += 1
            caught += bool(fired)
            if expected - fired:
                misses.append(f"  missed       {meta['id']}: {', '.join(sorted(expected - fired))}")

    print("Seed set (synthetic)")
    print(f"  scams with at least one warning:      {caught}/{scams}")
    print(f"  genuine offers with a false alarm:    {false_alarms}/{genuine}")
    print("  per-check recall on expected signals:")
    for s in sorted(signal_total):
        print(f"    {s:<20} {signal_hits[s]}/{signal_total[s]}")
    if misses:
        print("\n".join(["", "Details:", *misses]))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
