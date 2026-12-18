from __future__ import annotations

import builtins
import importlib.util
import math
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import polars as pl
import pytest
from polars.testing import assert_frame_equal

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r802_dynamic_membership.py"


def _preflight() -> Any:
    spec = importlib.util.spec_from_file_location("r802_preflight_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _prices(symbols: list[str], days: list[date], closes: list[float]) -> pl.DataFrame:
    tool = _preflight()
    return pl.DataFrame({
        "symbol": symbols, "date": days,
        **{name: closes for name in tool.PRICE_FIELDS},
        **{name: [None] * len(days) for name in tool.DEPENDENCIES},
    }, schema_overrides=dict.fromkeys(tool.DEPENDENCIES, pl.Float64))


@pytest.fixture
def helpers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple:
    monkeypatch.setenv("NUMBA_CACHE_DIR", str(tmp_path / "numba"))
    monkeypatch.setattr("sys.dont_write_bytecode", True)
    return _preflight()._runtime_helpers(ROOT)


def test_import_reads_no_inputs_or_historical_runners(monkeypatch: pytest.MonkeyPatch) -> None:
    original_import = builtins.__import__

    def guarded_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith(("research_", "build_alt_factor_data", "app.")):
            raise AssertionError(f"historical/application import: {name}")
        return original_import(name, *args, **kwargs)

    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("input I/O at module import")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    for name in ("read_bytes", "read_text", "glob"):
        monkeypatch.setattr(Path, name, blocked)
    monkeypatch.setattr(pl, "read_parquet", blocked)
    monkeypatch.setattr(pl, "scan_parquet", blocked)
    assert _preflight().RESEARCH_TYPE == "statistical_screen"


def test_whole_symbol_price_priority_keeps_gaps_and_raw_nulls() -> None:
    tool = _preflight()
    days = [date(2025, 1, i) for i in (2, 3, 6)]
    enriched = _prices(["A", "A", "B"], days, [10.0, 11.0, 20.0])
    supplement = _prices(["A"], [days[1]], [100.0]).with_columns(
        pl.lit(None, dtype=pl.Float64).alias("raw_close"))
    merged, report = tool.merge_prices(enriched, supplement)
    a = merged.filter(pl.col("symbol") == "A")
    assert a["date"].to_list() == [days[1]]
    assert a["close"].to_list() == [100.0]
    assert a["raw_close"].to_list() == [None]
    assert a["turnover_rate"].to_list() == [None]
    assert report["enriched_rows_discarded_for_supplement_symbols"] == 2
    assert report["overlap_comparison"]["close"]["finite_value_differences"] == 1
    assert merged.filter(pl.col("symbol") == "B")["close"].to_list() == [20.0]
    with pytest.raises(ValueError, match="duplicate"):
        tool.merge_prices(enriched, pl.concat([supplement, supplement]))
    with pytest.raises(ValueError, match="null symbol/date"):
        tool._unique(enriched.with_columns(pl.lit(None).alias("symbol")), "test")


def test_fixed_values_and_nulls_are_preserved_without_complete_case_screen() -> None:
    tool = _preflight()
    axis = pl.DataFrame({"symbol": ["A", "B", "C", "D"],
                         "date": [date(2025, 1, 2)] * 4})
    original = axis.with_columns(
        *[pl.Series(name, [None, 2.0, None, 4.0], dtype=pl.Float64) for name in tool.CORE])
    rebuilt = axis.with_columns(*[pl.lit(9.0).alias(name) for name in tool.SEVEN])
    assembled = tool.assemble_core(axis, original, rebuilt, ["A", "B"])
    assert assembled[tool.SEVEN[0]].to_list() == [None, 2.0, 9.0, 4.0]
    assert assembled[tool.OTHER_CORE[0]].to_list() == [None, 2.0, None, 4.0]
    assert_frame_equal(assembled.head(2), original.head(2))
    report = tool.coverage(axis, assembled, tool.CORE)
    assert report["expected_member_days"] == 4
    assert report["available_field_count_distribution"] == [
        {"available": 0, "len": 1}, {"available": 7, "len": 1},
        {"available": 13, "len": 2}]
    comparison = tool.compare_fields(original, rebuilt, tool.SEVEN)
    assert comparison[tool.SEVEN[0]]["null_mask_differences"] == 2
    assert comparison[tool.SEVEN[0]]["finite_value_differences"] == 2
    groups = tool.member_groups(axis, ["A", "B"], ["C"])
    assert groups["extension139"] == ["C", "D"]
    assert groups["supplement122"] == ["C"]
    assert groups["existing17"] == ["D"]


def test_price_diagnostics_uses_market_calendar_and_retains_empty_cases() -> None:
    tool = _preflight()
    days = [date(2025, 1, i) for i in (2, 3, 6)]
    prices = _prices(["A", "A"], [days[0], days[2]], [10.0, 11.0])
    members = pl.DataFrame({"symbol": ["A", "A"], "date": days[1:]})
    report = tool.price_diagnostics(members, prices, days)
    assert report["missing_price_rows"] == 1
    assert report["gap_observations_in_member_period"] == 1
    assert report["warmup"][0]["prices_before_first_member"] == 1
    assert report["field_coverage"]["fields"]["turnover_rate"]["finite"] == 0
    empty = tool.price_diagnostics(members.head(0), prices.head(0), [])
    assert empty["missing_price_rows"] == empty["gap_observations_in_member_period"] == 0
    assert empty["field_coverage"]["expected_member_days"] == 0


def test_existing_price_helpers_keep_warmup_nulls_and_ignore_future_prices(helpers: tuple) -> None:
    tool = _preflight()
    functions = {**helpers[0]}
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(100)]
    closes = [20.0 + i * 0.04 + math.sin(i * 0.7) for i in range(100)]
    prices = _prices(["A"] * 100, days, closes).with_columns(
        (pl.col("close") * 1.02).alias("high"),
        (pl.col("close") * 0.98).alias("low"),
        pl.when(pl.col("date") == days[85]).then(None).otherwise(pl.col("raw_close"))
        .alias("raw_close"))
    market = pl.DataFrame({"date": days,
                           "close": [100.0 + i * 0.05 + math.sin(i) for i in range(100)]})
    functions["_dividend_daily"] = lambda dates, symbols: prices.select(*tool.KEYS).with_columns(
        pl.lit(0.5).alias("dividend_ttm_cash"))
    original = tool.rebuild_seven(prices, market, days, ["A"], functions)
    expected_first = {"idio_vol_20d_low": 20, "idio_vol_40d_low": 40,
                      "idio_vol_60d_low": 60, "vol_of_vol_20d_low": 39,
                      "vol_of_vol_60d_low": 79, "cs_spread_60d": 60}
    for field, index in expected_first.items():
        assert original[field].head(index).null_count() == index
        assert original[field][index] is not None
    assert original["dividend_yield"][85] is None
    changed = prices.with_columns(*[
        pl.when(pl.col("date") >= days[90]).then(pl.col(field) * 2.0).otherwise(pl.col(field))
        .alias(field) for field in ("close", "high", "low", "raw_close")])
    rebuilt = tool.rebuild_seven(changed, market, days, ["A"], functions)
    assert_frame_equal(original.head(90), rebuilt.head(90))


def test_actual_dividend_pit_missing_sources_and_zero_are_distinct(
    helpers: tuple, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    import build_alt_factor_data as builder

    directory = tmp_path / "research/r89_dividend_growth"
    directory.mkdir(parents=True)
    pl.DataFrame({"symbol": ["A", "A"],
                  "announce_date": [date(2022, 12, 30), date(2024, 1, 2)],
                  "cash_per10": [10.0, 10.0], "split_multiplier": [1.0, 1.0]}
                 ).write_parquet(directory / "A.parquet")
    monkeypatch.setattr(builder, "DATA", tmp_path)
    result = helpers[0]["_dividend_daily"]([date(2024, 1, 2), date(2024, 1, 3)], ["A", "B"])
    assert result["symbol"].to_list() == ["A", "A"]
    assert result["dividend_ttm_cash"].to_list() == [0.0, 1.0]


def test_actual_holder_pit_source_conflicts_and_missingness(helpers: tuple, tmp_path: Path) -> None:
    tool = _preflight()
    announcements = [date(2023, 10, 20), date(2024, 3, 20)]
    source = pl.DataFrame([
        {"symbol": "A", "period_end": end, "announce_date": ann,
         "holder_rank": rank, "holder_name": f"holder{rank}"}
        for end, ann in zip([date(2023, 9, 30), date(2023, 12, 31)], announcements, strict=True)
        for rank in range(1, 11)])
    source.write_parquet(tmp_path / "A.parquet")
    days = [announcements[1], announcements[1] + timedelta(days=1)]
    loaded = tool._holder_source(tmp_path, ["A", "B"])
    result, _ = helpers[1](days, ["A", "B"], loaded)
    assert result.to_dicts() == [{"date": days[1], "symbol": "A", "raw": 1.0}]
    axis = pl.DataFrame({"symbol": ["A", "B"], "date": [days[1]] * 2})
    assert tool.coverage(axis, result, ("raw",))["fields"]["raw"]["finite"] == 1
    source.with_columns(pl.lit("B").alias("symbol")).write_parquet(tmp_path / "A.parquet")
    with pytest.raises(ValueError, match="symbol mismatch"):
        tool._holder_source(tmp_path, ["A"])


def test_financial_dependencies_keep_true_nulls(helpers: tuple) -> None:
    from app.backtest.fundamentals import attach_fundamental_factors

    days = [date(2024, 3, 20), date(2024, 3, 21), date(2024, 3, 22)]
    panel = _prices(["A", "A", "A", "B"], [*days, days[1]], [10.0] * 4).with_columns(
        pl.when(pl.col("date") == days[2]).then(None).otherwise(pl.col("raw_close"))
        .alias("raw_close"))
    snapshot = pl.DataFrame({"symbol": ["A"], "period_end": [date(2023, 12, 31)],
                             "_announce_metrics": [days[0]], "eps_basic": [2.0],
                             "_announce_ocf_ni": [days[0]], "ocf_ni": [0.8]})
    result = attach_fundamental_factors(panel, snapshot, ["ep_latest", "ocf_ni", "accrual"])
    assert result["ep_latest"].to_list() == [None, 0.2, None, None]
    assert result["ocf_ni"].to_list() == [None, 0.8, 0.8, None]
    assert result["accrual"].null_count() == 4
    assert (result["ocf_ni"] - result["accrual"]).null_count() == 4


def test_projected_hive_scan_and_output_are_read_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    tool = _preflight()
    directory = tmp_path / "date=2025-01-02"
    directory.mkdir()
    source = directory / "part.parquet"
    pl.DataFrame({"symbol": ["A"], "close": [10.0]}).write_parquet(source)
    scanned = tool._scan([source], ("close", "raw_close"), ["A"])
    assert scanned.to_dicts() == [{"symbol": "A", "date": date(2025, 1, 2),
                                   "close": 10.0, "raw_close": None}]
    calls = []
    monkeypatch.setattr(tool, "build_report", lambda root: calls.append(root) or {"status": "test"})
    with pytest.raises(SystemExit):
        tool.main(["--output", str(ROOT / "data/forbidden.json")])
    assert not calls
    with TemporaryDirectory(prefix="r802-preflight-test-", dir="/tmp") as temp:
        output = Path(temp) / "report.json"
        tool.main(["--output", str(output)])
        assert output.is_file()
        with pytest.raises(FileExistsError):
            tool.main(["--output", str(output)])
        assert len(calls) == 1
    assert "test" in capsys.readouterr().out


def test_preflight_classification_is_statistical_without_formal_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import audit_research_conformance as audit

    monkeypatch.setattr(audit, "_AMENDMENT_TYPES", {})
    result = audit.classify(SCRIPT, None)
    assert result["research_type"] == "statistical_screen"
    assert result["status"] == "diagnostic_statistical_screen"
    assert not result["formal_run_with_evidence"]
    assert SCRIPT not in (ROOT / "scripts").glob("research_*.py")
