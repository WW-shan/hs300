from __future__ import annotations

import importlib.util
from copy import deepcopy
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r779a_e2a_pead_recovery.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r779_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parse_report_period_accepts_standard_carriers_and_periods() -> None:
    runner = _runner()
    assert runner.parse_report_period("平安银行:2022年年度报告", "年度报告全文") == (2022, "A")
    assert runner.parse_report_period("X:2022年年度报告摘要", "年度报告摘要") == (2022, "A")
    assert runner.parse_report_period("X:2022年半年度报告", "半年度报告全文") == (2022, "H1")
    assert runner.parse_report_period("X:2022年半年度报告摘要", "半年度报告摘要") == (2022, "H1")
    assert runner.parse_report_period("X:2022年第一季度报告", "一季度报告全文") == (2022, "Q1")
    assert runner.parse_report_period("X:2022年第一季度报告正文", "一季度报告正文") == (2022, "Q1")
    assert runner.parse_report_period("X:2022年第三季度报告", "三季度报告全文") == (2022, "Q3")
    assert runner.parse_report_period("X:2022年第三季度报告正文", "三季度报告正文") == (2022, "Q3")


def test_parse_report_period_supports_chinese_years() -> None:
    runner = _runner()
    assert runner.parse_report_period(
        "国金证券:国金证券股份有限公司二〇二三年第一季度报告", "一季度报告全文"
    ) == (2023, "Q1")
    assert runner.parse_report_period(
        "X:二〇二四年年度报告", "年度报告全文"
    ) == (2024, "A")


def test_parse_report_period_rejects_missing_or_ambiguous_years() -> None:
    runner = _runner()
    assert runner.parse_report_period("建设银行:建设银行半年报", "半年度报告全文") is None
    assert runner.parse_report_period("X:2022年年度报告(2021/01/01)", "年度报告全文") is None


def test_parse_report_period_excludes_nonstandard_and_dirty_titles() -> None:
    runner = _runner()
    assert runner.parse_report_period("X:2022年半年度财务报告", "半年度财务报告") is None
    assert runner.parse_report_period("X:2022年年度报告(更正后)", "年度报告全文") is None
    assert runner.parse_report_period("X:2022年年度报告补充公告", "年度报告补充公告") is None
    assert runner.parse_report_period("X:2022年年度报告(英文版)", "年度报告全文") is None


def test_build_first_notice_events_chooses_first_and_flags_version() -> None:
    runner = _runner()
    records = [
        {"symbol": "A", "title": "A:2023年年度报告", "notice_type": "年度报告全文", "notice_date": "2024-03-01"},
        {"symbol": "A", "title": "A:2023年年度报告摘要", "notice_type": "年度报告摘要", "notice_date": "2024-03-01"},
        {"symbol": "B", "title": "B:2023年年度报告更正公告", "notice_type": "年度报告更正公告", "notice_date": "2024-02-01"},
        {"symbol": "B", "title": "B:2023年年度报告", "notice_type": "年度报告全文", "notice_date": "2024-03-01"},
        {"symbol": "C", "title": "C:2023年半年度财务报告", "notice_type": "半年度财务报告", "notice_date": "2023-08-01"},
    ]
    events = {event["symbol"]: event for event in runner.build_first_notice_events(records)}
    assert events["A"]["status"] == "first"
    assert events["A"]["notice_date"] == date(2024, 3, 1)
    assert events["A"]["notice_type"] == "年度报告全文"
    assert events["B"]["status"] == "unknown_earliest_version"
    assert events["B"]["notice_date"] is None
    assert events["C"]["status"] == "unknown_no_standard"


def test_assign_reaction_dates_maps_base_and_reaction_days() -> None:
    runner = _runner()
    events = [
        {"symbol": "A", "report_period": "2024A", "notice_date": date(2024, 3, 1)},
        {"symbol": "B", "report_period": "2024A", "notice_date": date(2024, 3, 5)},
        {"symbol": "C", "report_period": "2024A", "notice_date": date(2024, 3, 9)},
    ]
    days = [date(2024, 3, 1), date(2024, 3, 2), date(2024, 3, 5), date(2024, 3, 6)]
    assigned = {event["symbol"]: event for event in runner.assign_reaction_dates(events, days)}
    assert assigned["A"]["base_date"] == date(2024, 3, 1)
    assert assigned["A"]["reaction_date"] == date(2024, 3, 2)
    assert assigned["B"]["base_date"] == date(2024, 3, 5)
    assert assigned["B"]["reaction_date"] == date(2024, 3, 6)
    assert assigned["C"]["status"] == "unknown_no_reaction_date"


def test_announcement_reactions_computes_excess_return() -> None:
    runner = _runner()
    events = [
        {
            "symbol": "A",
            "report_period": "2024A",
            "notice_date": date(2024, 3, 1),
            "status": "ok",
            "base_date": date(2024, 3, 1),
            "reaction_date": date(2024, 3, 2),
        }
    ]
    prices = pl.DataFrame(
        {"symbol": ["A", "A"], "date": [date(2024, 3, 1), date(2024, 3, 2)], "close": [100.0, 110.0]}
    )
    hs300 = {date(2024, 3, 2): 0.02}
    result = runner.announcement_reactions(prices, hs300, events)
    assert len(result) == 1
    assert result[0]["ar"] == pytest.approx(10.0 / 100.0 - 0.02)
    result_frame = runner.announcement_reactions(
        prices,
        pl.DataFrame({"date": [date(2024, 3, 2)], "return": [0.02]}),
        events,
    )
    assert result_frame[0]["ar"] == pytest.approx(10.0 / 100.0 - 0.02)


def test_event_daily_rank_carry_dedup_and_min_events() -> None:
    runner = _runner()
    days = [date(2024, 3, 1) + _offset(days=i) for i in range(25)]

    def make(symbol: str, reaction_index: int, ar: float, report_period: str = "2024A") -> dict[str, Any]:
        return {
            "symbol": symbol,
            "report_period": report_period,
            "reaction_date": days[reaction_index],
            "ar": ar,
        }

    symbols = [f"S{index:02d}" for index in range(1, 31)]
    events = [make(symbol, 0, float(index)) for symbol, index in zip(symbols, range(1, 31), strict=True)]
    ranked = runner.event_daily_rank(events, days, carry=20, min_events=30)
    day0 = ranked.filter(pl.col("date") == days[0])
    assert day0["event_raw_rank"].null_count() == 0
    assert day0["event_age_days"].to_list() == [0] * day0.height

    # Same-day duplicate: keep one event per symbol and pick the newer report period.
    # 2024Q1 is newer than the prior-year annual report; duplicate 2023A rows collapse.
    duplicate = {
        "symbol": "S01",
        "report_period": "2023A",
        "reaction_date": days[0],
        "ar": 99.0,
    }
    newer = {
        "symbol": "S01",
        "report_period": "2024Q1",
        "reaction_date": days[0],
        "ar": 1.0,
    }
    other_events = [event for event in events if event["symbol"] != "S01"]
    ranked2 = runner.event_daily_rank(
        [*other_events, duplicate, duplicate, newer], days, carry=20, min_events=30
    )
    rows_s01 = ranked2.filter((pl.col("date") == days[0]) & (pl.col("symbol") == "S01"))
    assert rows_s01.height == 1
    assert rows_s01["event_ar"][0] == pytest.approx(1.0)

    # Below the cross-section minimum, ranks are null but rows remain.
    small = events[:29]
    ranked3 = runner.event_daily_rank(small, days, carry=20, min_events=30)
    day0_small = ranked3.filter(pl.col("date") == days[0])
    assert day0_small["event_raw_rank"].null_count() == 29

    # Carry includes day 19 and ends before day 20.
    ranked4 = runner.event_daily_rank(events, days, carry=20, min_events=30)
    day19 = ranked4.filter(pl.col("date") == days[19])
    assert day19.height == 30
    assert day19["event_age_days"].to_list() == [19] * day19.height
    day20 = ranked4.filter(pl.col("date") == days[20])
    assert day20.height == 0


def _offset(days: int) -> Any:
    from datetime import timedelta

    return timedelta(days=days)


def test_residualize_and_composite_score_use_candidate_weight_0_05() -> None:
    runner = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 35,
            "symbol": [f"S{index:02d}" for index in range(1, 36)],
            "core_score": [float(index) * 2.0 for index in range(1, 36)],
            "rank": [float(index) for index in range(1, 36)],
        }
    )
    scored, diagnostics = runner.residualize_event_rank(frame, raw_rank="rank")
    assert diagnostics is not None
    assert scored[runner.RESIDUAL_RAW_FIELD].null_count() == 0
    assert scored[runner.RESIDUAL_RANK_FIELD].null_count() == 0
    composite = scored.with_columns(
        pl.lit(13.0).alias("_r779_base_num"),
        pl.lit(13.0).alias("_r779_base_den"),
    ).with_columns(
        runner.candidate_score_expr(
            numerator=pl.col("_r779_base_num"),
            denominator=pl.col("_r779_base_den"),
            candidate_rank=pl.col(runner.RESIDUAL_RANK_FIELD),
        ).alias("candidate")
    )
    assert composite["candidate"].null_count() == 0
    expected = [
        (13.0 + 0.05 * float(rank)) / (13.0 + 0.05) * 100.0
        for rank in scored[runner.RESIDUAL_RANK_FIELD].to_list()
    ]
    assert composite["candidate"].to_list() == pytest.approx(expected)


def test_coverage_gates_raise_coverage_limited_when_thresholds_fail() -> None:
    runner = _runner()
    with pytest.raises(RuntimeError, match="coverage_limited"):
        runner._enforce_coverage_gates(
            {"event_coverage": 0.9, "valid_stocks": 200},
            {"ratio_ge_30": 0.5},
        )
    with pytest.raises(RuntimeError, match="coverage_limited"):
        runner._enforce_coverage_gates(
            {"event_coverage": 1.0, "valid_stocks": 300},
            {"ratio_ge_30": 0.1},
        )


def test_preregistration_payload_validates_contract() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    template = deepcopy(runner.baseline._verified_template())
    template.update(
        {
            "research_id": "R779A",
            "research_type": "diagnostic_simulation",
            "runner": runner.RUNNER,
            "runner_sha256": runner.baseline.sha256(runner.ROOT / runner.RUNNER),
            "created_at": datetime.now(UTC).isoformat(),
        }
    )
    payload = runner.preregistration_payload(
        None, {}, {}, lambda loaded, diagnostics: deepcopy(template)
    )
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R779A"
    assert validated.research_type == "diagnostic_simulation"
    assert validated.parameters["candidate_binding"] == {
        "factor_id": runner.FACTOR_ID,
        "variant": runner.CANDIDATE,
        "direction": "high",
        "weight": 0.05,
        "formula": runner.FORMULA,
    }
    assert validated.gates["known_limits"] == runner.LIMITS
    for key in ("r80_tree_sha256", "r80_file_count", "r779a_runner_sha256", "r779a_test_sha256", "r779a_plan_sha256"):
        assert key in validated.input_hashes
    assert validated.input_hashes["r80_file_count"] == "459"
    for key in ("r717_runner_sha256", "r717_test_sha256", "r717_plan_sha256"):
        assert key not in validated.input_hashes
    assert any("coverage_limited" in check for check in validated.falsification_checks)
