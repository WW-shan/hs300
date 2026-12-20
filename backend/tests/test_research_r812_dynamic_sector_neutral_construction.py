from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r812_dynamic_sector_neutral_construction.py"
SPEC = importlib.util.spec_from_file_location("research_r812_sector_neutral_test", RUNNER)
assert SPEC is not None and SPEC.loader is not None
r812 = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = r812
SPEC.loader.exec_module(r812)


def test_pit_industry_asof_join_never_uses_future_labels() -> None:
    members = pl.DataFrame(
        {
            "symbol": ["A", "A", "A", "B"],
            "date": [
                date(2024, 1, 1),
                date(2024, 2, 1),
                date(2024, 3, 1),
                date(2024, 2, 1),
            ],
        },
        schema={"symbol": pl.String, "date": pl.Date},
    )
    history = pl.DataFrame(
        {
            "symbol": ["A", "A", "B"],
            "effective_date": [date(2023, 1, 1), date(2024, 2, 10), date(2024, 1, 1)],
            "industry_pit": ["Old", "New", None],
        },
        schema={"symbol": pl.String, "effective_date": pl.Date, "industry_pit": pl.String},
    )

    joined = r812.join_pit_industry(members, history)
    actual = {
        (row["symbol"], row["date"]): (row["industry_pit"], row["effective_date"])
        for row in joined.iter_rows(named=True)
    }

    assert actual[("A", date(2024, 1, 1))] == ("Old", date(2023, 1, 1))
    assert actual[("A", date(2024, 2, 1))] == ("Old", date(2023, 1, 1))
    assert actual[("A", date(2024, 3, 1))] == ("New", date(2024, 2, 10))
    assert actual[("B", date(2024, 2, 1))] == (None, date(2024, 1, 1))
    assert all(
        effective is None or effective <= day
        for (_symbol, day), (_industry, effective) in actual.items()
    )


def test_within_industry_ranks_are_scale_invariant_and_fallback_for_small_groups() -> None:
    day = date(2024, 1, 2)
    scores = pl.DataFrame(
        {
            "symbol": ["a1", "a2", "a3", "b1", "b2", "b3", "s1", "s2", "n1"],
            "date": [day] * 9,
            "score": [1.0, 2.0, 3.0, 100.0, 200.0, 300.0, 4.0, 5.0, 400.0],
        },
        schema={"symbol": pl.String, "date": pl.Date, "score": pl.Float64},
    )
    industries = pl.DataFrame(
        {
            "symbol": ["a1", "a2", "a3", "b1", "b2", "b3", "s1", "s2", "n1"],
            "date": [day] * 9,
            "industry_pit": ["A", "A", "A", "B", "B", "B", "Small", "Small", None],
        },
        schema={"symbol": pl.String, "date": pl.Date, "industry_pit": pl.String},
    )

    ranked = r812.within_industry_percentile_scores(scores, industries, ["score"])
    values = dict(
        ranked.select("symbol", "score_sector_neutral").iter_rows()
    )

    assert [values[symbol] for symbol in ("a1", "a2", "a3")] == [0.0, 50.0, 100.0]
    assert [values[symbol] for symbol in ("b1", "b2", "b3")] == [0.0, 50.0, 100.0]
    assert values["s1"] == pytest.approx(37.5)
    assert values["s2"] == pytest.approx(50.0)
    assert values["n1"] == pytest.approx(100.0)


def test_nonmember_score_guard_requires_nan_outside_membership() -> None:
    membership = np.array([[True, False], [False, True]], dtype=bool)
    scores = np.array([[1.0, np.nan], [np.nan, 2.0]])

    r812.validate_nonmember_score_guard({"score": scores}, membership)

    with pytest.raises(ValueError, match="nonmember score is finite"):
        r812.validate_nonmember_score_guard(
            {"score": np.array([[1.0, 3.0], [np.nan, 2.0]])}, membership
        )


def test_candidate_pipeline_noop_industry_map_covers_dynamic_axis() -> None:
    @dataclass(frozen=True)
    class Config:
        params: dict
        symbols: list[str]
        start: date
        end: date
        max_positions: int
        max_exposure_pct: float
        hs300: bool
        stamp_tax_schedule: str | None
        overrides: dict

    dynamic_symbols = [f"S{index:03d}" for index in range(422)]
    config = Config(
        params={},
        symbols=["fixed-universe-symbol"],
        start=date(2022, 5, 5),
        end=date(2026, 11, 5),
        max_positions=10,
        max_exposure_pct=1.0,
        hs300=False,
        stamp_tax_schedule=None,
        overrides={},
    )

    configured = r812._configure_variant(
        config,
        "dyn_r714_sector_neutral_p20_c2",
        "full",
        "2x",
        symbols=dynamic_symbols,
    )
    industry_map = configured.params["industry_by_symbol"]

    assert set(industry_map) == set(dynamic_symbols)
    assert len(set(industry_map.values())) == 422


def test_r802_member_removal_emits_exit_signal() -> None:
    from app.backtest.matrix import make_signal_matrix
    from r802_dynamic_inputs import MEMBER_REMOVED_SIGNAL

    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    symbols = ["A", "B"]
    membership = pl.DataFrame(
        {
            "symbol": ["A", "A", "B", "B", "B"],
            "date": [dates[0], dates[1], *dates],
        },
        schema={"symbol": pl.String, "date": pl.Date},
    )
    signal = make_signal_matrix(
        (3, 2),
        entry=np.ones((3, 2), dtype=np.uint8),
        exit=np.zeros((3, 2), dtype=np.uint8),
        score=np.ones((3, 2), dtype=np.float32),
    )
    class MatrixStrategy:
        def compute_signals(self, _data: object, _params: dict) -> object:
            return signal

    market = SimpleNamespace(symbols=tuple(symbols), timestamp_labels=tuple(dates))
    strategy = SimpleNamespace(matrix_strategy=MatrixStrategy())
    membership_mask = np.array(
        [[True, True], [True, True], [False, True]], dtype=bool
    )
    industry_axis = np.array(
        [["Growth", "Defensive"]] * len(dates), dtype=object
    )
    with r812._bounded_industry_member_strategy(
        strategy,
        market,
        membership,
        membership_mask,
        industry_axis,
        max_positions=2,
        industry_cap=1,
    ):
        actual = strategy.matrix_strategy.compute_signals(market, {})
    removal_code = actual.exit_signal_ids.index(MEMBER_REMOVED_SIGNAL)

    assert actual.entry[:, 0].tolist() == [1, 1, 0]
    assert actual.exit[2, 0] == 1
    assert actual.exit_signal_code[2, 0] == removal_code
    assert actual.exit_signal_ids[removal_code] == "r802_member_removed"


def test_preregistration_payload_validates_project_formal_bindings(tmp_path: Path) -> None:
    digest = hashlib.sha256(b"r812-test-binding").hexdigest()
    hashes = {f"kline_tree_{window}": digest for window in r812.WINDOWS}
    matrix_windows = {
        window: {
            "symbols": 422,
            "dates": 2,
            "rows": 844,
            "close_sha256": digest,
            "symbols_sha256": digest,
            "dates_sha256": digest,
        }
        for window in r812.WINDOWS
    }
    prepared = {"windows": matrix_windows, "score_binding": {}}
    payload = r812.preregistration_payload(
        ROOT,
        input_hashes=hashes,
        prepared_matrix=prepared,
        created_at=datetime(2026, 12, 19, 12, 0, tzinfo=UTC),
    )

    prereg = r812.validate_preregistration_payload(payload)

    assert prereg.research_type == "project_formal"
    assert prereg.data_source == "project"
    assert prereg.parameters["trial_family_id"] == r812.TRIAL_FAMILY_ID
    assert prereg.parameters["portfolio_binding_required"] is True
    assert len(prereg.parameters["windows"]) == 7
    assert len(prereg.parameters["run_plan"]) == 39
    assert prereg.parameters["standard_validation"]["gbm"]["path_count"] == 100

    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    prereg_path = tmp_path / "r812-preregistration.json"
    prereg_path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    Path(str(prereg_path) + ".sha256").write_text(
        f"{digest} {prereg_path.name}\n", encoding="utf-8"
    )
    observed_heads: list[str] = []

    def verify_git_push() -> str:
        observed_heads.append("test-head")
        return "test-head"

    frozen, frozen_digest, head = r812.verify_frozen_preregistration(
        prereg_path, verify_git_push_fn=verify_git_push
    )

    assert frozen["research_id"] == r812.RESEARCH_ID
    assert frozen_digest == digest
    assert head == "test-head"
    assert observed_heads == ["test-head"]


def test_report_includes_both_benchmarks_oos_and_statutory_delta() -> None:
    profile = {
        "annualized_return": 0.1,
        "annualized_excess": 0.02,
        "sharpe": 1.1,
        "excess_sharpe": 0.5,
        "sortino": 1.5,
        "calmar": 0.7,
        "max_drawdown": -0.2,
        "realized_beta": 0.8,
        "tracking_error": 0.1,
        "upside_capture": 0.9,
        "downside_capture": 1.0,
        "total_excess": 0.04,
    }
    oos_segment = {
        "price_index": profile,
        "official_total_return": profile,
    }
    run = {
        "variant": "dyn_r714_sector_neutral_p20_c2",
        "window": "full",
        "cost": "2x",
        "run_id": "test-run",
        "benchmarks": {"price_index": profile, "official_total_return": profile},
        "oos_2025_2026": {
            "combined_2025_01_01_to_2026_11_05": oos_segment,
            "validation_2025_01_01_to_2025_10_13": oos_segment,
            "recent_2025_10_14_to_2026_11_05": oos_segment,
        },
        "statutory_stamp_tax_delta": {
            "net_return_delta": -0.01,
            "annualized_net_return_delta": -0.002,
        },
    }
    report = r812._markdown(
        {"runs": [run], "official_snapshot_sha256": "a" * 64},
        {
            "variants": {"control": {}, "candidate_1": {}, "candidate_2": {}},
            "receipt": {"gbm": {"status": "pass", "constraints": {"errors": []}}},
        },
    )

    assert "IR 000300 / H00300" in report
    assert "validation_2025_01_01_to_2025_10_13" in report
    assert "recent_2025_10_14_to_2026_11_05" in report
    assert "Statutory Stamp-Tax Delta" in report
    assert "0.500" in report
    assert "-1.000%" in report

