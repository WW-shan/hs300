# R628 prepared matrix 股票池与 PIT 成员一致性审计

- 结论：`diagnostic_only`
- 生成时间：2026-12-08T04:11:08+08:00
- Research type：`attribution` / diagnostic_only

## 结论摘要

- 机制：prepared matrix 的 symbols 不是逐窗口 PIT 成员并集，而是 **全历史 PIT membership union(460)** 与 **矩阵 load range 内 kline 至少一行价格的 symbols** 的交集；score/core_score 之后才以 left join 注入。
- train/validation 的 -114/-26 净差不是单纯丢失：PIT-only 为 138/54，同时 matrix-only（非 PIT）为 24/28；两者相抵得到 headline gap。
- matrix-only 24/28 是尚未入指数的 future current members，其 backfilled 价格构成结构性 lookahead 暴露；但这些列 score/core_score 全 null，当前 factor_rank_research 无法选择。
- recent 451 > PIT 332 的 +119 净差由 120 个 matrix-only 历史成分与 1 个 PIT-only（601989.SH）相抵；120 个全部只在 2026-10-16..22 五个全市场污染分区有行，score 全 null。
- 严格 PIT 成员并集重建后，6 个 2x 对照 run 的 stats、excess 与 equity curve 与 R627A 已发布值完全一致（最大绝对 excess 差 0）；R627A static validation -17.36% 不是 matrix symbols 截断/扩张造成。
- 合规判定：R578 preregistration **没有 `universe_policy` 字段**；现有实现是「全历史 membership union + 价格可得性」，与 R626A 已披露的 current-snapshot projection / survivorship bias 限制一致，但**不是严格逐窗口 PIT 成员集**。
- 残余风险：PIT-only 全部是已退出指数的历史成分，R580 已记录 159/160 缺少 clean K-line；strict matrix 无法补回这些价格，因此 current-snapshot 幸存者偏差仍可能影响绝对收益水平。

## 机制与代码行号证据

| # | 文件:行 | 代码要点 | 作用 |
| ---: | --- | --- | --- |
| 1 | `scripts/research_r533_core_formal_portfolio.py:302` | `"symbols": sorted(membership["symbol"].unique().to_list())` | runtime['symbols'] = 整个 r526 membership 文件的 unique symbols，而非逐窗口 PIT |
| 2 | `scripts/research_r545_stable7_risk_budget.py:392` | `seed.symbols = list(runtime["symbols"])` | prepare_panel 把 above 全历史 membership union 原样写入 seed.symbols |
| 3 | `backend/app/backtest/strategy.py:1243` | `market_data = self.engine.load_market_data_matrix_for_backtest(` | prepare_matrix_optimization 用 first.symbols 加载 matrix |
| 4 | `backend/app/backtest/strategy.py:1244` | `first.symbols,` | 确认传入的是 seed/config 的 symbols 全集 |
| 5 | `backend/app/backtest/engine.py:600` | `market = load_market_data_matrix_from_parquet(` | engine 将 symbols 传给 parquet matrix loader |
| 6 | `backend/app/backtest/matrix.py:862` | `return tuple(sorted({str(symbol) for symbol in symbols}))` | _normalize_symbol_request 只做排序去重 |
| 7 | `backend/app/backtest/matrix.py:874` | `expression &= pads.field("symbol").isin(list(symbols))` | matrix filter 只按请求 symbols 过滤，没有 score/价格覆盖/warmup 条件 |
| 8 | `backend/app/backtest/matrix.py:1062` | `actual_dates, actual_symbols = _load_or_build_matrix_axes(` | cache build 从数据扫描得到 actual symbols |
| 9 | `backend/app/backtest/matrix.py:1942` | `[str(value) for value in previous["symbols"]],` | axis cache 命中时直接返回之前保存的 symbols 列 |
| 10 | `backend/app/backtest/matrix.py:2058` | `symbols.update(str(value) for value in pc.unique(table["symbol"]).to_pylist())` | _collect_parquet_axes 对区间内所有出现过的 symbol 取并集（任意一天出现即保留） |
| 11 | `backend/app/backtest/matrix.py:1612` | `if manifest.get("symbols_request") != (None if symbols is None else list(symbols)):` | covering cache 要求 symbols_request 完全一致 |
| 12 | `backend/app/backtest/matrix.py:1621` | `if cached_start > start or cached_end < end:` | covering cache 只要求时间覆盖，覆盖缓存的完整 symbol 列会被复用 |
| 13 | `backend/app/backtest/matrix.py:1783` | `sliced = slice_market_data_matrix(market, start_id, stop_id)` | 覆盖缓存按时间切片，不按 symbols 切片 |
| 14 | `backend/app/backtest/matrix.py:1802` | `symbols=sliced.symbols,` | 切片后仍保留缓存原始 symbols 列 |
| 15 | `scripts/research_factor_increment_p5.py:962` | `skeleton.join(values, on=["symbol", "date"], how="left")` | score/core_score 以 left join 注入；非 PIT 日期的 symbols 得到 null score |
| 16 | `backend/app/backtest/matrix.py:4045` | `score[~universe | ~all_finite] = 0.0` | build_matrix_score 对 null scoring 字段赋 0，低于 entry_score=70，不能进入 entry |

**矩阵 symbols 规则（代码链复算）**

1. `research_r533_core_formal_portfolio.py:302`：`runtime['symbols'] = sorted(membership['symbol'].unique().to_list())`，即整个 `r526_unified_pit_bundle_window/daily_snapshots.parquet` 的 460 个 unique symbols，不是逐窗口 300 成员。
2. `research_r545_stable7_risk_budget.py:392`：`prepare_panel` 把该 460 个 `runtime['symbols']` 原样写入 `seed.symbols`。
3. `backtest/strategy.py:1243-1244` → `backtest/engine.py:600`：`prepare_matrix_optimization` 用 `first.symbols` 调 `load_market_data_matrix_for_backtest`，最终进入 `load_market_data_matrix_from_parquet`。
4. `backtest/matrix.py:862,874`：symbols 只做排序去重并作为 `pads.field('symbol').isin(list(symbols))` 的过滤条件；没有 score 非空、价格覆盖率或 warmup 门槛。
5. `backtest/matrix.py:2058`：`_collect_parquet_axes` 对区间内所有出现过的 symbol 取 **并集**（任意一天出现一次即保留）；`matrix.py:1942` 的 axis cache 命中会复用之前保存的 symbols 列表。
6. `backtest/matrix.py:1612,1621,1783,1802`：covering disk cache 要求 `symbols_request` 完全一致，但只要求时间覆盖；时间切片保留缓存原始 symbols 列，不按 symbols 再切片。
7. `research_factor_increment_p5.py:962`：`score`/`core_score` 用 left join 注入 matrix skeleton；非 PIT 日期/非成员的 symbols 得到 null；`matrix.py:4045` 对 null scoring 赋 0，低于 `entry_score=70`，不能进入 entry。

## 三窗口 PIT vs prepared matrix 差集量化

| 窗口 | PIT ever | matrix | intersection | PIT-only | matrix-only | matrix-PIT |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 412 | 298 | 274 | 138 | 24 | -114 |
| validation | 325 | 299 | 271 | 54 | 28 | -26 |
| recent | 332 | 451 | 331 | 1 | 120 | +119 |

### PIT-only 与 matrix-only 前 20 个代码

**train**

- PIT-only (138): 000066.SZ, 000069.SZ, 000656.SZ, 000661.SZ, 000703.SZ, 000723.SZ, 000728.SZ, 000733.SZ, 000783.SZ, 000786.SZ, 000800.SZ, 000860.SZ, 000876.SZ, 000877.SZ, 000983.SZ, 001289.SZ, 002007.SZ, 002008.SZ, 002024.SZ, 002032.SZ
- matrix-only (24): 000657.SZ, 000988.SZ, 001391.SZ, 002353.SZ, 002532.SZ, 002625.SZ, 002837.SZ, 300251.SZ, 300476.SZ, 300803.SZ, 301165.SZ, 301236.SZ, 301308.SZ, 302132.SZ, 600221.SH, 600549.SH, 601018.SH, 601058.SH, 601456.SH, 603893.SH

**validation**

- PIT-only (54): 000661.SZ, 000733.SZ, 000786.SZ, 000800.SZ, 000876.SZ, 000983.SZ, 001289.SZ, 002007.SZ, 002129.SZ, 002180.SZ, 002252.SZ, 002271.SZ, 002410.SZ, 002459.SZ, 002555.SZ, 002601.SZ, 002603.SZ, 002812.SZ, 002821.SZ, 002841.SZ
- matrix-only (28): 000657.SZ, 000988.SZ, 002202.SZ, 002353.SZ, 002384.SZ, 002532.SZ, 002558.SZ, 002602.SZ, 002625.SZ, 002837.SZ, 300251.SZ, 300476.SZ, 300803.SZ, 300866.SZ, 301165.SZ, 301308.SZ, 600118.SH, 600221.SH, 600522.SH, 600549.SH

**recent**

- PIT-only (1): 601989.SH
- matrix-only (120): 000066.SZ, 000069.SZ, 000656.SZ, 000703.SZ, 000723.SZ, 000728.SZ, 000733.SZ, 000783.SZ, 000860.SZ, 000877.SZ, 002007.SZ, 002008.SZ, 002024.SZ, 002032.SZ, 002044.SZ, 002064.SZ, 002120.SZ, 002146.SZ, 002153.SZ, 002157.SZ

### 原因分类

| 窗口 | PIT-only: 窗口内无 kline | PIT-only: 完全无 kline | PIT-only: 仅有窗口后行 | matrix-only: 非 PIT | matrix-only: score 全 null | matrix-only: regular 价格史 | matrix-only: 仅污染分区 | intersection: score 全 null |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 138 | 3 | 135 | 24 | 24 | 24 | 0 | 0 |
| validation | 54 | 2 | 52 | 28 | 28 | 28 | 0 | 0 |
| recent | 1 | 1 | 0 | 120 | 120 | 0 | 120 | 30 |

补充：matrix axis 构建没有 warmup 过滤；warmup 只影响 `load_start`。`first_price_after_formal_start`（仅作披露）在 train/validation/recent 分别为 12/1/152。

### 每日 score 覆盖

| 窗口 | 天数 | 平均 PIT 成员/日 | 平均有 score 成员/日 | 最小 | 最大 | 平均覆盖率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 725 | 300.0 | 228.3 | 203 | 263 | 76.11% |
| validation | 265 | 300.0 | 261.4 | 247 | 270 | 87.14% |
| recent | 338 | 300.0 | 281.9 | 268 | 300 | 93.97% |

## recent 451 > PIT 332 的专项解释

- full 与 recent prepared matrix 的 symbols 集完全相同：`True`，same `symbols_sha256 = 02f3bd5f51bfacc11bbde1d04cfb24c658b95f0c5426c7084d70832281a92541`。
- recent matrix 451 = 300 current members + 151 historical constituents；PIT recent 332 = 300 current + 32 historical。
- 多出的 120 个 matrix-only 全部为历史成分，且只在 2026-10-16, 2026-10-19, 2026-10-20, 2026-10-21, 2026-10-22 五个全市场污染分区有行（R580 记录：2026-10-15 为 1 行非交易日，其余 5 个为 5570/5563/5567/5566/5567 行）。
- 这 120 列的 `score`/`core_score` 全 null，无法通过 `entry_score=70`；因此在本策略中不构成交易选择前视。但矩阵列轴被污染分区扩张，属于结构性数据污染风险。

## 合规判定

- R578 prereg `universe_policy` 字段存在：**False**（值为 `None`）。
- R626A 已披露的 universe policy：`current HS300 constituent projection over historical dates (survivorship bias disclosed)`。
- R626D/R627A known limit：当前快照的 HS300 成员与行业历史是当前名单回溯投影的重建代理，存在幸存者偏差。
- 有效代码语义：全历史 PIT membership union（460 unique）∩ matrix load range 内 kline 至少一行价格的 symbols；不是逐窗口 PIT membership union。
- 是否严格逐窗口 PIT：**False**。
- 是否违反 R578 prereg：**False**。
- 判定：R578 preregistration 没有 universe_policy 字段，因此不存在可被违反的逐窗口 PIT 条款。有效实现（全历史 membership union + 价格可得性）与 R626A 已披露的 current-snapshot projection/survivorship-bias 限制一致；但 prepared matrix 的 symbols 不能解释为严格逐窗口 PIT 成员集。

## 影响评估：严格 PIT 成员并集重建的 6 个 2x 对照

| variant | window | baseline annual | strict annual | Δ annual | baseline excess | strict excess | Δ excess | baseline trades | strict trades | stats= | curve= |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| static_equal | validation | +5.04% | +5.04% | +0.0000 | -17.36% | -17.36% | +0.0000 | 40 | 40 | True | True |
| conditional_equal | validation | +16.93% | +16.93% | +0.0000 | -6.09% | -6.09% | +0.0000 | 41 | 41 | True | True |
| static_equal | full | +13.90% | +13.90% | +0.0000 | +13.53% | +13.53% | +0.0000 | 202 | 202 | True | True |
| conditional_equal | full | +11.99% | +11.99% | +0.0000 | +11.59% | +11.59% | +0.0000 | 217 | 217 | True | True |
| static_equal | recent | -3.25% | -3.25% | +0.0000 | +5.90% | +5.90% | +0.0000 | 52 | 52 | True | True |
| conditional_equal | recent | -6.55% | -6.55% | +0.0000 | +2.59% | +2.59% | +0.0000 | 52 | 52 | True | True |

- run_count = 6；all_stats_equal = True；all_curves_equal = True；max_abs_excess_delta = 0.0000000000。
- 解读：严格 PIT 成员并集重建后，6 个 2x 对照回测（static_equal / conditional_equal × validation/full/recent）的 stats、excess 与 equity curve 均与 R627A 已发布值完全一致（最大绝对 excess 差 0）。因此 matrix symbols 的截断/扩张不是 R627A validation gate 失败的原因；R626D/R627A 关于 validation 失败的结论对 matrix 列 universe 稳健。

## R580 已知数据缺口交叉核对

- R580 result：`e9da8eb64ac0b456dc6d522707729cc1a452465ed3532a8732d8d5ff5b153731`，conclusion=`data_gap`。
- 历史成分 160 个；`without_clean_kline` = 159；`contaminated_only` = 150；`without_any_kline` = 000627.SZ, 000671.SZ, 000961.SZ, 600068.SH, 600297.SH, 600705.SH, 600837.SH, 601198.SH, 601989.SH。
- 本审计的 PIT-only 集合（train 138、validation 54、recent 1）经集合核对全部是历史成分，且全部落在 R580 记录的 no-clean-kline 历史成分范围内。

## 风险与限制

- R578 preregistration 没有 universe_policy 字段；本审计的 effective code policy 是从代码链复算得到，不是既有 prereg 条款。
- prepared matrix 的列 universe 不是逐窗口 PIT 成员集：它是全历史 PIT membership union(460) ∩ 该窗口 kline 中至少一行价格的 symbols；train/validation 为 298/299，recent/full 为 451。
- train/validation 的 PIT-only 138/54 全部是已退出指数的历史成分；R580 已记录 160 个历史成分中 159 个缺少 clean K-line（150 个只在污染分区出现），这是已知数据缺口与幸存者偏差，不是 matrix 构造新增的截断。
- recent 451 中的 120 个 matrix-only symbols 全部为历史成分，且只在 2026-10-16..22 五个全市场污染分区有行；这些列 score/core_score 全 null，不能进入 factor_rank_research entry（阈值 70），未观察到前视交易；但矩阵列轴被污染分区扩张是结构性风险。
- 严格 PIT 成员并集重建后，6 个 2x 对照 run 的 stats、excess 与 equity curve 与 R627A 已发布值完全一致（最大绝对 excess 差 0）；因此 R627A static validation -17.36% 不是 prepared matrix symbols 截断/扩张造成。
- 严格 PIT 重建只能删除 score 全 null 的 matrix-only 列；它不能补回 138/54/1 个无价格的 PIT 历史成分，因此不能消除 current-snapshot 幸存者偏差对绝对水平的影响。
- 本审计为 diagnostic_only / attribution，不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据。
- 纯历史只读：无前向采集、同步、定时或网络；output_policy 全 false/null。
- kline 完整树包含 2026-11-05 后分区（至 2026-12-07），但 prepared matrix 与所有回测的收益区间均截止 2026-11-05。

## 负面知识

- R578 的 universe 不是逐窗口 PIT membership；r533.load_runtime_inputs 使用整个 membership 文件的 unique symbols 作为 runtime['symbols']，r545.prepare_panel 原样传给矩阵。
- train/validation 的 headline gap -114/-26 并非净丢失：138/54 个 PIT 成员完全缺席，同时 24/28 个非 PIT（未来 current members）被纳入，净差正好 -114/-26。
- recent 的 +119 headline gap 由 120 个非 PIT 历史成分贡献、1 个 PIT 成员（601989.SH）缺席抵消；120 个全部只出现在 2026-10-16..22 污染分区。
- R627A static validation -17.36% 与 conditional -6.09% 在 strict PIT 重建下完全不变；matrix universe artifact 不是 validation gate 失败的解释。
- R580 已记录 160 个历史成分中 159 个无 clean K-line；本次进一步把它映射到 per-window PIT 缺口（train 138、validation 54、recent 1）。
- 不能判定缺失历史成分的后续收益相关性（本地无其 clean K-line），因此 current-snapshot 幸存者偏差仍可能导致绝对水平偏差。

## Gate

| check | pass |
| --- | --- |
| three_window_set_difference_quantified | True |
| mechanism_located_with_code_line_evidence | True |
| impact_assessment_control_runs_complete | True |
| compliance_determination_explicit | True |

**Conclusion: `diagnostic_only`**

> 本文件是纯历史只读 attribution/diagnostic_only 证据；不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据。
