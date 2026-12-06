# R600 — R577A 宏观数据修复可行性

> 只读可行性分析；不抓取外部数据、不运行同步/构建/ledger、不修改任何冻结产物。
> 生成日期：2026-12-06；代码基线：`934e5a09 feat(research): add R599 null-aware macro voting mechanism audit`。
> 目标：判断能否把 R577A 涉及的 8 个停更/陈旧宏观字段修复到 `2026-12-02` 所需的 `alt_hs300` 扩展数据版本。

## 0. 总裁决

### 0.1 结论摘要

8 个字段都能修复，但没有现成的一键入口：

- **本地纯重算可补（4 个字段）**：`hs300_turnover_z`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`shibor_tightness_z`。
- **必须外部重采（3 个字段）**：`ah_premium_z`、`ah_premium_chg_1m`、`margin_safety_z`；原始缓存 `data/research/r194_ah` 与 `data/research/r178_margin_account` 均不存在。
- **必须刷新港股指数缓存（1 个字段）**：`hsi_rel_hs300_20d`；HSI/HSCEI 本地只到 `2026-11-04`，而 HS300 指数已到 `2026-12-04`。同源的 `hsi_mom_20d`、`hsciei_mom_20d` 也在 `2026-11-04` 后保持常数，属于“非空但陈旧”的隐性污染。
- **构建侧不是纯数据问题**：`build_alt_factor_data.py` 共硬编码读取 8 个 scan 证据文件（本任务涉及其中 5 个：r194/r196/r197/r198/r201）；必须新增 scan 覆盖入口或影子数据根，不能覆盖旧证据。新版本必须使用新 `config_id`，不得原地重建 v3/v4。

### 0.2 R577A pair 数算术修正

R577A `metrics.confirmed_finalists` 共 **73** 条。按 `macro_id` 统计，本任务 7 个停更字段的 pair 数为：

| 字段 | confirmed pairs |
| --- | ---: |
| `ah_premium_chg_1m` | 10 |
| `ah_premium_z` | 7 |
| `hs300_turnover_z` | 3 |
| `margin_safety_z` | 2 |
| `nh_nl_diff_20d` | 2 |
| `nh_nl_diff_z` | 2 |
| `shibor_tightness_z` | 6 |
| **7 字段合计** | **32** |

因此任务文本中的“7 个字段共 33 pair”应修正为 **32 pair**。加上第 8 个字段 `hsi_rel_hs300_20d` 的 **1** 个 pair，8 字段合计才是 **33 pair**。R588 的 `data_gap_pair_count=33` 与这个口径一致；R599 的交叉验证也已经给出同样的 32+1 修正。

如果同时考虑同一 HSI/HSCEI 缓存驱动的 `hsi_mom_20d`（3 pair）和 `hsciei_mom_20d`（7 pair），受港股陈旧值影响的 R577A pair 合计为 **43**：13 个本地可补（turnover 3 + breadth 4 + shibor 6）+ 11 个港股刷新（hsi_mom 3 + hsciei_mom 7 + hsi_rel 1）+ 19 个 AH/margin 外部重采（AH 17 + margin 2）。

### 0.3 三个关键事实

1. **2026-10-16 悬崖不是上游统一停更**：`r194`、`r196`、`r197`、`r198`、`r201` 五个 scan 的 `monthly_records` 都停在 `2026-08-31`。`build_alt_factor_data.py` 把记录日 `+1 day` 作为 `effective_date`，并只保留 age `0..45 days`，因此最后有效日恰好是 `2026-10-16`。`r203` 的 scan 到 `2026-10-16`，对应最后有效日 `2026-12-01`，是同一机制的另一个实例。
2. **`hsi_rel_hs300_20d` 的 v4 截止日不能直接当作 HSI 数据截止日**：v4 实测 `hsi_rel` 停在 `2026-11-20`，主要是构建时 `kline_index_daily` 只到 `2026-11-20`；当前 `000300.SH` 已补到 `2026-12-04`。如果现在直接重跑 builder，HSI 腿仍停在 `2026-11-04`，`hsi_rel` 会“看似补到 2026-12-02”但实际使用陈旧 HSI 动量，这是不可接受的伪补齐。
3. **本地全历史重建不能保证复现旧 scan**：用当前 `kline_daily_enriched` + `r157/r387` 重算，`2026-08-31` 的 `turnover_20d` 与 `nh_nl_diff_20d` 可以精确复现旧 scan（详见第 6 节），但更早月份存在差异（`turnover_20d` 最大绝对差 0.1005、`nh_nl_diff` 最大绝对差 0.1167）。因此 recommended path 是 **保留 2018-02..2026-08 的旧 records，只追加 2026-09-30 和 2026-10-30 两条新记录**，而不是全量重写 scan 历史。

## 1. 字段上游链表

`build_alt_factor_data.py` 中的生产函数和 scan 依赖如下（行号基于当前 HEAD）：

| 字段 | 生产函数 | 读取的 scan | 原始上游 / 计算链 |
| --- | --- | --- | --- |
| `ah_premium_z`, `ah_premium_chg_1m` | `_ah_premium_daily`（L1476） | `r194_ah_premium_scan.json` | `data/research/r194_ah/h_history.parquet`（H 股日收盘）+ `hkd_cny.parquet`（BOC 港元/人民币）+ `kline_daily_enriched.raw_close`；按日计算 A/H premium 横截面中位数，再取 20d 均值、expanding z 和月度差分 |
| `hs300_turnover_z` | `_turnover_level_daily`（L1647） | `r201_turnover_scan.json` | `kline_daily_enriched.turnover_rate` + PIT HS300 成员；成员日换手率中位数 → 20d rolling mean → 月度 expanding z；不是“指数成交额” |
| `margin_safety_z` | `_margin_safety_daily`（L1540） | `r196_margin_safety_scan.json` | AkShare `stock_margin_account_info()` 的 `平均维持担保比例`（R178 缓存 `r178_margin_account/margin_account.parquet`）；月度 expanding z 与 20 期差分 |
| `nh_nl_diff_20d`, `nh_nl_diff_z` | `_breadth_daily`（L1567） | `r197_breadth_scan.json` | `kline_daily_enriched.close` + PIT HS300 成员；20d 新高/新低比例差 → 20d rolling mean → 月度 expanding z |
| `shibor_tightness_z` | `_shibor_tightness_daily`（L1594） | `r198_shibor_scan.json` | `data/research/macro/shibor.parquet` 的 `3M-定价`；月度 expanding z（12 个月起步） |
| `hsi_rel_hs300_20d` | `_hk_risk_daily`（L1504） | 无 scan | `data/research/r195_hk/HSI.parquet`、`HSCEI.parquet` 与 `kline_index_daily` 的 `000300.SH`；HSI 20d 动量减 HS300 20d 动量 |
| `hsi_mom_20d`, `hsciei_mom_20d` | `_hk_risk_daily`（L1504） | 无 scan | 同上，分别取 HSI/HSCEI 的 20d 动量；当前 cache 只到 `2026-11-04`，`join_asof(..., strategy="backward")` 无 freshness cap，因此 11-05 之后是旧值 carry-forward |

补充说明：`_turnover_extended_daily`（L1674）读取 `r203_turnover_scan.json`，是 `hs300_turnover_z_ext2017` / `hs300_turnover_chg_20d_ext2017` 的来源，不属于本任务 8 字段，但同样受 scan 冻结机制影响，见第 4.2 节末尾。

## 2. 本地覆盖与停更因果

### 2.1 本地上游覆盖实测

| 上游 | 本地状态 / 截止 |
| --- | --- |
| `data/research/macro/shibor.parquet` | 存在；2,405 rows；2015-05-08..2026-11-13；`3M-定价` 0 null |
| `data/research/r195_hk/HSI.parquet` | 存在；3,251 rows；2013-08-20..2026-11-04；close 0 null |
| `data/research/r195_hk/HSCEI.parquet` | 存在；3,251 rows；2013-08-20..2026-11-04；close 0 null |
| `data/kline_index_daily` 的 `000300.SH` | 存在；2,164 rows；2018-01-02..2026-12-04；close 0 null |
| `data/kline_daily_enriched` | 2,163 partitions；2018-01-02..2026-12-02；正常日约 300 rows（2026-10-16/19/20/21/22 为全市场 5,563–5,570 rows）；2026-12-02 当天 `turnover_rate` 有 188 null（此前至 11-30 均为 0 null） |
| `data/research/r157_membership/monthly_snapshots.parquet` | 存在；10,800 rows；2018-01-01..2020-12-01；月频快照 |
| `data/research/r78_daily_membership/daily_snapshots.parquet` | 存在；419,700 rows；1,399 sessions；2020-12-31..2026-10-14；每 session 300 |
| `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` | 存在；424,200 rows；1,414 sessions；2020-12-31..2026-11-05；每 session 300 |
| `data/research/r387_membership/daily_snapshots.parquet` | 存在；427,500 rows；1,425 sessions；2020-12-31..2026-11-20；每 session 300；460 个 distinct symbols |
| `data/research/macro/margin_sse.parquet` | 存在；2,000 rows；2018-07-13..2026-10-14；只有融资/融券余额等字段，不含 `maintenance_ratio`，不能替代 R178 |
| `data/hs300/current_members.json` | 单日快照，`as_of=2026-12-04`，`count=300`；不能冒充日度历史成员名单 |
| `data/research/r194_ah` | **不存在**（含 `pairs.json`、`h_history.parquet`、`hkd_cny.parquet` 全部缺失） |
| `data/research/r178_margin_account` | **不存在** |
| `data/research/r197_breadth` | **不存在**（`daily.parquet` 缺失） |
| `data/research/r201_turnover` | **不存在**（`daily.parquet` 缺失） |
| `data/research/r203_turnover` | **不存在** |
| `data/research/r199_concentration` | **不存在**（非本任务 8 字段，但同属冻结 scan 家族） |

R579（`data/factor_research/research/r579_window_extension_probe_2026-12-04_result.md`）已验证 `r387` 在共同 session 上与 `r526` 逐行一致（双向 anti-join 均为 0），并多出 11 个 session；`r387` 也是 `r78` 在共同 1,399 个 session 上的 `(query_date, symbol)` 逐行一致超集（本次只读复核，only-r78=0、only-r387=0、每 session 计数一致）。因此 `r157 + r387` 可以作为 2018..2026-11-20 的 PIT 成员来源；`r526` 到 `2026-11-05`，足以覆盖 2026-10-30 月末 scan，但不足以覆盖 11-05 之后的扩展，当前优先使用 r387。

### 2.2 停更机制：冻结 scan + 45-day cap

五个 scan 的最新记录和对应字段：

| scan | `monthly_records` 最后记录 | 覆盖字段 | 45-day 最后有效日 |
| --- | --- | --- | --- |
| `r194_ah_premium_scan.json` | 2026-08-31（102 records） | `ah_premium_z`, `ah_premium_chg_1m` | 2026-10-16 |
| `r196_margin_safety_scan.json` | 2026-08-31（102 records） | `margin_safety_z`, `margin_safety_chg_20d` | 2026-10-16 |
| `r197_breadth_scan.json` | 2026-08-31（102 records） | `nh_nl_diff_z`, `nh_nl_diff_20d` | 2026-10-16 |
| `r198_shibor_scan.json` | 2026-08-31（102 records） | `shibor_tightness_z` | 2026-10-16 |
| `r201_turnover_scan.json` | 2026-08-31（102 records） | `hs300_turnover_z`, `hs300_turnover_chg_20d` | 2026-10-16 |
| `r203_turnover_scan.json` | 2026-10-16（118 records） | `hs300_turnover_z_ext2017`, `hs300_turnover_chg_20d_ext2017` | 2026-12-01 |

算例：`2026-08-31` 记录 → `effective_date = 2026-09-01` → age 45 的最后一天是 `2026-10-16`。这和 v3/v4 中 7 个字段的最后有效日完全吻合。**不是 8 月 31 日上游统一停更**：例如 shibor 原始数据到 11-13、`kline_daily_enriched` 到 12-02、`000300.SH` 到 12-04。

### 2.3 v3/v4 实测字段状态

| 字段 | v3 last non-null | v4 last non-null | 备注 |
| --- | --- | --- | --- |
| `ah_premium_chg_1m` | 2026-10-16 | 2026-10-16 | scan 冻结 |
| `ah_premium_z` | 2026-10-16 | 2026-10-16 | scan 冻结 |
| `hs300_turnover_z` | 2026-10-16 | 2026-10-16 | scan 冻结 |
| `margin_safety_z` | 2026-10-16 | 2026-10-16 | scan 冻结 |
| `nh_nl_diff_20d` | 2026-10-16 | 2026-10-16 | scan 冻结 |
| `nh_nl_diff_z` | 2026-10-16 | 2026-10-16 | scan 冻结 |
| `shibor_tightness_z` | 2026-10-16 | 2026-10-16 | scan 冻结 |
| `hsi_rel_hs300_20d` | 2026-11-20 | 2026-11-20 | v4 构建时 HS300 指数只到 11-20；不是 HSI 数据日 |
| `hsi_mom_20d` / `hsciei_mom_20d` | 2026-12-02 | 2026-12-02 | 非空，但 2026-11-04 后数值恒为 -0.014870354795000762 / -0.008780866748288374，属于陈旧 carry-forward |

v3 有 2,163 partitions、110 列（`symbol` + 109 fields）；v4 有 2,162 partitions（缺 `2026-10-15`）、112 列（`symbol` + 111 fields），两者均覆盖 `2018-01-02..2026-12-02`，最后分区 459 rows。该差异来自 `NON_TRADING_DAY_PARTITIONS` 对 `2026-10-15` 的读取侧隔离，不应在修复时重新引入。

R580-SF v2（`data/factor_research/research/r580_stale_field_rebuild_feasibility_2026-12-04_v2_result.md`，2026-12-04）当时记录 `kline_index_daily` 只到 2026-11-20，并把 `hsi_rel_hs300_20d` 归为 `blocked_by_index_kline_lag`；现在 `000300.SH` 已到 2026-12-04，这一项已解除。当前 `hsi_rel` 的剩余阻塞是 HSI/HSCEI cache 只到 2026-11-04 且无 freshness cap，而不是 HS300 指数滞后。

## 3. 八字段逐项可行性

| 字段 | R577A confirmed pairs | 数据来源 | 可行性 | 说明 |
| --- | ---: | --- | --- | --- |
| `ah_premium_chg_1m` | 10 | 外部 AH + FX | **部分可行** | 原始缓存全部缺失；可重采，但必须重算完整 A/H premium 日序列和月度 scan |
| `ah_premium_z` | 7 | 外部 AH + FX | **部分可行** | 同上 |
| `hs300_turnover_z` | 3 | 本地 K 线 + PIT 成员 | **可** | 缺 `r201_turnover/daily.parquet`，但可从当前 K 线重算并 append-only 扩展 scan |
| `margin_safety_z` | 2 | 外部两融账户统计 | **部分可行** | 缺 `r178_margin_account/margin_account.parquet`；`margin_sse.parquet` 不能替代；可用 AkShare `stock_margin_account_info` 重采 |
| `nh_nl_diff_20d` | 2 | 本地 K 线 + PIT 成员 | **可** | 缺 `r197_breadth/daily.parquet`，但可从当前 K 线重算并 append-only 扩展 scan |
| `nh_nl_diff_z` | 2 | 本地 K 线 + PIT 成员 | **可** | 同上 |
| `shibor_tightness_z` | 6 | 本地 SHIBOR | **可** | 原始 cache 到 2026-11-13；只需重算月度 scan，无需外部请求 |
| `hsi_rel_hs300_20d` | 1 | 本地 HS300 + 外部 HSI/HSCEI | **部分可行** | HS300 已到 12-04，但 HSI/HSCEI 只到 11-04；必须刷新港股 cache 并增加 freshness 保护 |
| **合计** | **33** |  |  | 7 个停更字段 32 + `hsi_rel` 1 |

### 3.1 AH premium（`ah_premium_z`, `ah_premium_chg_1m`）

当前 `data/research/r194_ah` 整个目录缺失，且 backend 没有 AH 数据 service；恢复只能走 research fetch + scan 链：

1. `pairs.json`：从 `ak.stock_zh_ah_spot_em()` 的 A/H 配对中筛选“曾属于 HS300”的 A 股代码；现有 `scripts/probe_r194_ah.py` 只读 `r78_daily_membership`（到 2026-10-14），不足以覆盖 10 月后新纳入成员，必须改用 `r157 + r387`（或再叠加当前快照，但当前快照不能用于历史回填）。
2. `h_history.parquet`：`scripts/fetch_r194_ah.py` 逐只调用 `ak.stock_zh_ah_daily(symbol=h_code, start_year="2018", end_year="2026")`；需要检查每只 H 股的历史覆盖和失败列表。
3. `hkd_cny.parquet`：`r194` scan 的 `_hkd_cny()` 调用 `ak.currency_boc_safe()` 的 `港元` 列；该缓存同样缺失，必须重采。
4. 用 `git show e0407aad:scripts/backtest_r194_ah_premium_scan.py` 恢复月度 scan（该文件在 `0d83fd6c` 被 prune），将 `HOLDOUT_END` 从 `2026-08-31` 改为至少 `2026-10-31`；按 `_ah_daily()` 的同一口径计算 20d median 和月度 z/chg。若只做 append-only，只需 2026-08 中旬..10-30 的 A/H 日数据，并用旧 scan 的 2018-02..2026-08 月度记录作为 z 的历史基底；只有要重建旧 records 时才需要 2018 起的完整日历史。

风险：A/H 配对会随 H 股代码、改名、退市和 HS300 成员变化而变化；重采后的 2026-08-31 旧记录若不能与旧 scan 对齐，不能把新旧记录混用。该字段应评为 **部分可行、需外部实测**。

### 3.2 HS300 turnover（`hs300_turnover_z`）

`r201_turnover/daily.parquet` 缺失，但原始数据充足：

- `kline_daily_enriched` 的 `turnover_rate` 到 `2026-12-02`；10-30 当天 300 个成员 0 null，且 10-30 是 10 月最后一个交易日。
- 可用 `scripts/probe_r201_turnover.py` 的同一算法：按 `r157 + r387` PIT 成员计算每日成员换手率中位数，`members >= 100`，20d rolling mean（min_samples=15）。
- 不要直接运行现有 probe：它硬编码 `r157 + r78`，`r78` 只到 `2026-10-14`，会缺失 10 月下旬数据。
- 不要使用 `kline_index_daily` 的成交额或 `amount` 代替 `turnover_rate`；两者量纲和成员口径不同。

本次只读复核表明：用当前 K 线重算的 `2026-08-31 turnover_20d = 0.8309179216784013` 与旧 `r201_turnover_scan` 最后记录 **完全一致**；但全历史 102 个记录中，较早月份与旧 scan 存在差异（最大绝对差 0.1005，均值 0.0245）。因此应采用“旧 records 保留 + 只追加 2026-09-30 / 2026-10-30”的 append-only 方案。`hs300_turnover_chg_20d` 是同一 scan 的兄弟字段，也会随修复一起恢复；它不在 R577A 的 8 字段里，但不应遗漏。

### 3.3 Margin safety（`margin_safety_z`）

`data/research/r178_margin_account/margin_account.parquet` 缺失，且 backend 没有两融账户统计 service；`scripts/probe_r196_margin_safety.py` 只读取该 cache，不会抓取。可复用的抓取代码在历史提交 `10a97b07` 的 `scripts/backtest_r178_margin_leverage_scan.py`：

```text
raw = ak.stock_margin_account_info()
rename 日期 -> date
rename 平均维持担保比例 -> maintenance_ratio
```

`akshare.stock_margin_account_info` 已存在于当前环境，返回东方财富“两融账户统计”的 `平均维持担保比例`。`data/research/macro/margin_sse.parquet` 只有融资余额、融券余额等字段（2,000 rows，2018-07-13..2026-10-14），**不是** maintenance ratio 的替代品。

若只 append 2026-09/10 两条记录，接口只需覆盖 2026-08 中旬..10-30 的日数据（用旧 scan 月度记录作为 z 的历史基底）；只有要重算 2018 起的完整 scan 才要求 2018..2026 全历史。该字段评为 **部分可行、需外部实测**。

### 3.4 Breadth（`nh_nl_diff_20d`, `nh_nl_diff_z`）

`r197_breadth/daily.parquet` 缺失，但全部输入本地可得：

- `kline_daily_enriched.close` 到 `2026-12-02`。
- PIT 成员用 `r157 + r387`；10-30 的 r387 快照有 300 个成员，且 300 个成员均有 close。
- 算法与 `scripts/probe_r197_breadth.py` 一致：每个 symbol 的 20d rolling max/min → 新高/新低比例 → `nh_nl_diff = nh20_ratio - nl20_ratio` → 20d rolling mean（min_samples=20）。

本次只读复核：用当前 K 线重算的 `2026-08-31` 值为 `nh_nl_diff = 0.03333333333333334`、`nh_nl_diff_20d = -0.014999999999999975`，与旧 `r197_breadth_scan` 记录一致（旧记录为 `0.03333333333333334` / `-0.015000000000000003`）。同样，全历史重算存在较早月份的差异（`nh_nl_diff` 最大绝对差 0.1167），因此只追加新月份。两个字段均评为 **可**。

### 3.5 SHIBOR（`shibor_tightness_z`）

`data/research/macro/shibor.parquet` 完整到 `2026-11-13`，包含 2,405 rows、`3M-定价` 0 null。`scripts/probe_r198_shibor.py` 只读取并生成 probe JSON，不生成月度 scan；需要按历史 `scripts/backtest_r198_shibor_scan.py`（`a862106d`，已被 `0d83fd6c` 删除）的 `_shibor_monthly` 逻辑，计算到 2026-10-30 的月末记录并追加。

本次只读复核中，用当前 shibor 重算的 97 个可对齐旧月份与旧 `r198_shibor_scan` 记录 **全部逐值一致（max abs diff = 0）**；因此该字段的本地可复现性最好。无需运行 `scripts/rebuild_macro_caches.py`：它对已存在的非空 shibor cache 直接 `continue`，不会刷新；若未来要刷新到 11-13 之后，必须另建 fetch 路径或显式替换 cache。该字段评为 **可**。

同源提醒：`shibor_3m` 和 `shibor_3m_chg_20d` 由 `build_alt_factor_data.py` L1098-1116 直接 `join_asof(..., strategy="backward")` 生成，无 freshness cap；v4 在 `2026-11-13` 后恒为 `1.4` / `-0.03`。它们不在本任务 8 字段内，但 R577A 还有 2 个 `shibor_3m` confirmed pairs；若目标是全部宏观 pair 都不含陈旧值，需要把 shibor cache 刷新到 12-02，或给该 asof join 增加 freshness gate。

### 3.6 HSI/HSCEI（`hsi_rel_hs300_20d`，以及同源 `hsi_mom_20d`、`hsciei_mom_20d`）

- HS300 腿：`kline_index_daily` 的 `000300.SH` 到 `2026-12-04`，2,164 rows，close 0 null；标准维护入口是 `index_sync.sync_and_persist_index_daily`（`backend/app/jobs/daily_pipeline.py:592`；API `/api/indices/sync_daily`），当前不需要人工修复。
- 港股腿：`HSI.parquet`、`HSCEI.parquet` 都只到 `2026-11-04`；`scripts/probe_r195_hk.py` 只在文件不存在时抓取（`if path.exists(): return`），当前直接运行不会刷新。
- 无标准服务入口：`backend/app/services/index_sync.py` 的 `_EXCHANGES = ["SH", "SZ", "BJ"]`，只处理 A 股交易所指数/ETF；`sync_and_persist_index_daily` 走 TickFlow/CN 自定义 provider；没有 HSI/HSCEI 的 service 或 API。唯一现成抓取方式是 `ak.stock_hk_index_daily_sina(symbol="HSI"/"HSCEI")` 的 research probe。
- 需要刷新到至少 `2026-12-02`（最好 `2026-12-04`），并验证 11-04 之后值发生变化。当前 v3/v4 的 `hsi_mom_20d`/`hsciei_mom_20d` 在 11-05..12-02 是常数，说明 `join_asof(..., strategy="backward")` 无 freshness cap；重建时必须增加“HK cache 最新日期不得落后日历超过 N 天”的硬门禁，否则 `hsi_rel` 会伪补齐。
- 该字段评为 **部分可行**；若刷新成功则为 **可**，否则应保持 null，不能接受陈旧 carry-forward。

## 4. 标准补齐步骤

### 4.1 当前树没有现成的月度 scan 生成入口

历史 scan 脚本都在 `0d83fd6c research: prune unreferenced runners and formalize retained evidence` 中被删除，当前 tree 只剩 probe 脚本：

| 需要的 scan | 历史脚本 / 恢复提交 | 当前 tree 的 probe 能做什么 |
| --- | --- | --- |
| `r194_ah_premium_scan.json` | `e0407aad:scripts/backtest_r194_ah_premium_scan.py` | `probe_r194_ah.py` 只建 `pairs.json` + 抽样；`fetch_r194_ah.py` 只抓 H 股历史 |
| `r196_margin_safety_scan.json` | `371374a3:scripts/backtest_r196_margin_safety_scan.py` | `probe_r196_margin_safety.py` 只读缺失的 R178 cache |
| `r197_breadth_scan.json` | `b46dbc05:scripts/backtest_r197_breadth_scan.py` | `probe_r197_breadth.py` 只生成 `r197_breadth/daily.parquet` + probe JSON，且成员固定 r157/r78 |
| `r198_shibor_scan.json` | `a862106d:scripts/backtest_r198_shibor_scan.py` | `probe_r198_shibor.py` 只读 shibor + probe JSON |
| `r201_turnover_scan.json` | `4f664d98:scripts/backtest_r201_turnover_scan.py` | `probe_r201_turnover.py` 只生成 `r201_turnover/daily.parquet` + probe JSON，且成员固定 r157/r78 |
| `r167_target_price_scan.py`（scan 共用的 `_calendar` / `_month_ends`） | `48d4b4fb:scripts/backtest_r167_target_price_scan.py` | 当前 tree 已删除；可恢复，也可以用 `build_alt_factor_data._calendar()` 的同样逻辑替代 |

因此“直接运行现有 probe”不能完成修复；必须新增 R600 repair runner 或恢复上述历史脚本并做最小改造。恢复历史脚本时需要同时恢复 `backtest_r167_target_price_scan.py`，或将 `_calendar`/`_month_ends` 内联到新 runner。

### 4.2 本地 append-only 方案（breadth / turnover / shibor）

建议步骤：

1. 用 `kline_daily_enriched`（close / turnover_rate）和 `r157 + r387` 重建 `r197_breadth/daily.parquet`、`r201_turnover/daily.parquet` 到 `2026-10-30`（这两个目录当前缺失，可以在研究缓存层新建）；不改旧 `r78` 成员文件，也不覆盖任何已有 scan 证据。
2. 计算 2026-09-30、2026-10-30 两个月末的日频聚合值：
   - breadth: `nh_nl_diff`、`nh_nl_diff_20d`；
   - turnover: `turnover_20d`；
   - shibor: `shibor_3m`、`shibor_3m_chg_20d`。
3. **保留现有 scan 的 102 条 records 原样**，只追加 2026-09-30 和 2026-10-30 两条；月度 expanding z 用“旧 records + 新两条”计算，不能从当前 K 线全历史重算所有旧 z。
4. 连续性 gate：新算的 2026-08-31 值必须与旧 scan 最后一条逐值一致（本次已对 turnover/breadth 验证；shibor 在 97 个可对齐月份上 max abs diff = 0）。
5. 对 `hs300_turnover_chg_20d` 和 `margin_safety_chg_20d` 这两个兄弟字段也按相同 append 逻辑维护；它们虽不在 R577A 8 字段中，但同一 scan 会一起扩展。
6. `r203` 的 ext2017 字段是独立问题：`r203_turnover_scan.json` 最后记录 `2026-10-16`，45-day cap 到 `2026-12-01`，因此 2026-12-02 仍会差 1 天；若要“12-02 全字段非空”，还需要重建 `r203_turnover/daily_turnover_2017_2026.parquet`（当前目录缺失），或至少把 2026-10-30 记录追加到 `r203` scan。该路径依赖 `scripts/fetch_r203_turnover_history.py`，而该脚本要求 `data/research/r201_turnover/daily.parquet`，目前同样缺失。

### 4.3 AH 外部重采方案

1. 在新的 repair cache 目录（例如 `data/research/r600_repair/r194_ah`）生成 `pairs.json`；成员来源用 `r157 + r387`，不要只用 `r78`。
2. 用 `scripts/fetch_r194_ah.py` 的 `stock_zh_ah_daily` 逐只抓取 H 股历史；输出 `h_history.parquet`；记录每只失败代码，不允许静默丢掉大量 pairs。
3. 用 `ak.currency_boc_safe()` 抓 `港元` 并生成 `hkd_cny.parquet`（`hkd_cny_100 / 100`）。
4. 恢复 `backtest_r194_ah_premium_scan.py`，把 `HOLDOUT_END` 改为 `2026-10-31`，在 `_ah_daily()` + `_monthly` 逻辑下生成 2026-09-30 / 2026-10-30 记录；先验证 2026-08-31 记录与旧 scan 一致，再追加。
5. 该步骤依赖外部网络和 AkShare 端点可用性；如果 `stock_zh_ah_spot_em` 或 `stock_zh_ah_daily` 只返回当前快照而不提供 2026-08..10 的日历史，则 AH 字段无法按旧口径 append，不能用少 pairs 的结果替代旧 2026-08-31 的 91 pairs 口径。

### 4.4 Margin 外部重采方案

1. 用 `10a97b07:scripts/backtest_r178_margin_leverage_scan.py` 中的 fetch block，或新增等价 fetch runner：`ak.stock_margin_account_info()` → rename `日期` / `平均维持担保比例` → `date` / `maintenance_ratio`。
2. 写到新的 `data/research/r600_repair/r178_margin_account/margin_account.parquet`；append-only 至少需要 `2026-08-01..2026-10-30`，用于计算 2026-09/10 的 `maintenance_ratio` 与 20 期差分，z 的历史基底直接取旧 `r196_margin_safety_scan` 的月度记录。
3. 恢复 `backtest_r196_margin_safety_scan.py`（`371374a3`），`HOLDOUT_END=2026-10-31`，验证 2026-08-31 的 `maintenance_ratio=282.218`、`margin_safety_z=1.0924175338107027`、`margin_safety_chg_20d=13.334100000000035` 后再追加 2026-09/10。
4. 不要用 `margin_sse.parquet` 代替；它没有 `maintenance_ratio`。

### 4.5 HSI/HSCEI 刷新方案

1. 新增/改造 fetch runner，强制调用 `ak.stock_hk_index_daily_sina(symbol="HSI")` 和 `symbol="HSCEI"`，写新的 `HSI.parquet`/`HSCEI.parquet`（或先备份旧 cache 后替换；研究修复不应直接覆盖被引用的旧 cache，建议新路径）。
2. 校验：日期范围至少到 `2026-12-02`；11-04 后值必须变化；不能出现长 gap；HSI/HSCEI 的收盘价与已有历史重叠段应逐值一致。
3. 在 builder 的 `_hk_risk_daily` 增加 freshness gate：如果 HSI/HSCEI cache 的 max date < `max(calendar) - 5` 个自然日，则 fail build；并检查 `hsi_mom_20d` / `hsciei_mom_20d` 在最后 10 个交易日不是常数。
4. 重新构建 `hsi_mom_20d`、`hsciei_mom_20d`、`hsi_rel_hs300_20d`；同时刷新任何读取 `load_market_series(data_dir)` 的 conditioner 路径（`backend/app/factor_research/extended_parameter_data.py` 也直接读 `r195_hk/HSI.parquet`、`HSCEI.parquet`）。

### 4.6 构建新版本

当前 `build_alt_factor_data.py` 的默认 `CONFIG_ID = "alt_hs300"`，`_write_partitions()`（L3338）在目标目录存在时直接 `shutil.rmtree(out_root)`，是全量 destructive rebuild。必须使用：

```bash
cd backend
uv run --frozen python ../scripts/build_alt_factor_data_versioned.py \
  --source-root .. \
  --config-id alt_hs300_v5_2026_12_06
```

前提是先给 builder 增加 scan 覆盖入口，例如 `SCAN_DIR` / `SCAN_OVERRIDES`，或使用只替换 `strategies/.../evidence` 的影子数据根；否则 versioned builder 仍会读取旧 scan，无法纳入新记录。

注意事项：

- 不得把 `config_id` 设为 `alt_hs300_v3_2026_12_02` 或 `alt_hs300_v4_2026_12_04`；v3/v4 是 R576/R578/R579/R588 等冻结证据的 hash-bound 数据集，原地重建会破坏历史证据。
- 不得直接运行 `build_alt_factor_data.py` 并让它写入 `data/ext_data/alt_hs300`；该目录是默认工作数据，不是本次新版本目标。
- `build_alt_factor_data_versioned.py` 会写 `.research_internal` 标记；新 config 也会被 `app.services.ext_data` 识别为 internal，符合现有版本化约定。
- 验收基线：`timeseries` 应有 2,162 个 `date=*`（排除 `2026-10-15`），范围 `2018-01-02..2026-12-02`，最后分区 459 rows，列数与当前 builder 一致（v4 为 112 列）；修复字段在 `2026-12-02` 非空，`hsi_mom_20d`/`hsciei_mom_20d` 在 11-04 后必须变化。

### 4.7 Loader 兼容性

`backend/app/factor_research/extended_parameter_data.py` 第 391 行硬编码：

```python
VERSIONED_FULL_EXT_DATASET = "alt_hs300_v3_2026_12_02"
```

v5 生成后不会自动被研究 loader 选中。若后续 R600 要使用 v5 做正式研究，需要显式修改这个常量或增加环境/配置覆盖，并补充针对新 `config_id` 的测试；不能在未验证的情况下静默切换。

## 5. 结论、阻塞与决策项

### 5.1 推荐决策

1. **先做本地 13 pair 的修复**：`hs300_turnover_z`（3）、`nh_nl_diff_20d` / `nh_nl_diff_z`（4）、`shibor_tightness_z`（6）。这些不依赖外部网络，且本次已验证 2026-08-31 的 splice 值完全一致。
2. **并行评估外部三项**：AH（17 pair）、margin（2 pair）、HSI/HSCEI（8 字段口径 1 pair；若含 hsi_mom/hsciei_mom 共 11 pair）。如果不能确认外部端点历史和稳定性，不要把对应字段标为“已修复”。
3. **无论外部结果如何，都不要用 v3/v4 原地重跑**；先生成 `alt_hs300_v5_2026_12_06`，保留 v3/v4 字节不变。
4. **R588 重跑需另做 membership 评估**：R588 自己在 known_limits 中说明，2026-11-05 之后使用 `current_members.json`（as_of 2026-12-04）作为成员来源，存在 lookahead；`r387` 只到 2026-11-20。修复宏观字段并不会消除 11-23..12-02 的 PIT 成员缺口，因此 R588 即使 33 个 data-gap pair 清零，也不能当成干净的 OOS。

### 5.2 阻塞清单

| 阻塞 | 影响字段 | 性质 |
| --- | --- | --- |
| `data/research/r194_ah` 全部缺失 | `ah_premium_z`, `ah_premium_chg_1m` | 外部重采；依赖 AkShare 端点与完整历史 |
| `data/research/r178_margin_account` 缺失 | `margin_safety_z` | 外部重采；接口历史长度未知 |
| `r195_hk` 只到 2026-11-04；`probe_r195_hk.py` 不刷新已有 cache | `hsi_rel_hs300_20d`, `hsi_mom_20d`, `hsciei_mom_20d` | 外部刷新 + freshness gate |
| `shibor.parquet` 只到 2026-11-13，直接 asof 无 cap | `shibor_3m`, `shibor_3m_chg_20d`（非 8 字段） | 外部刷新或 freshness gate |
| 本任务涉及的 5 个 scan 生成脚本已 prune；当前 probe 不生成 monthly scan | 全部 7 个 scan 字段 | 代码/脚本恢复 |
| builder 硬编码 scan 路径，无覆盖入口 | 全部 scan 字段 | 代码改动 |
| `kline_daily_enriched` 2026-12-02 当天 turnover_rate 188 null | `hs300_turnover_z` 若未来延伸到 12-02 之后 | 当前 10-30 scan 不受影响；后续月末需复核 |
| `r203` raw cache 与 `r201_turnover/daily.parquet` 缺失 | `hs300_turnover_z_ext2017`, `hs300_turnover_chg_20d_ext2017` | 非本任务 8 字段，但会导致 12-02 仍差 1 天 |

### 5.3 最终判断

- 8 个字段全部 **有修复路径**，但不是同一难度：
  - **可（本地）**：`hs300_turnover_z`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`shibor_tightness_z`。
  - **部分可行（外部）**：`ah_premium_z`、`ah_premium_chg_1m`、`margin_safety_z`。
  - **部分可行（外部 HK 刷新 + 防陈旧门禁）**：`hsi_rel_hs300_20d`；同源的 `hsi_mom_20d` / `hsciei_mom_20d` 也必须一起处理。
- **不能把“重跑 build_alt_factor_data.py”当成修复**：它不会刷新任何 scan 或港股 cache，只会把旧的 45-day cap 结果重新广播一遍；`hsi_rel` 还会因当前 HS300 指数已补到 12-04 而出现陈旧 HSI 的伪非空。
- **推荐的最小可行版本**：新 `config_id=alt_hs300_v5_2026_12_06`，本地 append-only 先覆盖 13 个 pair；外部 AH/margin/HSI 结果确认后再决定是否纳入同一 v5 或另起 v5a/v5b。

## 6. 只读复核记录

以下检查均为本次只读分析，不写任何文件、不改任何数据：

- `r577a_pair_level_gate_amendment_result.json`：`confirmed_finalists` 长度 73；按 `macro_id` 统计得到 `ah_premium_chg_1m=10`、`ah_premium_z=7`、`hs300_turnover_z=3`、`margin_safety_z=2`、`nh_nl_diff_20d=2`、`nh_nl_diff_z=2`、`shibor_tightness_z=6`（合计 32）；`hsi_rel_hs300_20d=1`。
- 五个 scan 文件：`r194`/`r196`/`r197`/`r198`/`r201` 各 102 条 records，最后一条均为 `2026-08-31`；`r203` 118 条，最后一条 `2026-10-16`。
- v3/v4 最后有效日：7 个字段 `2026-10-16`；`hsi_rel_hs300_20d` `2026-11-20`；`hsi_mom_20d`/`hsciei_mom_20d` 在 `2026-11-04` 后数值恒定。
- 用当前 `kline_daily_enriched` + `r157/r387` 对 `2026-08-31` 重算：`turnover_20d=0.8309179216784013`（旧值同）、`nh_nl_diff=0.03333333333333334`（旧值同）、`nh_nl_diff_20d=-0.014999999999999975`（旧值 `-0.015000000000000003`，差 2.8e-17）。
- 全历史重算差异（仅说明为什么不能全量重写旧 records）：`turnover_20d` 最大绝对差 `0.1005`、平均 `0.0245`（102 个共同月份）；`nh_nl_diff` 最大绝对差 `0.1167`、平均 `0.0209`；`nh_nl_diff_20d` 最大绝对差 `0.0546`。
- shibor：97 个可对齐旧月份 `shibor_3m` / `shibor_tightness_z` / `shibor_3m_chg_20d` 的 max abs diff 均为 `0`。
- `r387` vs `r78`：共同 1,399 sessions，双向 anti-join 均为 0，每 session 计数一致；`r387` 多 26 个 session（至 2026-11-20）。
- `data/kline_daily_enriched`：2,163 partitions，最后 `2026-12-02`；`data/kline_index_daily` 的 `000300.SH` 2,164 rows，最后 `2026-12-04`。
