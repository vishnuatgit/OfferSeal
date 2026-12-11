"""Measure the meaning thresholds on labelled job/CV line pairs (eval/meaning/pairs.json, synthetic).

    python -m eval.meaning_check          # print precision and recall for each band
    python -m eval.meaning_check --gate   # also fail below the floors

Needs the meaning model (OFFERSEAL_EMBED_MODEL); CI runs it inside the Docker image, where the model is.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from offerseal import meaning

PAIRS = Path(__file__).parent / "meaning" / "pairs.json"
# Floors: what the bands promise. "Close" should almost always be the same work; "related or close" should
# rarely be unrelated work; and an unrelated line should never be called close.
FLOORS = {"close_precision": 0.75, "related_precision": 0.95, "different_called_close": 0}


def score(pairs: list[dict], encode) -> list[float]:
    return [float(meaning.matrix([p["job"]], [p["cv"]], encode)[0, 0]) for p in pairs]


def measure(pairs: list[dict], scores: list[float], close: float, related: float) -> dict:
    labels = [p["label"] for p in pairs]
    is_close = [s >= close for s in scores]
    is_related = [s >= related for s in scores]

    def share(hits: int, total: int) -> float:
        return round(hits / total, 3) if total else 1.0

    return {
        "close_precision": share(
            sum(c and lab == "same" for c, lab in zip(is_close, labels, strict=True)), sum(is_close)
        ),
        "close_recall": share(
            sum(c and lab == "same" for c, lab in zip(is_close, labels, strict=True)), labels.count("same")
        ),
        "related_precision": share(
            sum(r and lab != "different" for r, lab in zip(is_related, labels, strict=True)), sum(is_related)
        ),
        "related_recall": share(
            sum(r and lab != "different" for r, lab in zip(is_related, labels, strict=True)),
            len(labels) - labels.count("different"),
        ),
        "different_called_close": sum(c and lab == "different" for c, lab in zip(is_close, labels, strict=True)),
        "different_called_related": sum(r and lab == "different" for r, lab in zip(is_related, labels, strict=True)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gate", action="store_true", help="fail below the floors")
    parser.add_argument("--sweep", action="store_true", help="also show other thresholds")
    a = parser.parse_args(argv)
    encode = meaning.encoder()
    if encode is None:
        print("The meaning model is not installed (set OFFERSEAL_EMBED_MODEL); nothing measured.")
        return 1 if a.gate else 0
    pairs = json.loads(PAIRS.read_text(encoding="utf-8"))["pairs"]
    scores = score(pairs, encode)
    m = measure(pairs, scores, meaning.CLOSE, meaning.RELATED)
    size = f"{len(pairs)} labelled pairs (synthetic)"
    print(f"Meaning thresholds on {size}: close {meaning.CLOSE}, related {meaning.RELATED}")
    for name, value in m.items():
        print(f"  {name:26} {value}")
    if a.sweep:
        by = {
            lab: sorted(s for s, p in zip(scores, pairs, strict=True) if p["label"] == lab)
            for lab in ("same", "related", "different")
        }
        for lab, s in by.items():
            print(f"  {lab:9} min {s[0]:.2f}  median {s[len(s) // 2]:.2f}  max {s[-1]:.2f}")
    if a.gate:
        failed = [
            f"{k} {m[k]} (floor {v})"
            for k, v in FLOORS.items()
            if (m[k] > v if k == "different_called_close" else m[k] < v)
        ]
        if failed:
            print("Below the floors: " + "; ".join(failed))
            return 1
        print("Meaning thresholds: passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
