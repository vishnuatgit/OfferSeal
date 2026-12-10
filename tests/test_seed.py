import pytest

from eval.fixtures import load_seed, seed_dirs, seed_report
from hireproof.report import Status

SEEDS = seed_dirs()


def test_forty_synthetic_samples_load():
    assert len(SEEDS) == 40
    labels = [load_seed(d)[0]["label"] for d in SEEDS]
    assert labels.count("genuine") == 20
    assert all(load_seed(d)[0]["synthetic"] is True for d in SEEDS)


@pytest.mark.parametrize("folder", SEEDS, ids=lambda p: p.name)
def test_seed_sample(folder):
    meta, _text = load_seed(folder)
    fired = {c.id for c in seed_report(folder).checks if c.status == Status.WARNING}
    assert set(meta["expected_signals"]) <= fired
    assert not fired & set(meta["must_not_fire"])
