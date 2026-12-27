"""手动重算的日期边界、主线汇总与同分顺序。"""
from datetime import date, timedelta
from types import SimpleNamespace

import polars as pl
import pytest

from app.api import regime
from app.services import market_mainline, preferences, regime_builder, repair_daily

DAY = date(2024, 1, 2)


def _request(root):
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=root))
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(repo=repo)))


@pytest.fixture
def ties(tmp_path, monkeypatch):
    # 每天都是不同的主线第一，入榜天数、得分都相同，超过两个汇总的截断线。
    names = [f"M{n:02}" for n in range(20)]
    df = pl.DataFrame({
        "date": [DAY + timedelta(days=n) for n in range(len(names))],
        "member": names[::-1], "kind": "concept", "score": 50.0, "rank": 1,
        "max_boards": 2, "leader_symbol": "000001.SZ",
    })
    market_mainline.upsert_mainline_history(tmp_path, df)
    monkeypatch.setattr(preferences, "get_mainline_filter_config", lambda: {})
    return df, names


def test_mainline_leader_ties_are_resolved_before_limit(tmp_path, ties):
    _, names = ties
    result = regime.regime_mainline(_request(tmp_path))
    assert [r["member"] for r in result["leaders"]] == names[:10]


def test_phase_ties_are_resolved_before_limit(ties):
    df, names = ties
    for data in (df, df.reverse()):
        top = regime._segment_mainlines(data, DAY, data["date"].max())
        assert [r["member"] for r in top] == names[:3]


def test_phase_without_promotion_rate_has_no_private_fields(tmp_path, monkeypatch):
    df = pl.DataFrame({"date": [DAY], "phase": ["repair"], "promo_rate": [None]})
    monkeypatch.setattr(regime_builder, "load_regime_history", lambda _: df)
    segment = regime.regime_phases(_request(tmp_path))["segments"][0]
    assert segment["avg_promo"] is None
    assert not any(k.startswith("_") for k in segment)


@pytest.mark.parametrize("endpoint", ["mainline", "regime", "repair"])
@pytest.mark.parametrize("blacklist", [[], ["X"]])
def test_recompute_replaces_only_available_kinds_in_range(tmp_path, monkeypatch, endpoint, blacklist):
    before, last = DAY - timedelta(days=1), DAY + timedelta(days=1)
    old = pl.DataFrame({
        "date": [before, DAY, last, last], "rank": [1] * 4,
        "kind": ["concept", "concept", "concept", "industry"],
        "member": ["prior", "old", "stale", "keep industry"],
    })
    market_mainline.upsert_mainline_history(tmp_path, old)
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for day, n in [(DAY, 3), (last, 2)]:
        part = tmp_path / "kline_daily_enriched" / f"date={day}" / "part.parquet"
        part.parent.mkdir(parents=True)
        pl.DataFrame({"date": day, "symbol": symbols[:n], "consecutive_limit_ups": 1,
                      "amount": 100.0}).write_parquet(part)
    mapping = pl.DataFrame({"_sym_up": symbols, "concept": "X"})
    monkeypatch.setattr(market_mainline, "_load_concept_map_df", lambda _, kind: (
        (mapping, 1) if kind == "concept" else (pl.DataFrame(), 0)
    ))
    monkeypatch.setattr(preferences, "get_mainline_filter_config", lambda: {
        "min_members": 1, "max_members": 100, "blacklist": blacklist,
    })
    monkeypatch.setattr(preferences, "get_sentiment_exclude_st", lambda: False)
    monkeypatch.setattr(regime_builder, "earliest_enriched_date", lambda _: DAY)
    monkeypatch.setattr(regime_builder, "run_regime_batch", lambda *a, **kw: pl.DataFrame())
    monkeypatch.setattr(regime, "cn_today", lambda: last)
    request = _request(tmp_path)
    if endpoint == "repair":
        repo = request.app.state.repo
        repo.latest_enriched_date = lambda: last
        repair_daily._refresh_market_statistics(repo, DAY, lambda *args: None)
    elif endpoint == "mainline":
        count = regime.mainline_recompute(request)["rows"]
        assert count == (0 if blacklist else 1)
    else:
        count = regime.regime_recompute(request, start=DAY, end=last)["mainline_rows"]
        assert count == (0 if blacklist else 1)
    assert market_mainline.load_mainline_history(tmp_path, "industry")["member"].to_list() == ["keep industry"]
    expected = ["prior"] if blacklist else ["prior", "X"]
    assert market_mainline.load_mainline_history(tmp_path)["member"].to_list() == expected


def test_first_recompute_creates_history_only_for_nonempty_results(tmp_path):
    path = market_mainline.mainline_path(tmp_path)
    market_mainline.replace_mainline_range(tmp_path, DAY, DAY, "concept", pl.DataFrame())
    assert not path.exists()
    rows = pl.DataFrame({"date": [DAY], "kind": ["industry"], "rank": [1], "member": ["X"]})
    market_mainline.replace_mainline_range(tmp_path, DAY, DAY, "industry", rows)
    assert market_mainline.load_mainline_history(tmp_path, "industry").equals(rows)


def test_no_quotes_for_requested_date_preserves_history(tmp_path, monkeypatch):
    rows = pl.DataFrame({"date": [DAY], "kind": ["concept"], "rank": [1], "member": ["X"]})
    market_mainline.upsert_mainline_history(tmp_path, rows)
    other = DAY + timedelta(days=1)
    part = tmp_path / "kline_daily_enriched" / f"date={other}" / "part.parquet"
    part.parent.mkdir(parents=True)
    pl.DataFrame({"date": [other], "symbol": ["000001.SZ"], "consecutive_limit_ups": [1],
                  "amount": [100.0]}).write_parquet(part)
    mapping = pl.DataFrame({"_sym_up": ["000001.SZ"], "concept": ["X"]})
    monkeypatch.setattr(market_mainline, "_load_concept_map_df", lambda *_: (mapping, 1))
    monkeypatch.setattr(preferences, "get_mainline_filter_config", lambda: {
        "min_members": 1, "max_members": 100, "blacklist": [],
    })
    repo = _request(tmp_path).app.state.repo
    assert market_mainline.recompute_mainline_range(repo, tmp_path, DAY, other, "concept") == 0
    assert market_mainline.load_mainline_history(tmp_path).equals(rows)
