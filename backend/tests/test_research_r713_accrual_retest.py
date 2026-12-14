import sys
from datetime import date
from hashlib import sha256
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r713_accrual_retest as r


def test_same_day_and_nonfinite_new_report_do_not_look_ahead_or_fill_old_values(monkeypatch):
    fri, mon, tue = [date(2026, 4, d) for d in (24, 27, 28)]
    snapshot = pl.DataFrame(
        {
            "symbol": ["A", "A", "B", "B"],
            "period_end": [date(2026, 3, 31), date(2025, 12, 31)] * 2,
            "_announce_accrual": [fri, fri, mon, fri],
            "accrual": [-0.02, 0.12, float("inf"), 0.0],
        }
    )
    monkeypatch.setattr(r.shared, "POOL_SHA256", sha256(b"A\0B\0C\0").hexdigest())
    monkeypatch.setattr(r, "load_fundamental_snapshot", lambda path: snapshot)
    frame, counts = r.raw_factor([fri, mon, tue], ["A", "B", "C"])
    assert frame.rows() == [(mon, "A", -0.02), (mon, "B", 0.0), (tue, "A", -0.02)]
    assert counts["stock_days"] == 9 and counts["available"] == 3
    monkeypatch.setattr(r, "load_fundamental_snapshot", lambda path: None)
    with pytest.raises(ValueError, match="snapshot"):
        r.raw_factor([mon], ["A", "B", "C"])


def test_wrong_pool_or_post_cutoff_input_rejected_before_reading_data(monkeypatch):
    monkeypatch.setattr(r, "load_fundamental_snapshot", lambda path: None)
    with pytest.raises(ValueError, match="pool"):
        r.raw_factor([date(2026, 11, 5)], ["A"])
    monkeypatch.setattr(r.shared, "POOL_SHA256", sha256(b"A\0").hexdigest())
    with pytest.raises(ValueError, match="dates"):
        r.raw_factor([date(2026, 11, 6)], ["A"])


def _panel(m):
    raw = [*map(float, range(30)), None]
    raw[4], raw[25] = raw[25], raw[4]
    return pl.DataFrame(
        {
            "date": [date(2024, 9, 2)] * 31,
            "symbol": [f"{i:02d}" for i in range(31)],
            "core_score": [float(i**2) / 10 for i in range(31)],
            "_r657_rank_ep_raw": [1.0] * 31,
            "_r657_rank_cash_quality_residual": [0.75] * 31,
            **{f"_r635_core_rank_{k}": [0.5] * 31 for k in m.FACTORS},
            "accrual": raw,
        }
    )


def test_low_rank_then_intercept_on_ranked_core_then_high_residual_score():
    m = r._round()
    frame = m.score_panel(_panel(m))
    # Swapping ranks 5 and 26 changes the slope by 21² / (29 * sum((rank - 15.5)²)).
    assert frame[r.RAW_RANK][4] == pytest.approx(4 / 29)
    assert frame[r.RESIDUAL][0] == pytest.approx(14.5 * 441 / (29 * 2247.5))
    assert frame[m.engine.RAW_RANK_FIELD].gather([0, 4, 25, 29]).to_list() == pytest.approx(
        [28 / 29, 0.0, 1.0, 1 / 29]
    )
    num = 13 * 0.5 + 0.25 * 0.75
    assert frame[m.CONTROL][0] == pytest.approx(100 * num / 13.25)
    assert frame[m.CANDIDATE][0] == pytest.approx(100 * (num + 0.05 * 28 / 29) / 13.30)
    assert frame[m.CANDIDATE][-1] == frame[m.CONTROL][-1]


def test_less_than_thirty_pairs_keeps_control_even_if_thirty_accruals_exist():
    m = r._round()
    panel = _panel(m).with_columns(pl.when(pl.col("symbol") != "01").then("core_score"))
    frame = m.score_panel(panel)
    assert frame[r.RAW_RANK].count() == 30
    assert frame[m.engine.RAW_RANK_FIELD].count() == 0
    assert frame[m.CANDIDATE].equals(frame[m.CONTROL])


def test_binding_matches_r683_and_watch_without_changing_holder_round():
    m = r._round()
    holder = r.shared._private_round(r.shared)
    assert holder.engine.FACTOR_DIRECTION == "high" and holder.engine.FACTOR_MODE == "raw"
    assert m.engine is not holder.engine
    assert len(m.run_rows()) == 24 and {row["variant"] for row in m.run_rows()} == {
        "static13_cq",
        "static13_cq_accrual_low_rank_core_residual_w0p05",
    }
    base = m.engine.candidate_spec()
    plan = {
        "parameters": {
            "candidate_binding": base,
            "source_results": {
                "r683_accrual": r.shared.prior.SOURCES["R683"][2],
            },
        },
        "input_hashes": {},
    }
    r._bind_r683(plan)
    assert base["factor_direction"] == "low" and base["factor_mode"] == "rank-core-residual"
    assert base["factor_id"] == "accrual" and base["candidate_weight"] == 0.05
    assert base["definition_fingerprint"] != base["resolver_fingerprint"]
    assert plan["parameters"]["candidate_policy"]["inherits_posthoc_state_label"] is False
    assert plan["input_hashes"]["r683_watch_v10"] and plan["input_hashes"]["r683_preregistration"]
    base["factor_direction"] = "high"
    with pytest.raises(ValueError, match="R683"):
        r._bind_r683(plan)
