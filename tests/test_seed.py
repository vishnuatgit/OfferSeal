import pytest

from eval.fixtures import load_seed, seed_dirs, seed_report
from offerseal.extract import tesseract_cmd
from offerseal.report import Status

SEEDS = seed_dirs()


def test_the_synthetic_samples_load():
    assert len(SEEDS) == 60
    metas = [load_seed(d)[0] for d in SEEDS]
    assert [m["label"] for m in metas].count("genuine") == 28
    assert all(m["synthetic"] is True for m in metas)
    assert sum(m.get("language") in ("hindi", "hinglish") for m in metas) == 10
    assert sum(m.get("form") == "screenshot" for m in metas) == 5
    assert sum(m.get("form") == "job_post" for m in metas) == 5


@pytest.mark.parametrize("folder", SEEDS, ids=lambda p: p.name)
def test_seed_sample(folder):
    meta, _text = load_seed(folder)
    if meta.get("form") == "screenshot" and tesseract_cmd() is None:
        pytest.skip("Tesseract is not installed here; CI's accuracy gate reads the screenshots")
    fired = {c.id for c in seed_report(folder).checks if c.status == Status.WARNING}
    assert set(meta["expected_signals"]) <= fired
    assert not fired & set(meta["must_not_fire"])
