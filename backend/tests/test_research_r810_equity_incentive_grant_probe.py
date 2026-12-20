from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts/research_r810_equity_incentive_grant_probe.py"
SPEC = importlib.util.spec_from_file_location("research_r810", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
r810 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(r810)


def _event(symbol: str, title: str, when: date, announcement_id: str) -> dict[str, object]:
    return {
        "vendor_code": symbol[:6],
        "vendor_name": "测试",
        "title": title,
        "notice_time": f"{when.isoformat()} 00:00:00",
        "url": f"https://example.test/detail?announcementId={announcement_id}",
        "symbol": symbol,
        "notice_date": when,
    }


def test_title_classifier_keeps_legal_opinion_out_of_grant_completion() -> None:
    assert r810.classify_title("2022年限制性股票激励计划首次授予相关事项法律意见书") == (
        "supporting_opinion_or_summary"
    )
    assert r810.classify_title("关于向激励对象首次授予限制性股票的公告") == (
        "first_grant_completed"
    )
    assert r810.classify_title("2022年限制性股票激励计划首次授予公告") == (
        "first_grant_completed"
    )
    assert r810.classify_title("2022年限制性股票激励计划授予完成公告") == (
        "first_grant_completed"
    )
    assert r810.classify_title("关于向激励对象首次授予限制性股票的董事会决议") == (
        "other_or_ambiguous"
    )


def test_title_classifier_excludes_reserved_grant_and_identifies_draft() -> None:
    assert r810.classify_title("2023年限制性股票激励计划预留部分授予公告") == (
        "reserved_grant"
    )
    assert r810.classify_title("2023年限制性股票激励计划（草案）") == "draft_plan"
    assert r810.classify_title("2023年限制性股票激励计划（草案）摘要公告") == (
        "supporting_opinion_or_summary"
    )
    reserved_events = [
        _event("600000.SH", "2023年限制性股票激励计划（草案）", date(2023, 1, 1), "d1"),
        _event("600000.SH", "2023年限制性股票激励计划预留授予公告", date(2023, 2, 1), "r1"),
    ]
    assert r810.pair_draft_to_first_grant_pit(reserved_events, as_of_date=date(2023, 2, 1)) == []


def test_pairing_fails_closed_on_ambiguous_multi_plan_without_phase_or_year() -> None:
    events = [
        _event("600000.SH", "限制性股票激励计划（草案）", date(2022, 5, 5), "d1"),
        _event("600000.SH", "限制性股票激励计划（草案修订稿）", date(2022, 6, 5), "d2"),
        _event("600000.SH", "关于限制性股票授予结果的公告", date(2022, 7, 5), "g1"),
    ]
    pairs = r810.pair_draft_to_first_grant_pit(events, as_of_date=date(2022, 7, 5))
    assert len(pairs) == 1
    assert pairs[0]["status"] == "ambiguous_plan_identity"
    assert pairs[0]["draft"] is None


def test_strict_past_cutoff_is_invariant_to_future_termination_notice() -> None:
    base = [
        _event("600000.SH", "2022年限制性股票激励计划（草案）", date(2022, 5, 5), "d1"),
        _event(
            "600000.SH",
            "关于向激励对象首次授予2022年限制性股票的公告",
            date(2022, 6, 5),
            "g1",
        ),
    ]
    with_future = [
        *base,
        _event("600000.SH", "终止实施2022年限制性股票激励计划的公告", date(2023, 6, 5), "t1")
    ]
    before_termination = r810.pair_draft_to_first_grant_pit(
        base, as_of_date=date(2022, 12, 31)
    )
    with_future_result = r810.pair_draft_to_first_grant_pit(
        with_future, as_of_date=date(2022, 12, 31)
    )
    assert before_termination[0]["status"] == "paired"
    assert with_future_result[0]["status"] == "paired"
    assert before_termination[0]["plan_token"] == with_future_result[0]["plan_token"]


def test_forbidden_event_returns_file_is_rejected_before_read(tmp_path: Path) -> None:
    forbidden = tmp_path / "event_returns.parquet"
    forbidden.write_bytes(b"not a parquet file")
    allowed = tmp_path / "600000.SH.parquet"
    pl.DataFrame().write_parquet(allowed)
    with pytest.raises(AssertionError, match=r"event_returns\.parquet"):
        r810._assert_safe_input(forbidden)
    with pytest.raises(AssertionError, match=r"event_returns\.parquet"):
        r810._sha(forbidden)
    assert r810.enumerate_symbol_files(tmp_path) == [allowed]


def test_schema_audit_validates_columns_and_counts_empty_files(tmp_path: Path) -> None:
    columns = {
        "vendor_code": ["600000"],
        "vendor_name": ["测试"],
        "title": ["2022年限制性股票激励计划（草案）"],
        "notice_time": ["2022-05-05 00:00:00"],
        "url": ["https://example.test/detail?announcementId=1"],
        "symbol": ["600000.SH"],
        "notice_date": [date(2022, 5, 5)],
    }
    pl.DataFrame(columns).write_parquet(tmp_path / "600000.SH.parquet")
    pl.DataFrame().write_parquet(tmp_path / "600001.SH.parquet")
    (tmp_path / "manifest.json").write_text(
        '{"symbols": 2, "success_symbols": 2, "nonempty_symbols": 1, "rows": 1}',
        encoding="utf-8",
    )
    audit = r810.schema_audit(tmp_path)
    assert audit["schema_ok"] is True
    assert audit["file_count"] == 2
    assert audit["empty_file_count"] == 1
    assert audit["nonempty_file_count"] == 1
    assert audit["row_count"] == 1
    assert audit["events"][0]["announcement_id"] == "1"
    invalid_dir = tmp_path / "invalid"
    invalid_dir.mkdir()
    pl.DataFrame({"symbol": ["600002.SH"], "title": ["bad"]}).write_parquet(
        invalid_dir / "600002.SH.parquet"
    )
    (invalid_dir / "manifest.json").write_text(
        '{"symbols": 1, "success_symbols": 1, "nonempty_symbols": 1, "rows": 1}',
        encoding="utf-8",
    )
    invalid = r810.schema_audit(invalid_dir)
    assert invalid["schema_ok"] is False
    assert invalid["invalid_file_count"] == 1


def test_preregistration_payload_matches_contract() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    prereg = ResearchPreregistration.model_validate(r810.preregistration_payload())
    assert prereg.research_id == "R810"
    assert prereg.research_type == "feasibility_probe"
    assert prereg.data_source == "project"
    assert prereg.parameters["standard_validation"]["gbm"]["required"] is False
