import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r695_window_reset as r


def test_reset_compounds_each_side_and_detects_exact_tie():
    row = r.contrast([0.3, 0.1, 0.2, 0], [0.2, 0.32, 0, 0])
    assert row["continuous_pp"] == 10
    assert row["reset_pp"] == 0 and not row["retained"]
    assert row["gap_pp"] == 10
    assert r.contrast([0.1, 0.1, 0.2, -0.1], [0, 0, 0, 0])["reset_pp"] == 18.8


@pytest.mark.parametrize("bad", [True, None, float("inf"), float("nan")])
def test_missing_is_not_a_flat_window(bad):
    with pytest.raises(RuntimeError):
        r.contrast([0, 0.1, 0.1, bad], [0, 0, 0, 0])


def test_exclusions_majority_and_empty_denominator():
    rows = [{"id": k, "positive": k in r.SEEN, "retained": k in r.SEEN} for k in r.SOURCES]
    assert r.summarize(rows)["supported"] is None
    rows[0].update(positive=True, retained=True)
    rows[1].update(positive=True, retained=False)
    assert r.summarize(rows) == {"n": 2, "kept": 1, "supported": False}
    rows[1]["retained"] = True
    assert r.summarize(rows)["supported"] is True
