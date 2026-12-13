import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r692_industry_attribution as r


def profile(**rows):
    return {
        "total_return": sum(rows.values()) / 1e6,
        "concentration_diagnostics": {
            "industry": {
                "industry_coverage": 1.0,
                "rows": [{"key": k, "net_pnl": v} for k, v in rows.items()],
            }
        },
    }


def test_unmatched_and_tied_industries():
    delta = r.difference(profile(A=20, B=10), profile(B=-10, C=40))
    assert delta == {"A": -20, "B": -20, "C": 40}
    assert r.worst(delta) == ["A", "B"]
    assert not r.changed(["A", "B"], ["B"])
    assert r.changed(["A"], ["B"])
    assert not r.changed([], ["B"])
    assert r.worst({"A": 0, "B": 2}) == []


@pytest.mark.parametrize("value", [None, True, float("nan"), 100])
def test_unreconciled_pnl_is_not_zero(value):
    other = profile(A=300)
    other["concentration_diagnostics"]["industry"]["rows"][0]["net_pnl"] = value
    with pytest.raises(RuntimeError):
        r.difference(profile(A=20), other)


def test_exclude_seen_cases_and_strict_majority():
    rows = [
        {
            "id": k,
            "f3_changed": i < 6 or k in ("R690", "R691"),
            "sum_changed": True,
            "train_worst": ["A"],
        }
        for i, k in enumerate(r.SOURCES)
    ]
    summary = r.summarize(rows)
    assert summary["f3_count"] == 6 and not summary["supported"]
    assert summary["sum_count"] == 12 and summary["train_frequency"] == {"A": 12}
    rows[6]["f3_changed"] = True
    assert r.summarize(rows)["supported"]
