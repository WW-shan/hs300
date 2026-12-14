from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


@pytest.fixture(scope="module")
def r():
    import research_r708_margin_flow

    return research_r708_margin_flow


APRIL = date(2022, 4, 29)
FIRST = date(2022, 5, 5)
MAY = date(2022, 5, 31)
NEXT = date(2022, 6, 1)


def _quotes(days, symbols):
    return (
        pl.DataFrame({"date": days})
        .join(pl.DataFrame({"symbol": symbols}), how="cross")
        .with_columns(pl.lit(100.0).alias("amount"))
    )


def _snapshot(day, symbols, buys):
    return pl.DataFrame(
        {
            "symbol": symbols,
            "snapshot_date": [day] * len(symbols),
            "exchange": ["sse" if s.endswith(".SH") else "szse" for s in symbols],
            "financing_buy": pl.Series(buys, dtype=pl.Float64),
        }
    )


def _values(panel, day):
    return dict(panel.filter(pl.col("date") == day).select("symbol", "r708_raw").iter_rows())


def test_ratio_ranks_on_snapshot_amount_within_exchange_and_lags_one_market_day(r):
    sh = [f"{i:06}.SH" for i in range(30)]
    sz = [f"{i:06}.SZ" for i in range(30)]
    quotes = _quotes([FIRST, APRIL], sh + sz).with_columns(
        pl.when((pl.col("symbol") == sh[-1]) & (pl.col("date") == APRIL))
        .then(10_000.0)
        .otherwise(pl.col("amount"))
        .alias("amount")
    )
    snapshots = _snapshot(APRIL, [*sh, *sz, "999999.SH"], [*range(30), *([10] * 30), 0])
    panel = r.r708_feature_panel(quotes, snapshots)
    assert panel.columns == ["date", "symbol", "r708_raw"]
    assert panel.height == 120 and panel.equals(panel.sort("date", "symbol"))
    assert all(v is None for v in _values(panel, APRIL).values())
    values = _values(panel, FIRST)
    assert values[sh[0]] == pytest.approx(1 / 30)  # valid zero buy
    assert values[sh[-1]] == pytest.approx(2 / 30)  # 29 / 10,000 < 1 / 100
    assert values[sh[-2]] == 1.0
    assert values[sz[0]] == values[sz[-1]] == pytest.approx(15.5 / 30)
    assert "999999.SH" not in values


def test_new_snapshot_resets_entire_pool_even_if_missing_or_invalid(r):
    symbols = [f"{i:06}.SZ" for i in range(40)]
    quotes = (
        _quotes([APRIL, FIRST, MAY, NEXT], symbols)
        .filter(~((pl.col("date") == MAY) & (pl.col("symbol") == symbols[0])))
        .with_columns(
            pl.when((pl.col("date") == MAY) & pl.col("symbol").is_in(symbols[1:3]))
            .then(0.0)
            .otherwise(pl.col("amount"))
            .alias("amount")
        )
    )
    old = _snapshot(APRIL, symbols, range(40))
    new = _snapshot(MAY, symbols[:-1], [1, 1, 1, -1, float("nan"), float("inf"), None, *range(32)])
    panel = r.r708_feature_panel(quotes, pl.concat([new, old]))
    assert (
        r.r708_feature_panel(quotes, old)
        .filter(pl.col("date") <= MAY)
        .equals(panel.filter(pl.col("date") <= MAY))
    )
    assert _values(panel, MAY)[symbols[-1]] == 1.0
    values = _values(panel, NEXT)
    assert all(values[s] is None for s in [*symbols[:7], symbols[-1]])
    assert values[symbols[7]] == pytest.approx(1 / 32)
    assert values[symbols[-2]] == 1.0
    no_pool = _snapshot(MAY, ["999999.SZ"], [1])
    empty = r.r708_feature_panel(quotes, pl.concat([old, no_pool]))
    assert all(v is None for v in _values(empty, NEXT).values())


def test_threshold_uses_only_valid_same_exchange_pairs_and_calendar_is_bounded(r):
    sh = [f"{i:06}.SH" for i in range(31)]
    sz = [f"{i:06}.SZ" for i in range(30)]
    last = date(2026, 9, 30)
    days = [last, date(2026, 10, 15), date(2026, 10, 16), date(2026, 11, 5), date(2026, 11, 6)]
    quotes = _quotes(days, sh + sz).with_columns(
        pl.when((pl.col("date") == last) & (pl.col("symbol") == sh[0]))
        .then(float("inf"))
        .otherwise(pl.col("amount"))
        .alias("amount")
    )
    snapshots = _snapshot(last, sh + sz, [1, -2, *range(29), *range(30)])
    panel = r.r708_feature_panel(quotes, snapshots)
    assert panel["date"].unique().sort().to_list() == [last, days[2], days[3]]
    for day in days[2:4]:
        values = _values(panel, day)
        assert all(values[s] is None for s in sh)
        assert values[sz[-1]] == 1.0


def test_rejects_duplicate_quote_or_snapshot_keys(r):
    quotes = _quotes([APRIL, FIRST], ["000001.SZ"])
    snap = _snapshot(APRIL, ["000001.SZ"], [10])
    for q, s in ((pl.concat([quotes, quotes]), snap), (quotes, pl.concat([snap, snap]))):
        with pytest.raises(ValueError, match="duplicate"):
            r.r708_feature_panel(q, s)


def test_snapshot_files_are_paired_complete_and_limited_to_the_frozen_months(
    r, monkeypatch, tmp_path
):
    from calendar import monthrange

    monkeypatch.setattr(r, "ROOT", tmp_path)
    directory = tmp_path / "data/research/r50_margin"
    directory.mkdir(parents=True)
    for offset in range(55):
        year, month = divmod(2022 * 12 + 3 + offset, 12)
        month += 1
        last = date(year, month, monthrange(year, month)[1])
        day = {0: APRIL, 54: date(2026, 10, 30)}.get(offset, last)
        for exchange in ("sse", "szse"):
            (directory / f"{exchange}_{day}.parquet").touch()
    for day in ("2022-03-31", "2026-11-27", "2026-12-02"):
        (directory / f"sse_{day}.parquet").touch()
    paths = r.snapshot_paths()
    assert len(paths) == 110
    assert paths[0].name == "sse_2022-04-29.parquet"
    assert paths[-1].name == "szse_2026-10-30.parquet"
    paths[3].unlink()
    with pytest.raises(ValueError, match="snapshot"):
        r.snapshot_paths()


def test_margin_panel_checks_partition_keys_and_uses_only_required_columns(
    r, monkeypatch, tmp_path
):
    path = tmp_path / "sse_2022-04-29.parquet"
    monkeypatch.setattr(r, "snapshot_paths", lambda: [path])
    symbols = [f"{i:06}.SH" for i in range(30)]
    quotes = _quotes([APRIL, FIRST], symbols)
    snap = _snapshot(APRIL, symbols, range(30))
    snap.with_columns(pl.lit(0.0).alias("margin_balance")).write_parquet(path)
    assert r.margin_panel(quotes).equals(r.r708_feature_panel(quotes, snap))
    snap.with_columns(pl.lit(MAY).alias("snapshot_date")).write_parquet(path)
    with pytest.raises(ValueError, match="partition"):
        r.margin_panel(quotes)


def test_both_arms_use_static_fallback_and_only_the_candidate_ranks_flow_low(r):
    n = 31
    panel = pl.DataFrame(
        {
            "date": [FIRST] * n,
            "symbol": [f"{v:02}" for v in range(n)],
            "core_score": [50.0] * n,
            "_r657_rank_ep_raw": [1.0] * n,
            "_r657_rank_cash_quality_residual": [0.75] * n,
            **{f"_r635_core_rank_{key}": [0.5] * n for key in r.FACTORS},
            "_core_numerator": [999.0] * n,
            "_core_denominator": [11.0] * n,
            "_n_active": [13] * n,
            "_fallback": [False] * n,
            r.FACTOR_ID: [*map(float, range(n - 1)), None],
        }
    )
    scored = r.score_panel(panel)
    base = 100 * (6.5 + 0.25 * 0.75) / 13.25
    assert scored[r.CONTROL].to_list() == pytest.approx([base] * n)
    assert scored[r.CANDIDATE][0] == pytest.approx(100 * (6.5 + 0.25 * 0.75 + 0.05) / 13.30)
    assert scored[r.CANDIDATE][-2] == pytest.approx(100 * (6.5 + 0.25 * 0.75) / 13.30)
    assert scored[r.CANDIDATE][-1] == pytest.approx(base)
    assert scored.select(r.CONTROL, r.CANDIDATE).equals(
        r.score_panel(
            panel.with_columns(pl.lit(0.0).alias("_r657_rank_ep_raw"), pl.lit(0).alias("_n_active"))
        ).select(r.CONTROL, r.CANDIDATE)
    )


def test_first_trading_day_is_a_valuation_only(r):
    run = {
        "curve": [
            {"date": f"2024-01-0{i}", "value": value} for i, value in enumerate((100, 110, 99), 2)
        ],
        "trades": [],
        "start": "2024-01-01",
        "end": "2024-01-04",
        "stats": {"total_return": -0.01},
    }
    index = {"2024-01-02": 0.5, "2024-01-03": 0.01, "2024-01-04": -0.01}
    profile = r.aligned_profile(run, index)
    assert profile["observations"] == 2
    assert profile["benchmark_return"] == pytest.approx(-0.0001)
    assert profile["cumulative_excess"] == pytest.approx(-0.0099)
    with pytest.raises(ValueError, match="calendar"):
        r.aligned_profile(run, {"2024-01-04": 0.01})


def test_two_new_arms_with_equal_budget_without_legacy_replays(r):
    rows = r.run_rows()
    assert len(rows) == 24
    keys = {(x["variant"], x["window"], x["cost"]) for x in rows}
    assert len(keys) == 24
    for v in (r.CONTROL, r.CANDIDATE):
        assert {w for a, w, c in keys if a == v and c == "2x"} == set(r.runtime.ALL_WINDOWS)
        assert {w for a, w, c in keys if a == v and c == "3x"} == set(r.runtime.OUTER_WINDOWS)
        assert {w for a, w, c in keys if a == v and c == "5x"} == {"full"}
    assert r.engine.FACTOR_DIRECTION == "low"
    assert r.engine.CANDIDATE_WEIGHT == 0.05
    assert r.engine.VARIANTS == (r.CONTROL, r.CANDIDATE)
    assert r.runtime.CONTROL_VARIANT not in r.engine.VARIANTS
    assert r.engine.SCORE_FIELD != r.control_engine.SCORE_FIELD


def test_execution_routes_each_arm_and_binds_the_effective_manifest_config(r):
    from types import SimpleNamespace

    import research_factor_set_portfolio as portfolio

    from app.backtest.evidence import json_digest
    from app.backtest.strategy import StrategyBacktestService

    strategy = SimpleNamespace(meta={"params": [{"id": "defaulted", "default": 7}]})
    service = SimpleNamespace(
        _matrix_prepare_signature=lambda config: (config.strategy_id, tuple(config.symbols)),
        _config_to_dict=StrategyBacktestService._config_to_dict,
        _normalize_params=StrategyBacktestService._normalize_params,
        strategy_engine={"factor_rank_research": strategy},
    )
    prepared = SimpleNamespace(signature=("factor_rank_research", ("000001.SZ",)))
    loaded = dict(
        p5=SimpleNamespace(portfolio=portfolio),
        runtime_fixed={"industries": {"000001.SZ": "银行"}},
        prepared_by_window={"train": prepared},
        score_binding={"train": {r.CONTROL: "control", r.CANDIDATE: "candidate"}},
        service=service,
    )
    common = []
    for name, expected in ((r.CONTROL, r.control_engine), (r.CANDIDATE, r.engine)):
        row = dict(variant=name, window="train", cost="2x")
        arm, binding = r.execution(loaded, row)
        assert arm is expected and binding["prepared"] is prepared
        config = service._config_to_dict(binding["config"])
        config["params"] = {**config["params"], "defaulted": 7}
        assert r.config_digest(loaded, row) == json_digest(config)
        assert config["params"].pop("scoring") == {name: 1.0}
        assert config["params"].pop("directions") == {name: "high"}
        common.append(config)
    assert common[0] == common[1]


def test_missing_freeze_stops_before_loading_real_data(r, monkeypatch, tmp_path):
    monkeypatch.setattr(r, "PREREG", tmp_path / "not_there.json")
    monkeypatch.setattr(r, "prepare", lambda: pytest.fail("input access"))
    with pytest.raises(FileNotFoundError):
        r.main(["--run"])


@pytest.mark.parametrize("uplift", [-1, 1])
def test_synthetic_study_publishes_only_matched_static_arms(r, monkeypatch, uplift):
    import itertools
    from datetime import timedelta
    from types import SimpleNamespace

    counter = itertools.count(1)
    rows = [
        {"date": str(FIRST + timedelta(days=i)), "value": 100.0 + (i % 4) + i * 0.02}
        for i in range(90)
    ]
    benchmark = r.runtime.base._r644()._r554()
    monkeypatch.setattr(
        benchmark, "_load_hs300_returns", lambda _: {x["date"]: 0.0 for x in rows[1:]}
    )
    monkeypatch.setattr(benchmark, "_load_equal_weight_returns", lambda _: {})

    def fake_formal(loaded, row, prepared):
        i = next(counter)
        extra = uplift if row["variant"] == r.CANDIDATE else 0
        return dict(
            run_id=str(i),
            manifest_sha256=f"{i:064x}",
            manifest_path=f"backtest_runs/{i}.json",
            formal_evidence={},
            curve=[
                {**point, "value": point["value"] + extra * j * 0.01}
                for j, point in enumerate(rows)
            ],
            trades=[],
            stats={},
            trade_count=0,
        )

    arm = SimpleNamespace(_formal_run=fake_formal)
    monkeypatch.setattr(r, "execution", lambda *_: (arm, {}))
    monkeypatch.setattr(r.engine, "publish_research_artifacts", lambda *_, **kw: kw)
    panel = pl.DataFrame(
        {
            "date": [FIRST] * 31,
            **{
                col: list(range(31))
                for col in (
                    r.CONTROL,
                    "core_score",
                    r.engine.RAW_RANK_FIELD,
                    "_r657_rank_cash_quality_residual",
                )
            },
        }
    )
    loaded = dict(panel=panel, candidate_panel=panel, service=None)
    result = r.study(
        loaded,
        {"runner_sha256": "1" * 64, "parameters": {"source_results": {"x": "2" * 64}}},
        "3" * 64,
    )
    assert len(result["attachments"]) == 3
    metrics = result["result"].metrics
    assert len(metrics["runs"]) == 24
    assert metrics["selection"]["selection_eligible"] == (uplift > 0)
    assert metrics["validation_confirmation"]["validation_confirmed"] == (uplift > 0)
    assert metrics["train_comparison"]["continuous"]["total_return_delta"] == pytest.approx(
        uplift * 0.0089
    )
    assert metrics["train_comparison"]["folds"]["selection"]
    assert result["operation"] == "r708_margin_flow_published"
    assert result["result"].output_policy.active_version is None


def test_old_runtime_digests_are_replaced_without_losing_market_inputs(r):
    loaded = {
        "input_hashes": {
            "kline_tree_full": "price",
            "runtime_old": "legacy",
            "runtime_backtest_engine_py": "stale",
        },
        "current_runtime_binding": {
            "code_sha256": "current",
            "files": {"backtest/engine.py": "new"},
        },
    }
    assert r.current_inputs(loaded) == {
        "kline_tree_full": "price",
        "runtime_code_sha256": "current",
        "runtime_backtest_engine_py": "new",
    }
    assert loaded["input_hashes"]["runtime_old"] == "legacy"
