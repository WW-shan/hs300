# R581-PC — K 线污染对已发布数据产品的影响面

- research_id: `R581-PC`
- generated_at: `2026-12-04T14:55:32.406364+00:00`
- 本审计**未修改任何数据文件**、**未修改任何已发布结果字节**、**未实现任何接线**。

## 1. regime_history

- 存储行数: **2144**；其中污染日期行数 **6**
- 当前 300 成员中 ST 数量: **0**（故 HS300 口径不受 ST 快照漂移影响）

| date | 交易日 | stored up/down | 正确 up/down(当前300) | 放大倍数 up/down | score stored→correct | state stored→correct | 失真字段 | 处置 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-10-15 | **否** | 1/0 | 1/0 | 1.0/None | 63→63 | lean_strong→lean_strong | 无 | delete_non_trading_day |
| 2026-10-16 | 是 | 96/196 | 96/196 | 1.0/1.0 | 28→10 | weak→weak | score, profit_score | recompute |
| 2026-10-19 | 是 | 2224/2995 | 184/107 | 12.087/27.9907 | 39→52 | lean_weak→range | up_count, down_count, score, profit_score, speculation_score, trend_score | recompute |
| 2026-10-20 | 是 | 3658/1605 | 107/187 | 34.1869/8.5829 | 63→37 | lean_strong→lean_weak | up_count, down_count, score, profit_score, speculation_score | recompute |
| 2026-10-21 | 是 | 1878/3285 | 89/199 | 21.1011/16.5075 | 40→24 | lean_weak→weak | up_count, down_count, score, profit_score, speculation_score | recompute |
| 2026-10-22 | 是 | 513/4823 | 55/240 | 9.3273/20.0958 | 3→3 | weak→weak | up_count, down_count | recompute |

- 逐位复现成功的日期: 2026-10-15, 2026-10-16
- 非逐位复现（ST 快照漂移，~2%）: 2026-10-19, 2026-10-20, 2026-10-21, 2026-10-22

## 2. mainline_history

- 存储总行数: **245**；`kind=industry` 行数 **245**
- 污染日期行业行数: **22**
- 复算副本行数: **22**，逐位匹配行数 **22**
- 逐字段完全一致: `{"limit_up_count": true, "score": true, "leader_symbol": true}`
- 当前 300 口径正确行数: **0**（行业主线在此口径下为 0）
- 2026 年正常日单日行业行数最大/中位: **2 / 1.0**

| date | 存储行数 | 正确行数 | 存储最大涨停数 | 处置 |
| --- | --- | --- | --- | --- |
| 2026-10-19 | 6 | 0 | 10 | delete_contaminated_rows |
| 2026-10-20 | 6 | 0 | 6 | delete_contaminated_rows |
| 2026-10-21 | 5 | 0 | 5 | delete_contaminated_rows |
| 2026-10-22 | 5 | 0 | 7 | delete_contaminated_rows |

## 3. ext_data 派生字段（v3）

- 映射: `{"market_emotion_score": "score", "market_profit_score": "profit_score", "market_speculation_score": "speculation_score", "market_trend_score": "trend_score", "market_breadth_above_ma20": "above_ma20_pct"}`
- |Δ| ≥ 1 的字段: market_emotion_score, market_profit_score, market_speculation_score, market_trend_score
- 各字段最大 |Δ|（全日期）: `{"market_breadth_above_ma20": 0.0014, "market_emotion_score": 26.0, "market_profit_score": 58.0, "market_speculation_score": 35.0, "market_trend_score": 1.0}`
- 各字段最大 |Δ|（仅交易日）: `{"market_breadth_above_ma20": 0.0014, "market_emotion_score": 26.0, "market_profit_score": 58.0, "market_speculation_score": 35.0, "market_trend_score": 1.0}`

| date | field | stored | correct | Δ | 处置 |
| --- | --- | --- | --- | --- | --- |
| 2026-10-15 | market_emotion_score | 63.0 | 63 | 0.0 | drop_non_trading_day |
| 2026-10-15 | market_profit_score | 80.0 | 80 | 0.0 | drop_non_trading_day |
| 2026-10-15 | market_speculation_score | 0.0 | 0 | 0.0 | drop_non_trading_day |
| 2026-10-15 | market_trend_score | 75.0 | 75 | 0.0 | drop_non_trading_day |
| 2026-10-15 | market_breadth_above_ma20 | 1.0 | 1.0 | 0.0 | drop_non_trading_day |
| 2026-10-16 | market_emotion_score | 28.0 | 10 | 18.0 | recompute |
| 2026-10-16 | market_profit_score | 8.0 | 13 | -5.0 | recompute |
| 2026-10-16 | market_speculation_score | 0.0 | 0 | 0.0 | already_correct |
| 2026-10-16 | market_trend_score | 26.0 | 26 | 0.0 | already_correct |
| 2026-10-16 | market_breadth_above_ma20 | 0.37 | 0.3712 | -0.0012 | recompute |
| 2026-10-19 | market_emotion_score | 39.0 | 52 | -13.0 | recompute |
| 2026-10-19 | market_profit_score | 37.0 | 69 | -32.0 | recompute |
| 2026-10-19 | market_speculation_score | 28.0 | 0 | 28.0 | recompute |
| 2026-10-19 | market_trend_score | 47.0 | 48 | -1.0 | recompute |
| 2026-10-19 | market_breadth_above_ma20 | 0.4167 | 0.4181 | -0.0014 | recompute |
| 2026-10-20 | market_emotion_score | 63.0 | 37 | 26.0 | recompute |
| 2026-10-20 | market_profit_score | 91.0 | 33 | 58.0 | recompute |
| 2026-10-20 | market_speculation_score | 19.0 | 0 | 19.0 | recompute |
| 2026-10-20 | market_trend_score | 40.0 | 40 | 0.0 | already_correct |
| 2026-10-20 | market_breadth_above_ma20 | 0.3733 | 0.3746 | -0.0013 | recompute |
| 2026-10-21 | market_emotion_score | 40.0 | 24 | 16.0 | recompute |
| 2026-10-21 | market_profit_score | 32.0 | 20 | 12.0 | recompute |
| 2026-10-21 | market_speculation_score | 35.0 | 0 | 35.0 | recompute |
| 2026-10-21 | market_trend_score | 26.0 | 26 | 0.0 | already_correct |
| 2026-10-21 | market_breadth_above_ma20 | 0.2967 | 0.2967 | 0.0 | already_correct |
| 2026-10-22 | market_emotion_score | 3.0 | 3 | 0.0 | already_correct |
| 2026-10-22 | market_profit_score | 0.0 | 0 | 0.0 | already_correct |
| 2026-10-22 | market_speculation_score | 0.0 | 0 | 0.0 | already_correct |
| 2026-10-22 | market_trend_score | 14.0 | 14 | 0.0 | already_correct |
| 2026-10-22 | market_breadth_above_ma20 | 0.2567 | 0.2567 | 0.0 | already_correct |

## 4. R578（唯一 project_formal）免疫性

- result sha256 实际: `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`
- 窗口内 distinct dates: **1093**（已发布 `returns_observations` = 1093，一致: True）
- r526 PIT 在 2026-10-15 的成员数: **0**
- 污染日 price panel 行数: `{"2026-10-15": 0, "2026-10-16": 299, "2026-10-19": 300, "2026-10-20": 300, "2026-10-21": 300, "2026-10-22": 300}`
- 73 个 confirmed pairs 中宏观字段计数: `{"market_trend_score": 6, "market_breadth_above_ma20": 5, "m1_m2_scissors": 2, "m1_m2_scissors_chg_1m": 0}`

**结论**: R578 published bytes are unaffected; no amendment required for the K-line contamination issue.

## 5. 接线计划（仅设计，未实现）

| 优先级 | 文件 | 行 | 函数 | 改法 | 原因 |
| --- | --- | --- | --- | --- | --- |
| P0 | backend/app/services/regime_builder.py | 348-350 | `_compute_batch` | replace the bare enriched scan with scan_kline_safe('kline_daily_enriched', enriched_dir) | universe-level group_by('date'); currently ingests 5,570-row snapshots |
| P0 | backend/app/services/regime_builder.py | 508-509 | `run_regime_batch` | apply quarantine_filter before _aggregate_daily on the cached repo.get_enriched_range path | _refresh_enriched pre-warms the cache from the same bare scan, so the fast path is contaminated too |
| P0 | backend/app/services/regime_builder.py | 711-721 | `enriched_date_set` | skip dates in quarantined_dates('kline_daily_enriched') | 2026-10-15 otherwise becomes a computable target date for compute_regime_incremental and market_mainline |
| P0 | backend/app/backtest/engine.py | 688-690 | `_load_panel_inner` | for asset_type=='stock' use scan_kline_safe; keep ETF/index path unchanged | symbols=None universe backtests inflate to 5,570 names on the snapshot dates |
| P0 | backend/app/backtest/engine.py | 669-678 | `_load_panel_inner` | apply quarantine_filter to the cached get_enriched_range frame before returning | cache is pre-warmed by the same bare scan |
| P0 | backend/app/tickflow/repository.py | 54-60 | `_parquet_view_sql` | append `WHERE date NOT IN (<quarantined_dates>)` for views kline_daily and kline_enriched | single choke point covering _register_views, refresh_view and rebuild_views |
| P0 | backend/app/services/sector_rotation.py | 109-136 | `_prev_daily_close` | exclude quarantined_dates('kline_daily') when picking the previous partition | verified real bug: target 2026-10-16 picks the 1-row 2026-10-15 partition, dropping ~299 prev_close values |
| P1 | backend/app/backtest/entry_inputs.py | 197-206 | `calendar` | skip quarantined dates when falling back to partition-directory enumeration | 2026-10-15 is the only phantom trading day; date.shift(1) on 10-16 would land on it |
| P1 | backend/app/api/data.py | 196 | `_safe_aggregate_daily` | exclude quarantined dates from the trading_days enumeration | reports one phantom trading day |
| P1 | backend/app/api/data.py | 224 | `_safe_aggregate_enriched` | exclude quarantined dates from the trading_days enumeration | reports six phantom/extended trading days |
| P1 | backend/app/tickflow/repository.py | 2298-2322 | `_scan_date_partition_dirs` | add an optional exclude_dates parameter (used by latest_daily_date) | current result is correct by luck; a future phantom newest partition would be returned |

### 明确不改的位置

| 文件 | 行 | 函数 | 原因 |
| --- | --- | --- | --- |
| backend/app/api/data.py | 551 | `_compute_storage` | physical disk-byte accounting must report real bytes; do not quarantine |
| backend/app/api/data.py | 711 | `_clear_data_impl` | data-deletion endpoint; unrelated to read paths |
| backend/app/services/strategy_cache.py | 57-66 | `_get_enriched_mtime` | mtime is no longer used for cache invalidation (read_cache stopped using it); not a contamination path |
| backend/app/extensions/market_access.py | 104-125 | `get_vol_ma5_baseline` | PARTITION BY symbol; extra symbols do not change existing symbols' means |

### 设计文档行号勘误

| 设计文档 | 实际 |
| --- | --- |
| regime_builder.py:639 _enriched_dates() | function does not exist; enriched_date_set() is at line 711 |
| backtest/engine.py:685 load_panel() | load_panel() is at line 311; the bare scan is in _load_panel_inner() at line 688 |
| api/data.py:557 and :727 | _compute_storage() is at line 551 (disk bytes) and _clear_data_impl() at line 711 (delete endpoint); neither needs quarantine |

## 6. 重建顺序约束

- 1. Land the quarantine wiring (regime_builder._compute_batch, run_regime_batch cache path, enriched_date_set, backtest.engine._load_panel_inner, repository._parquet_view_sql, sector_rotation._prev_daily_close).
- 2. Rebuild data/regime_history for the 6 dates (delete 2026-10-15; recompute 10-16/19/20/21/22 on the HS300 basis).
- 3. Rebuild data/mainline_history for 10-19..10-22 (correct value is 0 industry rows).
- 4. Rebuild the 5 regime-derived ext_data fields for the 6 dates (v4, new dated files).
- 5. Only after 1-4: resume new factor research on kline_daily_enriched.
- Wiring must land before any rebuild; otherwise compute_regime_incremental recomputes the same wrong values from the same source.

## 7. 已知局限

- HS300 basis uses the CURRENT 300 members for the recompute (the prompt's definition). r526 PIT membership is reported separately; PIT has 0 members on 2026-10-15.
- Full-universe reproduction of the stored regime rows is exact on 2026-10-15/10-16 but within ~2% on 10-19..10-22 because load_risk_warning_symbols uses the current ST snapshot (166 names) while the stored rows used a then-larger set. HS300 basis is unaffected: ST ∩ current-300 = ∅.
- The mainline replica is a faithful copy of compute_mainline_range(kind='industry'); it is validated by exact reproduction of all 22 stored rows on limit_up_count, score and leader_symbol. Presentation rank order inside tied scores is not compared.
- This audit quantifies contamination; it does not delete, rewrite or rebuild anything, and it does not register a ResearchLedger record (the parent agent owns ledger binding).
- R578 is verified unaffected. This audit does not and must not claim R578 is invalidated, unusable or rejected.

## 8. 待主代理决策

- Approve rebuilding data/regime_history (6 rows), data/mainline_history (22 rows) and the 5 ext regime fields, or defer the rebuild and disclose it.
- Choose whether the quarantine wiring is P0 for this round (recommended: yes) or waits for a separate approval.
- Decide whether non_trading_day and full_market_snapshot need different quarantine semantics: non_trading_day should apply even on symbol-scoped reads, while full_market_snapshot only needs to apply to universe-level reads.
- R576 will flip 0->6 passing pairs once m1_m2_scissors_chg_1m is fixed (separate R581 lookahead track). That is a lookahead issue, not a K-line contamination issue, and must be amended separately.

## 复现

```bash
backend/.venv/bin/python scripts/research_r581_published_product_contamination.py --freeze-preregistration
backend/.venv/bin/python scripts/research_r581_published_product_contamination.py --run
```
