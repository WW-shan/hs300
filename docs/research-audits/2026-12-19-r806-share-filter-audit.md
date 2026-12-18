# R806：R802 动态成员历史股本遗漏复核与市值门槛影响审计（2026-12-19）

## 一、问题披露与复核目的

在复核已发布并核验远端的 [R802 动态成员结果](2026-12-18-r802-dynamic-results.md)（台账 `#497`）时发现：R802 动态池准备链路在构建 422 只历史成员的 `MarketDataMatrix` 时，未接入本地已有的 **R613-D 历史股本快照**（`data/research/r613_share_history/share_events.parquet`），导致动态池矩阵中的 `total_shares` 全部为 `NaN`，共享基础过滤器中 `market_cap_min = 1e9`（10 亿元人民币）在下限检查时被跳过。

R806 以纯只读预检（`scripts/preflight_r806_share_filter.py`）量化该遗漏对 R802 全部 7 个窗口、2 个策略变体（`static13_cq` 与 `static13_cq_r769_r768_equal_blend`）的真实影响：

- 不改写 R802 预注册、结果或台账 `#497`；
- 不调用撮合器、不计算收益或 IC；
- 通过 `scoped_matrix_cache` 隔离磁盘缓存，确认运行前后 `data/` **0 文件写入**。

---

## 二、R613-D 历史股本输入与 PIT 规则

- 文件：`data/research/r613_share_history/share_events.parquet`
  - SHA-256：`f8b5b2b60ab08e765d4b27f247055f4c4664836ba583782e5b3e8208dc173a24`（与 `qa_report.json` 核验一致，`qa_report.json` SHA-256 `22481817bdc38a568ceb785aa4012f95de72bd4b703d9eec43e635e8600ef497`，`status=passed`）
  - 规模：21,621 行、460 只证券；`change_date` 覆盖 `1979-02-23` 至 `2026-12-04`，`notice_date` 覆盖 `1988-12-28` 至 `2026-12-05`，`fetched_at` 为 `2026-12-07T13:47:14+08:00` 至 `13:49:59+08:00`。
- 口径差异说明：`scripts/repair_r613_fetch_share_history.py` 的因子构建器同时要求流通股与总股本有效（从而排除 645 条 `float_shares` 为空记录）；R802 的 `market_cap_min` 仅使用总股本，因此 R806 保留 R613-D 严格的 PIT 日期契约（`pit_date = max(change_date, notice_date, listing_date)`，交易日严格 `trade_date > pit_date`，同一可见时点取最大 `change_date` 且禁止迟到旧公告回滚，并对同键冲突 `total_shares` fail-closed），允许经过 QA 的 `float_shares=null` 行，共形成 19,893 条有效总股本 PIT 事件。
- 同时针对 `backend/app/backtest/matrix.py` 共享基础过滤器实现细节做了独立双口径核对：当矩阵不含 `replay_scale` 字段时，共享过滤器使用 `market.close`（复权收盘价）乘以 `total_shares`；R806 除注入 `total_shares` 运行真实共享 `build_basic_filter_mask` 与 `signal_matrix` 外，还独立计算了 `raw_close * total_shares`（真实未复权总市值），并同时记录两种口径下的最小值、低于 10 亿元成员日数和分歧数。

---

## 三、实测结果（全部 7 窗 × 2 策略）

- 复跑命令：
  `PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR=/tmp/r806_numba_cache uv run --frozen python ../scripts/preflight_r806_share_filter.py --output /tmp/r806_share_filter_final_1797613980_54356.json`
- 报告 SHA-256：`4752aa9cba2008d88d4a0c1d8096dd28beb755996ed472544f99f9479c7bf051`
- 核验绑定：R802 预注册 SHA-256 `7f21da78d4da0ff3f30dbdbeab90d7916090f0ff594472399604b36970d78d04` 与结果文件均核验通过。

| 窗口 | 成员日数 | 总股本覆盖 | 缺未复权价 | 真实最小总市值 (`raw_close×shares`) | 共享口径最小市值 (`close×shares`) | 低于 10 亿日数 (真实/共享) | 过滤器剔除数 | 两策略信号差异 (entry/exit/score/code) |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |
| f1 | 49,500 | 49,500 (100%) | 31 | 14.888B | 7.629B | 0 / 0 | 0 | 0 / 0 (完全一致) |
| f2 | 96,300 | 96,300 (100%) | 15 | 17.243B | 7.629B | 0 / 0 | 0 | 0 / 0 (完全一致) |
| f3 | 96,300 | 96,300 (100%) | 86 | 13.507B | 7.811B | 0 / 0 | 0 | 0 / 0 (完全一致) |
| train | 194,700 | 194,700 (100%) | 121 | 13.507B | 7.629B | 0 / 0 | 0 | 0 / 0 (完全一致) |
| validation | 79,500 | 79,500 (100%) | 174 | 13.507B | 13.943B | 0 / 0 | 0 | 0 / 0 (完全一致) |
| recent | 101,400 | 101,400 (100%) | 161 | 24.440B | 24.255B | 0 / 0 | 0 | 0 / 0 (完全一致) |
| full | 327,900 | 327,900 (100%) | 360 | 13.507B | 7.629B | 0 / 0 | 0 | 0 / 0 (完全一致) |

关键事实：

1. **100% 股本覆盖**：全期 327,900 个历史成员日全部匹配到 R613-D 严格 PIT 总股本（缺失为 0）。
2. **远高于 10 亿元门槛**：在全部可报价成员日中，真实未复权总市值最小为 **135.07 亿元**（共享 `close` 口径最小为 **76.29 亿元**），两种口径均 **0 个成员日低于 10 亿元**，两种口径间分歧数为 0。
3. **360 个缺价成员日影响不变**：这 360 个缺价成员日原本就因缺价无法进场，与是否注入股本无关。
4. **信号零变化**：在全部 7 个窗口 × 2 个策略变体（`static13_cq`、`static13_cq_r769_r768_equal_blend`）上，注入 R613-D PIT 总股本后，真实共享 `signal_matrix` 产出的 `entry`、`exit`、`score`、`entry_signal_code/ids`、`exit_signal_code/ids` 均 **逐位完全一致**（0 差异）。

---

## 四、处置结论

- R802 动态池遗漏接入 R613-D 总股本属于真实方法缺口，已在本审计如实记录；
- 但由于沪深 300 历史成分股在研究期内的最小总市值远高于 `1e9` 过滤阈值（真实最小 135.07 亿元），该遗漏对 R802 全部 7 窗 × 2 策略的过滤掩码和买卖信号 **零影响**；
- 因此 **直接沿用已发布并核验的 R802 结果与台账 `#497`**，不重跑收益回测，不修改冻结文件。
- 顺带记录一个共享模块语义提示：`backend/app/backtest/matrix.py` 的 `_build_basic_filter_mask_uncached` 仅在 `REPLAY_SCALE in market.fields` 时用 `raw_close` 算市值，否则用 `market.close`（复权价）。在 HS300 样本下两者均远大于 10 亿无差异，但若未来扩展到小盘股回测，须显式核对市值过滤所用价格口径。
