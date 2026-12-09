import pytest

from eval.fixtures import load_seed, seed_dirs
from hireproof import engine
from hireproof.report import Document, Status

SEEDS = seed_dirs()


def test_twenty_synthetic_samples_load():
    assert len(SEEDS) == 20
    labels = [load_seed(d)[0]["label"] for d in SEEDS]
    assert labels.count("genuine") == 10
    assert all(load_seed(d)[0]["synthetic"] is True for d in SEEDS)


@pytest.mark.parametrize("folder", SEEDS, ids=lambda p: p.name)
def test_seed_sample(folder):
    meta, text = load_seed(folder)
    fired = {c.id for c in engine.run(Document(text=text)).checks if c.status == Status.WARNING}
    assert set(meta["expected_signals"]) <= fired
    assert not fired & set(meta["must_not_fire"])
