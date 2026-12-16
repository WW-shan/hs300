from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import polars as pl
import pytest
from polars.testing import assert_frame_equal

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r749_r604_financial_semantics_probe.py"
OCF = "net_operating_cash_flow"
ICF = "net_investing_cash_flow"
FCF = "net_financing_cash_flow"
OCFPS = "operating_cash_per_share"


def test_probe_runner_is_available() -> None:
    assert RUNNER.is_file(), "R749 numerical semantics probe is missing"


@pytest.fixture(scope="module")
def probe() -> Any:
    assert RUNNER.is_file(), "R749 numerical semantics probe is missing"
    spec = importlib.util.spec_from_file_location("r749_semantics_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _flows(
    *, symbol: str = "A", periods: list[date] | None = None,
    announcements: list[date | None] | None = None,
) -> pl.DataFrame:
    periods = periods or [date(2023, 3, 31), date(2023, 6, 30),
                          date(2023, 9, 30), date(2023, 12, 31), date(2024, 3, 31)]
    announcements = announcements or [date(2023, 4, 20), date(2023, 8, 20),
                                      date(2023, 10, 20), date(2024, 4, 20),
                                      date(2024, 4, 25)][:len(periods)]
    return pl.DataFrame({
        "symbol": [symbol] * len(periods), "period_end": periods,
        "_effective": pl.Series(announcements, dtype=pl.Date),
        OCF: [10., 30., 60., 100., 15.][:len(periods)],
        ICF: [-2., -5., -9., -14., -3.][:len(periods)],
        FCF: [1., 3., 6., 10., 2.][:len(periods)],
        OCFPS: [1., 3., 6., 10., 1.5][:len(periods)],
    })


def _balance(cash: pl.DataFrame) -> pl.DataFrame:
    return cash.select("symbol", "period_end", "_effective").with_columns(
        pl.lit(1000.).alias("total_assets")
    )


def _prices(days: list[date], symbols: tuple[str, ...] = ("A",)) -> pl.DataFrame:
    return pl.DataFrame([
        {"symbol": symbol, "date": day, "raw_close": 20.}
        for symbol in symbols for day in days
    ]).sort(["symbol", "date"])


def _events() -> pl.DataFrame:
    return pl.DataFrame({
        "symbol": ["A", "A"],
        "period_end": [date(2023, 12, 31), date(2024, 3, 31)],
        "_effective": [date(2024, 4, 10), date(2024, 4, 20)],
        "dependency": [date(2024, 4, 10), date(2024, 4, 20)],
        "value": [2., 3.],
    })


def test_exactly_four_q1_to_q4_have_hand_calculated_ttm(probe: Any) -> None:
    source = _flows().head(4)
    corrected = probe._corrected_ttm(source, [OCF, ICF, FCF, OCFPS])
    old = probe._legacy()._add_ttm(source, [OCF])
    assert corrected[f"_q_{OCF}"].to_list() == [10., 20., 30., 40.]
    assert corrected[f"_ttm_{OCF}"].to_list() == [None, None, None, 100.]
    assert old[f"_ttm_{OCF}"].to_list() == [None] * 4
    row = corrected.row(-1, named=True)
    assert row[f"_ttm_{ICF}"] == -14.
    assert row[f"_ttm_{FCF}"] == 10.
    assert row[f"_ttm_{OCFPS}"] == 10.


@pytest.mark.parametrize("missing", [date(2023, 9, 30), date(2023, 12, 31)])
def test_missing_quarter_stays_null_but_has_known_event_date(probe: Any, missing: date) -> None:
    source = _flows().filter(pl.col("period_end") != missing)
    row = probe._corrected_ttm(source, [OCF]).row(-1, named=True)
    assert row[f"_ttm_{OCF}"] is None
    assert row[f"_eff_ttm_{OCF}"] == date(2024, 4, 25)


def test_first_difference_dependency_can_be_later_than_four_window_dates(probe: Any) -> None:
    source = _flows(announcements=[date(2024, 5, 10), date(2023, 8, 20),
                                   date(2023, 10, 20), date(2024, 4, 20),
                                   date(2024, 4, 25)])
    corrected = probe._corrected_ttm(source, [OCF, OCFPS]).row(-1, named=True)
    old = probe._legacy()._add_ttm(source, [OCF, OCFPS]).row(-1, named=True)
    # Q2-Q4 2023 plus Q1 2024: 20 + 30 + 40 + 15 = 105.
    assert corrected[f"_ttm_{OCF}"] == old[f"_ttm_{OCF}"] == 105.
    assert corrected[f"_ttm_{OCFPS}"] == 10.5
    assert corrected[f"_eff_ttm_{OCF}"] == date(2024, 5, 10)
    assert corrected[f"_eff_ttm_{OCFPS}"] == date(2024, 5, 10)
    assert old[f"_eff_ttm_{OCF}"] == date(2024, 4, 25)


def test_cash_formulas_wait_for_balance_and_metrics_use_raw_close(probe: Any) -> None:
    cash = _flows()
    balance = _balance(cash).with_columns(
        pl.when(pl.col("period_end") == date(2024, 3, 31))
        .then(pl.lit(date(2024, 5, 2))).otherwise(pl.col("_effective"))
        .alias("_effective")
    )
    period, metrics = probe._period_factors(cash, balance, cash, corrected=True)
    row = period.row(-1, named=True)
    # TTM cash: OCF 105, investing -15, financing 11; gross=131.
    assert row["cf_r604_cash_flow_mix"] == pytest.approx(105 / 131)
    assert row["cf_r604_financing_flow_share_low"] == pytest.approx(11 / 131)
    assert row["_cash_effective"] == date(2024, 5, 2)
    attached = probe._attach_factor(
        _prices([date(2024, 4, 25), date(2024, 4, 26)]), metrics,
        f"_ttm_{OCFPS}", f"_eff_ttm_{OCFPS}", corrected=True, price_ratio=True,
    )
    assert attached["value"].to_list() == [0.5, 0.525]
    assert attached["selected_period"].to_list() == [date(2023, 12, 31), date(2024, 3, 31)]


def test_null_ttm_clears_old_value_before_late_historical_dependency(probe: Any) -> None:
    source = pl.DataFrame({
        "symbol": ["A"] * 9,
        "period_end": [date(year, month, day) for year, month, day in [
            (2022, 3, 31), (2022, 6, 30), (2022, 9, 30), (2022, 12, 31),
            (2023, 3, 31), (2023, 6, 30), (2023, 9, 30), (2023, 12, 31), (2024, 3, 31),
        ]],
        "_effective": [date(year, month, day) for year, month, day in [
            (2022, 4, 20), (2022, 8, 20), (2022, 10, 20), (2023, 4, 20),
            (2023, 4, 25), (2023, 8, 20), (2023, 10, 20), (2024, 5, 3), (2024, 4, 25),
        ]],
        OCF: [10., 30., 60., 100., 15., 40., 75., None, 20.],
    })
    corrected = probe._corrected_ttm(source, [OCF])
    latest = corrected.row(-1, named=True)
    assert latest[f"_ttm_{OCF}"] is None
    assert latest[f"_eff_ttm_{OCF}"] == date(2024, 4, 25)
    daily = probe._attach_factor(
        _prices([date(2024, 4, 24), date(2024, 4, 25), date(2024, 4, 26), date(2024, 5, 6)]),
        corrected, f"_ttm_{OCF}", f"_eff_ttm_{OCF}", corrected=True,
    )
    assert daily["value"].to_list() == [115., 115., None, None]
    assert daily["selected_period"].to_list() == [date(2023, 9, 30)] * 2 + [date(2024, 3, 31)] * 2


def test_announcement_day_keeps_previous_report_and_switches_next_session(probe: Any) -> None:
    prices = _prices([date(2024, 4, 19), date(2024, 4, 20), date(2024, 4, 22)])
    old = probe._attach_factor(prices, _events(), "value", "dependency", corrected=False)
    new = probe._attach_factor(prices, _events(), "value", "dependency", corrected=True)
    assert old["value"].to_list() == [2., None, 3.]
    assert old["strict_gate_passed"].to_list() == [True, False, True]
    assert new["value"].to_list() == [2., 2., 3.]
    assert new["selected_period"].to_list() == [date(2023, 12, 31)] * 2 + [date(2024, 3, 31)]


def test_late_old_report_does_not_overwrite_newer_period(probe: Any) -> None:
    events = _events().with_columns(
        pl.Series("dependency", [date(2024, 4, 25), date(2024, 4, 20)])
    )
    prices = _prices([date(2024, 4, 22), date(2024, 4, 26)])
    old = probe._attach_factor(prices, events, "value", "dependency", corrected=False)
    new = probe._attach_factor(prices, events, "value", "dependency", corrected=True)
    assert old["value"].to_list() == [3., 2.]
    assert new["value"].to_list() == [3., 3.]
    assert new["selected_period"].to_list() == [date(2024, 3, 31)] * 2


def test_same_day_prefers_latest_period_even_when_latest_value_null(probe: Any) -> None:
    events = _events().with_columns(pl.lit(date(2024, 4, 20)).alias("dependency"))
    prices = _prices([date(2024, 4, 20), date(2024, 4, 22)])
    new = probe._attach_factor(prices, events.reverse(), "value", "dependency", corrected=True)
    assert new["value"].to_list() == [None, 3.]
    events = events.with_columns(pl.Series("value", [2., None], dtype=pl.Float64))
    null = probe._attach_factor(prices, events, "value", "dependency", corrected=True)
    assert null["value"].to_list() == [None, None]
    assert null["selected_period"].to_list() == [None, date(2024, 3, 31)]


def test_new_known_report_with_missing_component_clears_old_value(probe: Any) -> None:
    cash = _flows().with_columns(
        pl.when(pl.col("period_end") == date(2024, 3, 31))
        .then(None).otherwise(pl.col(ICF)).alias(ICF)
    )
    period, _ = probe._period_factors(cash, _balance(cash), cash, corrected=True)
    prices = _prices([date(2024, 4, 25), date(2024, 4, 26)])
    attached = probe._attach_factor(
        prices, period, "cf_r604_cash_flow_mix", "_cash_effective", corrected=True
    )
    assert attached["value"].to_list() == [pytest.approx(100 / 124), None]
    assert attached["dependency_date"].to_list() == [date(2024, 4, 20), date(2024, 4, 25)]
    assert attached["selected_period"].to_list() == [date(2023, 12, 31), date(2024, 3, 31)]


def test_new_known_report_after_quarter_gap_clears_previous_valid_ttm(probe: Any) -> None:
    cash = _flows()
    latest = cash.tail(1).with_columns(
        pl.lit(date(2024, 9, 30)).alias("period_end"),
        pl.lit(date(2024, 10, 25)).alias("_effective"),
        pl.lit(80.).alias(OCF), pl.lit(-10.).alias(ICF), pl.lit(5.).alias(FCF),
    )
    cash = pl.concat([cash, latest])
    old, _ = probe._period_factors(cash, _balance(cash), cash, corrected=False)
    new, _ = probe._period_factors(cash, _balance(cash), cash, corrected=True)
    prices = _prices([date(2024, 10, 25), date(2024, 10, 28)])
    old_daily = probe._attach_factor(prices, old, "cf_r604_cash_flow_mix", "_cash_effective", corrected=False)
    new_daily = probe._attach_factor(prices, new, "cf_r604_cash_flow_mix", "_cash_effective", corrected=True)
    assert old_daily["value"].to_list() == [pytest.approx(105 / 131)] * 2
    assert new_daily["value"].to_list() == [pytest.approx(105 / 131), None]
    assert new_daily["dependency_date"].to_list() == [date(2024, 4, 25), date(2024, 10, 25)]


def test_latest_null_clears_instead_of_carrying_old_value(probe: Any) -> None:
    events = _events().with_columns(pl.Series("value", [2., None], dtype=pl.Float64))
    prices = _prices([date(2024, 4, 20), date(2024, 4, 22)])
    old = probe._attach_factor(prices, events, "value", "dependency", corrected=False)
    new = probe._attach_factor(prices, events, "value", "dependency", corrected=True)
    assert old["value"].to_list() == [2., 2.]
    assert new["value"].to_list() == [2., None]


def test_unknown_current_announcement_reports_counts_and_refuses_invented_pit(probe: Any) -> None:
    cash = _flows(announcements=[date(2023, 4, 20), date(2023, 8, 20),
                                date(2023, 10, 20), date(2024, 4, 20), None])
    with pytest.raises(probe.UnknownAnnouncementError) as error:
        probe.compare_frames(cash, _balance(cash), cash, _prices([date(2024, 4, 26)]))
    assert error.value.diagnostics["cash_flow"]["count"] == 1
    assert error.value.diagnostics["cash_flow"]["examples"][0]["period_end"] == "2024-03-31"
    assert "current_report_announcement_unknown" in str(error.value)


def test_unsorted_multi_symbol_inputs_do_not_cross_contaminate(probe: Any) -> None:
    a = _flows()
    b = _flows(symbol="B").with_columns(pl.col(OCF) * 2.)
    ordered = pl.concat([a, b])
    shuffled = ordered.sample(fraction=1., shuffle=True, seed=19)
    expected = probe._corrected_ttm(ordered, [OCF])
    actual = probe._corrected_ttm(shuffled, [OCF])
    assert_frame_equal(actual, expected)
    final = actual.filter(pl.col("period_end") == date(2024, 3, 31))
    assert final[f"_ttm_{OCF}"].to_list() == [105., 210.]


def test_comparison_reports_value_null_period_date_and_winsorized_views(probe: Any) -> None:
    cash = _flows()
    prices = _prices([date(2024, 4, 20), date(2024, 4, 22), date(2024, 4, 26)])
    report = probe.compare_frames(cash, _balance(cash), cash, prices)
    assert report["status"] == "compared"
    assert report["price_axis"]["rows"] == 3
    for name in probe.FACTORS:
        daily = report["daily"][name]
        assert daily["pairs"] == 3
        assert daily["null_changed"] == 1
        assert daily["first_difference"]["date"] == "2024-04-20"
        first_numerical = daily["first_value_or_null_difference"]
        assert first_numerical["date"] == "2024-04-22"
        assert first_numerical["old_value"] is None
        assert first_numerical["new_selected_period"] == "2023-12-31"
        assert "dependency_date_changed" in daily
        assert "value_changed_after_winsorization" in daily
    assert report["quarterly"]["cf_r604_ocfps_yield_ttm"]["unit"] == "TTM operating cash per share before price division"
    json.dumps(report, allow_nan=False)


def test_local_loader_matches_frozen_date_normalization_and_last_revision(probe: Any, tmp_path: Path) -> None:
    path = tmp_path / "cash_flow" / "part.parquet"
    path.parent.mkdir()
    source = pl.DataFrame({
        "symbol": ["A", "A", "A", "B"],
        "period_end": ["2023-12-31", "2024-03-31", "2024-03-31", "2024-03-31"],
        "announce_date": ["2024-04-20", "2024-04-25", "2024-04-26", "2024-04-25"],
        OCF: [100., 15., 16., 200.],
    }).reverse()
    source.write_parquet(path)
    actual = probe._load_financial(path, [OCF], ["A"])
    expected = probe._legacy()._load_fin_table(path, "cash_flow", [OCF]).filter(pl.col("symbol") == "A")
    assert_frame_equal(actual, expected)
    assert actual[OCF].to_list() == [100., 16.]


def test_local_loader_reports_unknown_self_announcement_before_dropping_revision(probe: Any, tmp_path: Path) -> None:
    path = tmp_path / "cash_flow" / "part.parquet"
    path.parent.mkdir()
    pl.DataFrame({
        "symbol": ["A", "A", "B"],
        "period_end": ["2024-03-31"] * 3,
        "announce_date": ["2024-04-25", None, None],
        OCF: [15., None, None],
    }).write_parquet(path)
    with pytest.raises(probe.UnknownAnnouncementError) as error:
        probe._load_financial(path, [OCF], ["A"])
    assert error.value.diagnostics["cash_flow"]["count"] == 1
    assert error.value.diagnostics["cash_flow"]["examples"] == [{"symbol": "A", "period_end": "2024-03-31"}]


def test_price_loader_projects_raw_columns_and_uses_frozen_symbols_and_calendar(probe: Any, tmp_path: Path) -> None:
    for day in [date(2024, 4, 19), date(2024, 4, 22)]:
        for table in ["kline_index_daily", "kline_daily_enriched"]:
            part = tmp_path / table / f"date={day}" / "part.parquet"
            part.parent.mkdir(parents=True)
            frame = pl.DataFrame({"symbol": ["A", "B"], "date": [day, day],
                                  "raw_close": [20., 30.], "close": [999., 999.],
                                  "forward_return": [999., 999.]})
            frame.write_parquet(part)
    prices, binding = probe._load_prices(
        tmp_path, ["A"], start=date(2024, 4, 19), end=date(2024, 4, 22),
        load_start=date(2024, 4, 19),
    )
    assert prices.columns == ["symbol", "date", "raw_close"]
    assert prices["raw_close"].to_list() == [20., 20.]
    assert prices["symbol"].to_list() == ["A", "A"]
    assert binding["price_columns_read"] == ["date", "symbol", "raw_close"]
    assert binding["loaded_price_axis"]["dates"] == 2
    assert len(binding["price_manifest"]["files"]) == 2


def test_output_is_exclusive_tmp_json_with_sidecar_and_no_evidence_publish(probe: Any) -> None:
    assert probe.RESEARCH_TYPE == "non_return_research"
    assert probe.PREREGISTRATION_PATH.endswith("r749_r604_financial_semantics_probe_preregistration.json")
    with TemporaryDirectory(dir="/tmp") as directory:
        out = Path(directory) / "probe.json"
        probe._write_report(out, {"status": "synthetic"})
        assert json.loads(out.read_text())["status"] == "synthetic"
        assert out.with_name(out.name + ".sha256").read_text().split()[0] == probe._sha256(out)
        with pytest.raises(FileExistsError):
            probe._write_report(out, {})
    with pytest.raises(ValueError, match="/tmp"):
        probe._validate_output(ROOT / "data/factor_research/research/r749_result.json")
