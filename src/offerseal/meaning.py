"""Meaning match: for each line of a job description, the line of a CV closest in meaning.

It uses a small embedding model that runs on this server (model2vec with minishlab/potion-base-8M, MIT licence,
about 30 MB), so a CV never leaves it. The model is optional: install `offerseal[ai]`, download it with
`python scripts/get_model.py`, and point OFFERSEAL_EMBED_MODEL at the folder. Without it, the rest still works.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable, Sequence

log = logging.getLogger("offerseal.meaning")
MODEL_ENV = "OFFERSEAL_EMBED_MODEL"
# Measured on 50 labelled synthetic pairs (eval/meaning/pairs.json, `python -m eval.meaning_check --sweep`,
# 11 Dec 2026): unrelated lines score at most 0.18, so RELATED = 0.22 lets none in and finds 91% of related work
# (0.24 found 85%). CLOSE stays at 0.40: raising it gains little precision until 0.50, which misses half the
# same-work pairs. Close is shown with a tick and related with a question mark; neither changes any ranking.
CLOSE = 0.40  # the same thing in other words
RELATED = 0.22  # probably about the same work, worded differently
MAX_JOB_LINES = 25
MAX_CV_LINES = 150

Encode = Callable[[Sequence[str]], "object"]  # lines -> an array of vectors, one row per line

_model = None
_tried = False
_lock = threading.Lock()


def configured() -> bool:
    """True when a model folder is set, without loading it (for showing the fields that use it)."""
    path = os.environ.get(MODEL_ENV, "")
    return bool(path) and os.path.isdir(path)


def encoder() -> Encode | None:
    """The model's encode function, loaded once on first use; None when it isn't installed or configured."""
    global _model, _tried
    with _lock:
        if not _tried:
            _tried = True
            path = os.environ.get(MODEL_ENV, "")
            if path and os.path.isdir(path):
                try:
                    from model2vec import StaticModel

                    _model = StaticModel.from_pretrained(path)
                except Exception as exc:  # noqa: BLE001 - the ATS check works without it
                    log.warning("meaning model not loaded: %s", type(exc).__name__)
        return _model.encode if _model is not None else None


PLACE = 0.30  # a missing skill's line in the job and a CV line: probably where the skill was used


def matrix(a: list[str], b: list[str], encode: Encode):
    """Cosine similarity of every line of `a` with every line of `b` (rows: a)."""
    import numpy as np

    vectors = np.asarray(encode([*a, *b]), dtype=np.float32)
    vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)
    return vectors[: len(a)] @ vectors[len(a) :].T


def closest(job: list[str], cv: list[str], encode: Encode) -> list[tuple[str, str, float]]:
    """(job line, closest CV line, similarity from -1 to 1) for each job line."""
    job, cv = job[:MAX_JOB_LINES], cv[:MAX_CV_LINES]
    if not job or not cv:
        return []
    sims = matrix(job, cv, encode)
    best = sims.argmax(axis=1)
    return [(line, cv[int(best[i])], float(sims[i, best[i]])) for i, line in enumerate(job)]
