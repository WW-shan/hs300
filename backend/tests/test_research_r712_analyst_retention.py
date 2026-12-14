import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r712_analyst_retention as r

DAYS = [date(2022, 1, 1) + timedelta(days=i) for i in range(123)]


def panel(missing=None, through=122):
    rows = [(d, s, "X", d) for d in DAYS[:through] for s in ["P.SH", "P.SZ"] if (d, s) != missing]
    rows += [
        (DAYS[i], s, broker, DAYS[i])
        for i, s, broker in [
            (0, "A.SH", "X"),
            (0, "A.SH", "X"),
            (59, "A.SH", "Y"),
            (60, "A.SH", " X "),
            (119, "A.SH", "Z"),
            (120, "A.SH", "Y"),
            (1, "B.SZ", "Z"),
            (119, "C.SZ", "Y"),
        ]
    ]
    source = pl.DataFrame(
        rows, schema=["report_date", "symbol", "institution", "partition"], orient="row"
    )
    return r._broker_panel(DAYS[119:], ["A.SH", "B.SZ", "C.SZ"], DAYS, source)


def test_disjoint_windows_deduplicate_exclude_today_and_preserve_zero():
    frame, _ = panel()
    assert frame.schema == {"date": pl.Date, "symbol": pl.String, "raw": pl.Float64}
    assert frame.rows() == [
        (DAYS[120], "A.SH", 0.5),
        (DAYS[120], "B.SZ", 0.0),
        (DAYS[121], "A.SH", 0.5),
        (DAYS[121], "B.SZ", 0.0),
        (DAYS[122], "A.SH", 0.5),
    ]


@pytest.mark.parametrize("index", [1, 89])
def test_single_market_gap_invalidates_both_windows(index):
    frame, _ = panel(missing=(DAYS[index], "P.SH"))
    expected = [(DAYS[122], "A.SH", 0.5)] if index == 1 else []
    assert frame.rows() == expected


def test_last_covered_session_can_be_used_once_more():
    frame, _ = panel(through=120)
    assert frame.rows() == [(DAYS[120], "A.SH", 0.5), (DAYS[120], "B.SZ", 0.0)]


def test_daily_market_coverage_checked_before_pool_filter():
    # All days have both exchanges in the archive. The target pool is silent for 119 days.
    rows = [(d, s, "外部", d) for d in DAYS[:120] for s in ("B.SH", "C.SZ")]
    rows.append((DAYS[0], "A.SH", "中信", DAYS[0]))
    source = pl.DataFrame(
        rows, schema=["report_date", "symbol", "institution", "partition"], orient="row"
    )
    frame, stats = r._broker_panel([DAYS[120]], ["A.SH", "D.SZ"], DAYS, source)
    assert frame.rows() == [(DAYS[120], "A.SH", 0.0)]
    assert stats["empty_denominator"] == 1 and stats["trusted_days"] == 120


@pytest.mark.parametrize("bad", [(" ", "ok"), ("X", "wrong_date"), ("--", "ok")])
def test_invalid_partition_or_unknown_broker_invalidates_both_periods(bad):
    broker, issue = bad
    rows = [(d, s, "X", d) for d in DAYS[:120] for s in ("A.SH", "B.SZ")]
    rows.append((DAYS[0] if issue == "wrong_date" else DAYS[1], "A.SH", broker, DAYS[1]))
    source = pl.DataFrame(
        rows, schema=["report_date", "symbol", "institution", "partition"], orient="row"
    )
    frame, stats = r._broker_panel([DAYS[120]], ["A.SH"], DAYS, source)
    assert frame.is_empty() and stats["bad_rows_days"] == 1 and stats["incomplete_windows"] == 1


def test_private_r711_round_uses_r712_identity_and_existing_control(monkeypatch):
    seen = []
    monkeypatch.setattr(r.base, "run_round", lambda spec, argv: seen.append((spec, argv)))
    r.main(["--binding-check"])
    assert seen == [(r, ["--binding-check"])]
    m = r.base._private_round(r)
    assert m.RESEARCH_ID == "R712" and m.adapter.PREFIX == r.PREFIX
    assert m.CONTROL == "static13_cq" and m.engine.CANDIDATE_WEIGHT == 0.05
    assert m.engine.FACTOR_ID == "r712_raw" and m.engine.FACTOR_DIRECTION == "high"
    assert m.engine.SCORE_FIELD == r.CANDIDATE
    assert "股东" not in str(m.LIMITS) + m.FORMULA


def test_absent_partition_is_not_a_day_with_no_coverage():
    rows = [(d, s, "X", d) for d in DAYS[:121] if d != DAYS[0] for s in ("A.SH", "B.SZ")]
    source = pl.DataFrame(
        rows, schema=["report_date", "symbol", "institution", "partition"], orient="row"
    )
    frame, stats = r._broker_panel(DAYS[120:122], ["A.SH"], DAYS, source)
    assert frame.rows() == [(DAYS[121], "A.SH", 1.0)]
    assert stats["incomplete_windows"] == 1 and stats["empty_denominator"] == 0
