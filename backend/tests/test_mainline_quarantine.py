"""market_mainline 隔离接线契约：宇宙级主线聚合不得产出隔离日期的行。

背景（2026-12-04 实测）
------------------------
``data/kline_daily_enriched`` 的 6 个分区「宇宙口径」与其余 2157 个分区不一致：

- ``2026-10-15``：非交易日残留，仅 1 行 ``002294.SZ``；
- ``2026-10-16/19/20/21/22``：全市场快照 5563–5570 行（正常分区 228–301 行）。

``compute_mainline_range`` 是**宇宙级横截面聚合**（按概念/行业排名），必须
先按 ``quarantine_filter("kline_daily_enriched")`` 排除这 6 个日期。否则
全市场快照日会把行业/概念排名整体抬高，产出与其余交易日不可比的伪主线行
（``data/mainline_history`` 里那 22 行 ``kind=industry`` 即此类产物）。
"""
from __future__ import annotations

import types
from datetime import date

import polars as pl

from app.data_quality.kline_partitions import (
    FULL_MARKET_SNAPSHOT_PARTITIONS,
    NON_TRADING_DAY_PARTITIONS,
    quarantined_dates,
)
from app.services import market_mainline

NON_TRADING = NON_TRADING_DAY_PARTITIONS[0].date        # 2026-10-15
SNAPSHOT = FULL_MARKET_SNAPSHOT_PARTITIONS[1].date       # 2026-10-19
NORMAL = date(2026, 10, 14)                             # 干净交易日
NORMAL_2 = date(2026, 10, 23)                           # 干净交易日


def _write_enriched(root, rows: list[dict]) -> None:
    by_date: dict[date, list[dict]] = {}
    for r in rows:
        by_date.setdefault(r["date"], []).append(r)
    for d, day_rows in by_date.items():
        part = root / "kline_daily_enriched" / f"date={d.isoformat()}" / "part.parquet"
        part.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(day_rows).write_parquet(part)


def _fake_repo(tmp_path):
    return types.SimpleNamespace(store=types.SimpleNamespace(data_dir=tmp_path))


def _patch_map(monkeypatch, mapping: dict[str, list[str]]) -> None:
    map_df = pl.DataFrame(
        {
            "_sym_up": [s for s, ms in mapping.items() for _ in ms],
            "concept": [m for _, ms in mapping.items() for m in ms],
        },
        schema={"_sym_up": pl.Utf8, "concept": pl.Utf8},
    ).unique()

    def fake_load(repo, k="concept"):
        return (map_df, map_df["concept"].n_unique()) if k == "concept" else (pl.DataFrame(), 0)

    monkeypatch.setattr(market_mainline, "_load_concept_map_df", fake_load)


def _rows(d: date, spec: list[tuple[str, int, float]]) -> list[dict]:
    return [
        {"symbol": sym, "date": d, "consecutive_limit_ups": consec, "amount": amt}
        for sym, consec, amt in spec
    ]


class TestMainlineQuarantine:
    def _setup(self, tmp_path, monkeypatch):
        # 干净日：概念 X 四个涨停（2,1,1,1）
        x_spec = [("S1.SH", 2, 5e8), ("S2.SH", 1, 1e8), ("S3.SH", 1, 2e8), ("S4.SH", 1, 1e8)]
        rows = _rows(NORMAL, x_spec) + _rows(NORMAL_2, x_spec)
        # 非交易日残留：单只股票（凑不够 _MIN_LIMIT_UP=3 家）
        rows += _rows(NON_TRADING, [("S1.SH", 1, 1e8)])
        # 全市场快照：概念 Z 五家涨停 —— 若未隔离，会产出 SNAPSHOT 日的伪主线 Z
        rows += _rows(
            SNAPSHOT,
            [("A1.SH", 3, 5e8), ("A2.SH", 2, 4e8), ("A3.SH", 2, 3e8),
             ("A4.SH", 1, 2e8), ("A5.SH", 1, 1e8)],
        )
        _write_enriched(tmp_path, rows)
        _patch_map(
            monkeypatch,
            {
                "S1.SH": ["X"], "S2.SH": ["X"], "S3.SH": ["X"], "S4.SH": ["X"],
                "A1.SH": ["Z"], "A2.SH": ["Z"], "A3.SH": ["Z"], "A4.SH": ["Z"], "A5.SH": ["Z"],
            },
        )
        return _fake_repo(tmp_path)

    def test_no_quarantined_dates_in_output(self, tmp_path, monkeypatch):
        repo = self._setup(tmp_path, monkeypatch)
        out = market_mainline.compute_mainline_range(
            repo, tmp_path, NORMAL, NORMAL_2, kind="concept",
            filter_cfg={"min_members": 1, "max_members": 5000, "blacklist": []},
            exclude_st=False,
        )
        got = set(out["date"].to_list())
        forbidden = set(quarantined_dates("kline_daily_enriched"))
        assert not (got & forbidden), f"隔离日期泄漏到主线输出: {got & forbidden}"
        # 全市场快照日的伪主线 Z 必须完全消失
        assert "Z" not in set(out["member"].to_list())

    def test_normal_dates_still_produce_rows(self, tmp_path, monkeypatch):
        """证明没有过度过滤：干净交易日仍要产出主线行。"""
        repo = self._setup(tmp_path, monkeypatch)
        out = market_mainline.compute_mainline_range(
            repo, tmp_path, NORMAL, NORMAL_2, kind="concept",
            filter_cfg={"min_members": 1, "max_members": 5000, "blacklist": []},
            exclude_st=False,
        )
        assert set(out["date"].to_list()) == {NORMAL, NORMAL_2}
        x = out.filter((pl.col("date") == NORMAL) & (pl.col("member") == "X"))
        assert x.height == 1
        assert x["limit_up_count"][0] == 4

    def test_incremental_path_also_protected(self, tmp_path, monkeypatch):
        """compute_mainline_incremental 无独立扫描路径，它把 [missing[0], missing[-1]]
        传给 compute_mainline_range。即使上游把隔离日放进 missing 区间（模拟回归），
        底层 range 仍必须过滤掉隔离日。"""
        repo = self._setup(tmp_path, monkeypatch)
        import app.services.regime_builder as rb

        monkeypatch.setattr(
            rb, "enriched_date_set", lambda _repo: {NORMAL, NON_TRADING, SNAPSHOT}
        )
        out = market_mainline.compute_mainline_incremental(
            repo, tmp_path, kind="concept", today=date(2026, 12, 4)
        )
        got = set(out["date"].to_list()) if not out.is_empty() else set()
        forbidden = set(quarantined_dates("kline_daily_enriched"))
        assert not (got & forbidden), f"增量路径泄漏隔离日期: {got & forbidden}"
        # 干净日必须仍被计算（不是靠「全空」蒙混过关）
        assert got == {NORMAL}
