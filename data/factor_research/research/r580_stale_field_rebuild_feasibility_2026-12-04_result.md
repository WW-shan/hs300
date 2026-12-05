# R580-SF 停更字段重建可行性

> 只读可行性探针：不抓取外部数据、不写 `ext_data` 分区、不改冻结结果。
> 本文不声明任何可交易性、收益或生产可用。

## 1. 数据集与停更字段

- `data/ext_data/alt_hs300/timeseries`：2163 个分区、109 个字段、2018-01-02 → 2026-12-02。
- 在最后一个分区（2026-12-02）仍为空的字段：**26** 个。

| 字段 | 最后有效日 | 有效日数 | 每日最大行数 | 重建分类 |
| --- | --- | ---: | ---: | --- |
| `ah_premium_chg_1m` | 2026-10-16 | 2042 | 459 | `external_resample_required` |
| `ah_premium_z` | 2026-10-16 | 1829 | 459 | `external_resample_required` |
| `beta_asymmetry_120d` | 2026-11-20 | 2034 | 300 | `blocked_by_index_kline_lag` |
| `etf_share_chg_1m` | 2026-12-01 | 1412 | 459 | `external_resample_required` |
| `etf_share_chg_3m` | 2026-12-01 | 1374 | 459 | `external_resample_required` |
| `hs300_turnover_chg_20d` | 2026-10-16 | 2082 | 459 | `local_requires_hs300_cross_section` |
| `hs300_turnover_chg_20d_ext2017` | 2026-12-01 | 2162 | 459 | `extended_scan_frozen` |
| `hs300_turnover_z` | 2026-10-16 | 1887 | 459 | `local_requires_hs300_cross_section` |
| `hs300_turnover_z_ext2017` | 2026-12-01 | 2162 | 459 | `extended_scan_frozen` |
| `hsi_rel_hs300_20d` | 2026-11-20 | 2134 | 459 | `blocked_by_index_kline_lag` |
| `idio_vol_20d_low` | 2026-11-20 | 2134 | 300 | `blocked_by_index_kline_lag` |
| `idio_vol_40d_low` | 2026-11-20 | 2114 | 300 | `blocked_by_index_kline_lag` |
| `idio_vol_60d_low` | 2026-11-20 | 2094 | 300 | `blocked_by_index_kline_lag` |
| `if_net_short_chg_1m` | 2026-10-16 | 1365 | 459 | `external_resample_required` |
| `m1_m2_scissors_chg_1m` | 2026-11-13 | 2150 | 459 | `forward_difference_defect` |
| `margin_safety_chg_20d` | 2026-10-16 | 2082 | 459 | `external_resample_required` |
| `margin_safety_z` | 2026-10-16 | 2082 | 459 | `external_resample_required` |
| `market_down_beta_60d_low` | 2026-11-20 | 2094 | 300 | `blocked_by_index_kline_lag` |
| `market_skew_60d_low` | 2026-11-20 | 2094 | 459 | `blocked_by_index_kline_lag` |
| `nh_nl_diff_20d` | 2026-10-16 | 2060 | 459 | `local_requires_hs300_cross_section` |
| `nh_nl_diff_z` | 2026-10-16 | 1887 | 459 | `local_requires_hs300_cross_section` |
| `northbound_net_buy_20d` | 2024-08-16 | 1609 | 459 | `retired_source` |
| `price_delay_60d` | 2026-11-20 | 2093 | 300 | `blocked_by_index_kline_lag` |
| `shibor_tightness_z` | 2026-10-16 | 2082 | 459 | `local_requires_macro_input` |
| `top30_amount_share_z` | 2026-10-16 | 1887 | 459 | `local_requires_hs300_cross_section` |
| `turnover_hhi_z` | 2026-10-16 | 1887 | 459 | `local_requires_hs300_cross_section` |

## 2. 2026-10-16 悬崖：月度扫描冻结 + 45 天新鲜度

| 扫描证据 | 最后月度记录 | 期望新鲜度终点 | 是否全部吻合 | 覆盖字段 |
| --- | --- | --- | --- | --- |
| `r187_cffex_probe` | 2026-08-31 | 2026-10-16 | 是 | if_net_short_chg_1m |
| `r194_ah_premium_scan` | 2026-08-31 | 2026-10-16 | 是 | ah_premium_z, ah_premium_chg_1m |
| `r196_margin_safety_scan` | 2026-08-31 | 2026-10-16 | 是 | margin_safety_z, margin_safety_chg_20d |
| `r197_breadth_scan` | 2026-08-31 | 2026-10-16 | 是 | nh_nl_diff_z, nh_nl_diff_20d |
| `r198_shibor_scan` | 2026-08-31 | 2026-10-16 | 是 | shibor_tightness_z |
| `r199_concentration_scan` | 2026-08-31 | 2026-10-16 | 是 | turnover_hhi_z, top30_amount_share_z |
| `r201_turnover_scan` | 2026-08-31 | 2026-10-16 | 是 | hs300_turnover_z, hs300_turnover_chg_20d |
| `r203_turnover_scan` | 2026-10-16 | 2026-12-01 | 是 | hs300_turnover_z_ext2017, hs300_turnover_chg_20d_ext2017 |

**结论**：12 个字段停在 2026-10-16 不是成员名单问题、也不是 K 线污染问题；7 个扫描证据的 `monthly_records` 全部冻结在 2026-08-31，`effective_date = record + 1 day` 加 45 天新鲜度帽后恰好是 2026-10-16。

## 3. 指数 K 线滞后（8 个价格派生字段）

- `kline_daily_enriched` 末分区：2026-12-02（2163 个）。
- `kline_index_daily` 末分区：2026-11-20（2154 个）。
- 缺失分区：9 个 = 8 个真实交易日（2026-11-23, 2026-11-24, 2026-11-25, 2026-11-26, 2026-11-27, 2026-11-30, 2026-12-01, 2026-12-02）+ 隔离分区（2026-10-15）。
- 依赖指数序列的 8 个字段全部停在指数末分区，属**本地可修**（补 8 个交易日的指数 K 线后重跑构建器）。

## 4. `m1_m2_scissors_chg_1m` 不是停更，而是前视偏差

| 项 | 值 |
| --- | ---: |
| 可对齐行数 | 2150 |
| 等于「过去一个月差分」 | 98（0.0456） |
| 等于「未来一个月差分」 | 2150（1.0000） |
| 不等于正确过去差分 | 2052（0.9544） |

**机制**：`money_supply.parquet` 按**降序**存储（最新月份在前），而 `scripts/build_alt_factor_data.py` 在 `sort` 之前执行 `shift(1)`，于是 `chg` 取到的是**下一个月**而不是上一个月。这不是「停更」，而是「值本身带未来信息」。

**影响边界（实测）**：R578 的 18 个宏观变量使用 `m1_m2_scissors`（水平值，未受影响），不含 `_chg_1m`；R575 将该字段列入 `deferred_market_level` 未实际测试；R576 中该字段的全部 pair 均未过条件门。但 `data/strategies/ai/ai_hs300_macro_liquidity_quality.py` 把它当作硬性开仓过滤条件。

## 5. 成员口径差异量化（6 个 HS300 横截面字段）

- 共同日期：1088；窗口 2022-05-05 → 2026-11-05。
- 中位成员数：当前 300 名单 **296.0** vs r526 PIT **248.0**（中位差 56.0）。

| 指标 | Pearson | Spearman |
| --- | ---: | ---: |
| HS300 成交额 HHI | 0.9199 | 0.9281 |
| 前 30 成交额占比 | 0.9279 | 0.9225 |
| HHI 250 日 z-score | 0.9514 | 0.9459 |

- 250 日 z-score 符号不一致：**68 / 839**（8.10%）；中位绝对差 0.1424。
- 含义：用当前 300 名单回填历史 HS300 集中度，会保留约 92–95% 的排序相关性，但约 8% 的日期方向相反 —— 属于「可用但需标注偏差」，不是「完全等价」。

## 6. 外部依赖边界

- `shibor.parquet` 末值：2026-11-13。
- `money_supply.parquet` 最新月份：2026年10月份。
- `northbound.parquet` 末值：2026-10-16。
- 510300 ETF 份额快照末值：2026-10-16。

| 路径 | 是否存在 |
| --- | --- |
| `data/research/r194_ah` | 否 |
| `data/research/r178_margin_account` | 否 |

## 7. 与 R579B2 的关系

- R579B2 的 6 个 `member_list_dependent` 字段集合被本次重算确认，但机制被细化为「月度扫描冻结 + 45 天新鲜度」，而不是直接依赖成员名单。
- R579B2 把 8 个价格派生字段归入 `external_resample_required`；本次实测表明它们只被 `kline_index_daily` 滞后 8 个交易日阻塞，属本地可修。
- 本次新增一项 R579B2 未覆盖的缺陷：`m1_m2_scissors_chg_1m` 的月度差分取到了未来月份。

## 8. Gate

| 检查 | 结果 |
| --- | --- |
| `exact_26_stopped_fields` | PASS |
| `all_monthly_scan_files_present` | PASS |
| `freshness_arithmetic_matches_all_scan_fields` | PASS |
| `index_lag_quantified` | PASS |
| `index_lag_explains_all_8_price_fields` | PASS |
| `forward_difference_rate_is_one` | PASS |
| `backward_difference_rate_below_005` | PASS |
| `membership_caliber_dates_over_1000` | PASS |
| `absent_paths_confirmed_missing` | PASS |
| `all_26_graded` | PASS |
| `all_checks_pass` | PASS |

## 9. 已知限制

- 只读探针：未抓取任何外部数据，未写入任何 `ext_data` 分区，未修改任何冻结结果字节。
- 成员口径量化使用 r526 PIT 名单与当前 300 名单，两者都受 159/460 历史成分无干净 K 线的限制。
- 新鲜度算术基于 `scripts/build_alt_factor_data.py` 当前的实现，不是对上游发布制度的保证。
- 本证据不声明任何策略可交易、可上生产或收益为正。
