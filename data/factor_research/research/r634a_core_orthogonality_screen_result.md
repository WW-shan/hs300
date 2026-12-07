# R634A — 13 核心因子正交性与增量价值审计

> `research_type=statistical_screen`。本报告只做候选因子与 R578 13 核心因子的
> 横截面 rank 相关、控制核心 score 后的增量偏相关、年度符号与 BH-FDR 统计；
> 不构成组合收益、回撤、交易或生产结论。`active_version=null`。

## 1. 结论总览

- 结论：`admitted_for_research`
- 候选集：research_evidence 118 个 → 剔除核心/已确认增量后 106 个 → 剔除 market_level 23 个 → 合格 83 个 → 按 q 升序取前 60 个。
- `orthogonal_incremental`：1 个（`log_amount`）
- `redundant`：6 个
- `weak`：47 个
- `not_computable`：6 个
- BH-FDR 通过（train 单侧 p<=0.05 且 q<=0.20）：2 个（`amount_mean_20d`, `log_amount`）

> `orthogonal_incremental` 仅表示值得进入 R635 的组合扩展研究，不是策略、交易或生产准入。

## 2. 候选集冻结规则

- 来源：`library_manifest_2026-12-03_v2.json`，258 个因子；`library_state=research_evidence` 118 个。
- 剔除 13 核心：其中在 research_evidence 中的 10 个已剔除；不在 research_evidence 中的核心 3 个自然不在池内。
- 剔除已确认增量（incremental_status=statistical_pass）：11 个，其中非核心 2 个（amihud_20d, inventory_turnover_improvement_yoy）。
- 剔除 market_level：23 个（同一交易日横截面为常数，无法产生横截面 rank IC；按 R575 既有口径推迟到宏观状态研究）。
- 合格 83 个，按 `research.ic_q_value` 升序（null 视为 +inf，同值按 factor_id 升序）取前 60 个。
- 候选名单 SHA-256：`1bd0e9878bfb08bacec2819597c8037ece4c4b2c1cc6c295b15c7916041ca475`。

## 3. 数据与可复现绑定

- KLINE enriched 完整树：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`（2166 个分区）
- v3 ext 完整树：`735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f`（2163 个分区）
- 固定当前成分池：283 只；symbol hash `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`
- 池构造：`fixed_current_constituents`；historical_pit_claim=False；survivorship_bias=acknowledged
- 核心 13 因子定义指纹：`1a13caff6dbe5ec85f94d67328364d5b7a49ba7634bb4e05e25514fbe0a34e79`
- 计算方法代码指纹：`89ae522c09e0471ca1ccb10a2ff8e52049f018a003854d7ba866321d80152a49`
- catalog snapshot：`sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83`
- 非交易日残留分区（丢弃）：2026-10-15
- 全市场快照（保留并按固定池归一）：2026-10-16, 2026-10-19, 2026-10-20, 2026-10-21, 2026-10-22

| 窗口 | 开始 | 结束 | 交易日数 |
| --- | --- | --- | ---: |
| full | 2022-05-05 | 2026-11-05 | 1093 |
| train | 2022-05-05 | 2024-12-31 | 649 |
| validation | 2025-01-01 | 2025-10-13 | 186 |
| recent | 2025-10-14 | 2026-11-05 | 258 |

## 4. 统计方法

- 每因子每日横截面 Spearman rank IC（因子原始值排名 vs 5 日前瞻 close-to-close 收益排名），横截面至少 30 只。
- 增量 IC：每日把候选因子 rank 与 5 日前瞻收益 rank 分别对 R578 13 核心等权 `core_score` 的 rank 做带截距 OLS，取两个残差序列的 Pearson 相关（等价于偏相关公式）；方向调整后做 Newey-West HAC t，lag=20。
- 核心相关：train 窗逐日计算候选与 13 个核心因子的横截面 Spearman 相关，按核心因子取平均 signed corr，门槛使用 max over 13 of |mean signed corr|。
- 年度符号：2022–2026 各自然年方向调整后的增量偏相关均值符号；仅诊断，不参与分级。
- BH-FDR：对全部可计算候选的 train 方向调整单侧 NW(20) p 做 Benjamini-Hochberg，q<=0.20。

## 5. 四档处置总表

| 因子 | 处置 | max abs corr (核心) | 增量 IC train | 增量 IC validation | q | 年度符号 22/23/24/25/26 | 说明 |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| `ext_alt_hs300_block_premium_20d` | weak | 0.0486 (ext_alt_hs300_short_ratio_low) | 0.0021 | -0.0073 | 0.6460 | -/-/+/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_margin_chg_1m_low` | weak | 0.0979 (ext_alt_hs300_idio_vol_40d_low) | 0.0145 | -0.0010 | 0.2783 | +/+/+/-/+ | incremental gates failed: validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_fund_holding_ratio_chg_qoq_low` | not_computable | - | - | - | - | - | coverage_below_0.75:0.371107 |
| `ext_alt_hs300_ocf_margin_4q` | weak | 0.1723 (ext_alt_hs300_dividend_yield) | 0.0093 | -0.0025 | 0.4378 | -/+/+/+/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_holder_top10_free_float_share` | weak | 0.3835 (ext_alt_hs300_short_ratio_low) | 0.0077 | -0.0450 | 0.5091 | +/+/+/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_dividend_ttm_cash` | weak | 0.5593 (ext_alt_hs300_dividend_yield) | -0.0131 | -0.0025 | 0.9461 | -/-/-/+/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_cash_flow_stability_4q_low` | weak | 0.1671 (ext_alt_hs300_dividend_yield) | 0.0206 | -0.0019 | 0.2860 | +/+/+/+/+ | incremental gates failed: validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_beta_asymmetry_120d` | weak | 0.1111 (ext_alt_hs300_fund_holding_ratio_low) | -0.0164 | -0.0473 | 0.9461 | +/-/-/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_fund_holding_value_chg_qoq_low` | weak | 0.1700 (ext_alt_hs300_fund_holding_ratio_low) | -0.0035 | 0.0030 | 0.8634 | -/-/+/-/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ext_alt_hs300_price_delay_60d` | weak | 0.0855 (ext_alt_hs300_dividend_yield) | 0.0213 | -0.0217 | 0.3302 | +/+/+/-/+ | incremental gates failed: validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_repurchase_event_60d` | weak | 0.0653 (ext_alt_hs300_dividend_yield) | -0.0006 | 0.0063 | 0.7592 | -/+/-/+/+ | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ext_alt_hs300_stock_rel_industry_20d` | weak | 0.1021 (ext_alt_hs300_idio_vol_20d_low) | -0.0078 | -0.0203 | 0.8889 | -/-/-/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_risk_adjusted_momentum_60d` | weak | 0.2008 (ext_alt_hs300_idio_vol_20d_low) | -0.0096 | -0.0234 | 0.8635 | -/+/-/-/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_trend_efficiency_60d` | weak | 0.1863 (ext_alt_hs300_idio_vol_20d_low) | -0.0095 | -0.0252 | 0.8635 | -/+/-/-/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_lhb_net_buy_ratio_20d` | weak | 0.3743 (ext_alt_hs300_lhb_inst_net_buy_ratio_20d) | -0.0030 | -0.0041 | 0.8634 | +/-/+/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_industry_breadth_20d` | weak | 0.0313 (ext_alt_hs300_short_ratio_low) | -0.0082 | 0.0012 | 0.8889 | +/-/-/+/+ | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ext_alt_hs300_dividend_initiation_flag` | weak | 0.0749 (ext_alt_hs300_fund_holding_ratio_low) | 0.0034 | 0.0053 | 0.5091 | +/+/-/-/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ext_alt_hs300_market_down_beta_60d_low` | weak | 0.3094 (ext_alt_hs300_vol_of_vol_60d_low) | 0.0035 | -0.0230 | 0.6599 | -/+/+/-/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_fund_count_low` | redundant | 0.7048 (ext_alt_hs300_fund_holding_ratio_low) | 0.0193 | -0.0130 | 0.3874 | +/+/-/-/- | max_core_abs_corr 0.704810 >= 0.60 (ext_alt_hs300_fund_holding_ratio_low) |
| `ext_alt_hs300_analyst_rating_change_20d` | weak | 0.0450 (ext_alt_hs300_cs_spread_60d) | 0.0091 | -0.0108 | 0.2860 | +/+/+/-/+ | incremental gates failed: validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_fund_count_chg_qoq_low` | weak | 0.1318 (ext_alt_hs300_fund_holding_ratio_low) | -0.0221 | 0.0256 | 0.9763 | -/-/-/+/+ | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ext_alt_hs300_dividend_growth_ttm` | weak | 0.2282 (ext_alt_hs300_fund_holding_ratio_low) | -0.0019 | 0.0179 | 0.8006 | -/-/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ext_alt_hs300_analyst_rating_score_20d` | weak | 0.1045 (ext_alt_hs300_fund_holding_ratio_low) | 0.0040 | -0.0063 | 0.5084 | -/-/+/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_hs300_stock_rel_industry_top3_flag` | weak | 0.1617 (ext_alt_hs300_lhb_event_count_20d_low) | -0.0006 | -0.0003 | 0.7592 | -/-/+/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_pledge_ratio_low` | not_computable | - | - | - | - | - | coverage_below_0.75:0.2393; valid_dates_below_500:483 |
| `ext_alt_hs300_industry_mom_20d` | weak | 0.0893 (ext_alt_hs300_idio_vol_20d_low) | -0.0266 | -0.0023 | 0.9763 | -/-/-/+/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_industry_rps_20d` | weak | 0.0893 (ext_alt_hs300_idio_vol_20d_low) | -0.0266 | -0.0023 | 0.9763 | -/-/-/+/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `ext_alt_hs300_block_trade_ratio_20d_low` | weak | 0.0581 (ext_alt_hs300_holder_top10_share_chg_yoy) | 0.0078 | -0.0086 | 0.4747 | -/+/+/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `amount_mean_20d` | weak | 0.3634 (ext_alt_hs300_idio_vol_20d_low) | 0.0339 | -0.0145 | 0.0742 | +/+/+/-/- | incremental gates failed: validation_directional_mean_gt_0 |
| `amount_ratio_5d` | weak | 0.0533 (ext_alt_hs300_idio_vol_20d_low) | 0.0004 | -0.0203 | 0.7528 | -/+/-/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `amplitude` | redundant | 0.6162 (ext_alt_hs300_idio_vol_20d_low) | 0.0064 | 0.0127 | 0.4747 | +/+/+/+/+ | max_core_abs_corr 0.616221 >= 0.60 (ext_alt_hs300_idio_vol_20d_low) |
| `annual_vol_20d` | redundant | 0.9119 (ext_alt_hs300_idio_vol_20d_low) | -0.0004 | -0.0298 | 0.7592 | -/+/-/-/- | max_core_abs_corr 0.911914 >= 0.60 (ext_alt_hs300_idio_vol_20d_low) |
| `atr_pct` | redundant | 0.8969 (ext_alt_hs300_idio_vol_40d_low) | 0.0012 | -0.0042 | 0.7528 | -/+/+/-/- | max_core_abs_corr 0.896890 >= 0.60 (ext_alt_hs300_idio_vol_40d_low) |
| `boll_position` | weak | 0.0719 (ext_alt_hs300_idio_vol_20d_low) | 0.0107 | 0.0074 | 0.4995 | +/+/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `boll_width` | redundant | 0.6806 (ext_alt_hs300_idio_vol_20d_low) | -0.0118 | -0.0212 | 0.9461 | -/-/-/-/- | max_core_abs_corr 0.680600 >= 0.60 (ext_alt_hs300_idio_vol_20d_low) |
| `change_pct` | weak | 0.0403 (ext_alt_hs300_idio_vol_60d_low) | 0.0070 | 0.0185 | 0.4747 | +/-/+/+/+ | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `close_position` | weak | 0.0390 (ext_alt_hs300_short_ratio_low) | 0.0070 | 0.0156 | 0.4378 | +/+/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `distance_from_low_60d` | weak | 0.4706 (ext_alt_hs300_idio_vol_20d_low) | 0.0099 | 0.0120 | 0.4995 | +/+/-/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `distance_to_high_240d` | weak | 0.2636 (ext_alt_hs300_vol_of_vol_60d_low) | -0.0017 | -0.0232 | 0.7592 | -/+/+/-/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `downside_vol_20d` | redundant | 0.7514 (ext_alt_hs300_idio_vol_20d_low) | -0.0145 | -0.0320 | 0.9461 | -/+/-/-/- | max_core_abs_corr 0.751415 >= 0.60 (ext_alt_hs300_idio_vol_20d_low) |
| `ema10_bias` | weak | 0.0576 (ext_alt_hs300_fund_holding_ratio_low) | 0.0130 | 0.0218 | 0.4747 | +/+/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ema20_bias` | weak | 0.0926 (ext_alt_hs300_idio_vol_20d_low) | 0.0204 | 0.0175 | 0.3874 | +/+/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ext_alt_hs300_insider_buy_20d` | not_computable | - | - | - | - | - | coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic |
| `ext_alt_hs300_insider_net_buy_20d` | not_computable | - | - | - | - | - | coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic |
| `ext_alt_hs300_insider_sell_20d_low` | not_computable | - | - | - | - | - | coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic |
| `gap_return` | weak | 0.1028 (ext_alt_hs300_idio_vol_20d_low) | -0.0002 | 0.0016 | 0.7592 | +/+/-/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `intraday_ret_20d` | weak | 0.2367 (ext_alt_hs300_idio_vol_20d_low) | 0.0169 | 0.0118 | 0.4378 | +/+/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `intraday_return` | weak | 0.0237 (ext_alt_hs300_fund_holding_ratio_low) | 0.0059 | 0.0189 | 0.4747 | +/+/-/+/+ | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `inventory_growth_minus_cogs_growth` | not_computable | - | - | - | - | - | coverage_below_0.75:0.633902 |
| `inventory_turnover_ttm` | weak | 0.2769 (ext_alt_hs300_fund_holding_ratio_low) | 0.0130 | -0.0056 | 0.3874 | +/+/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `kdj_d` | weak | 0.0629 (ext_alt_hs300_fund_holding_ratio_low) | 0.0120 | -0.0105 | 0.4747 | +/+/-/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `kdj_j` | weak | 0.0371 (ext_alt_hs300_short_ratio_low) | 0.0007 | -0.0178 | 0.7528 | -/+/-/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `kdj_k` | weak | 0.0569 (ext_alt_hs300_fund_holding_ratio_low) | -0.0076 | -0.0009 | 0.8635 | -/-/-/-/+ | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `kdj_kd_diff` | weak | 0.0338 (ext_alt_hs300_idio_vol_20d_low) | 0.0093 | -0.0283 | 0.4747 | +/+/-/-/- | incremental gates failed: train_one_sided_p_le_0_05, validation_directional_mean_gt_0, bh_q_le_0_20 |
| `limit_up_count_20d` | weak | 0.5378 (ext_alt_hs300_lhb_event_count_20d_low) | 0.0032 | 0.0233 | 0.6136 | +/-/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `log_amount` | orthogonal_incremental | 0.3379 (ext_alt_hs300_fund_holding_ratio_low) | 0.0335 | 0.0002 | 0.0742 | +/+/+/+/+ | max_core_abs_corr < 0.60; train one-sided p <= 0.05; BH q <= 0.20; validation directional incremental IC > 0 |
| `log_float_mv` | weak | 0.3090 (ext_alt_hs300_cs_spread_60d) | 0.0255 | 0.0361 | 0.3302 | +/+/+/+/- | incremental gates failed: bh_q_le_0_20 |
| `ma10_bias` | weak | 0.0471 (ext_alt_hs300_fund_holding_ratio_low) | 0.0095 | 0.0250 | 0.4995 | +/-/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `ma20_bias` | weak | 0.0758 (ext_alt_hs300_idio_vol_20d_low) | 0.0192 | 0.0137 | 0.3874 | +/+/+/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |
| `macd_dea_pct` | weak | 0.1937 (ext_alt_hs300_idio_vol_20d_low) | 0.0247 | 0.0079 | 0.3874 | +/+/-/+/- | incremental gates failed: train_one_sided_p_le_0_05, bh_q_le_0_20 |

## 6. orthogonal_incremental 名单（R635 输入）

### `log_amount` — 成交额对数

- 定义：ln(成交额 + 1), 降低极端规模影响
- 方向：`none`；定向：train_sign（sign=-1）
- 最大核心相关：0.337914（`ext_alt_hs300_fund_holding_ratio_low`，mean signed=-0.337914）
- 增量 IC train：0.033526（NW t=2.943783，单侧 p=0.00162114，n=649）
- 增量 IC validation：0.000161（n=186）
- BH q：0.07422027
- 年度符号：+/+/+/+/+（5/5 年为正）
- scale_free=False，pit_status=not_applicable，future_data_status=clear

## 7. 冗余与不可计算清单

### 7.1 redundant（max|core corr|>=0.60）

- `amplitude`：max|corr|=0.616221，对应 `ext_alt_hs300_idio_vol_20d_low`
- `annual_vol_20d`：max|corr|=0.911914，对应 `ext_alt_hs300_idio_vol_20d_low`
- `atr_pct`：max|corr|=0.89689，对应 `ext_alt_hs300_idio_vol_40d_low`
- `boll_width`：max|corr|=0.6806，对应 `ext_alt_hs300_idio_vol_20d_low`
- `downside_vol_20d`：max|corr|=0.751415，对应 `ext_alt_hs300_idio_vol_20d_low`
- `ext_alt_hs300_fund_count_low`：max|corr|=0.70481，对应 `ext_alt_hs300_fund_holding_ratio_low`

### 7.2 not_computable

- `ext_alt_hs300_fund_holding_ratio_chg_qoq_low`：coverage_below_0.75:0.371107
- `ext_alt_hs300_insider_buy_20d`：coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic
- `ext_alt_hs300_insider_net_buy_20d`：coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic
- `ext_alt_hs300_insider_sell_20d_low`：coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic
- `ext_alt_hs300_pledge_ratio_low`：coverage_below_0.75:0.2393; valid_dates_below_500:483
- `inventory_growth_minus_cogs_growth`：coverage_below_0.75:0.633902

## 8. 前视与数据完整性

- 静态检查：PASS
- Prefix invariance（2024-06-28 / 2025-10-13）：PASS
- 扩展字段上游审计：PASS；R580-LA2 对 109 个扩展字段的前视审计只发现 m1_m2_scissors_chg_1m 一个前向差分缺陷；R634A 的扩展依赖不包含该字段。

## 9. 限制、负知识与未尽事项

- 通过四档门槛的因子仅为统计候选，不等于组合增量或可交易 alpha：log_amount
- log_amount 的 library 记录为 incremental_ic=-0.014705、incremental_q=0.01960876、incremental_status='statistical_rejected'；该旧口径未按 direction=none 的 train sign 定向。本报告按冻结协议定向为 sign=-1，方向调整后增量偏相关为正。
- 冗余（max|core corr|>=0.60）：amplitude, annual_vol_20d, atr_pct, boll_width, downside_vol_20d, ext_alt_hs300_fund_count_low
- 不可计算因子及原因：ext_alt_hs300_fund_holding_ratio_chg_qoq_low=coverage_below_0.75:0.371107; ext_alt_hs300_insider_buy_20d=coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic; ext_alt_hs300_insider_net_buy_20d=coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic; ext_alt_hs300_insider_sell_20d_low=coverage_below_0.75:0.039203; valid_dates_below_500:0; minimum_cross_section_below_30:0; no_raw_rank_ic; ext_alt_hs300_pledge_ratio_low=coverage_below_0.75:0.2393; valid_dates_below_500:483; inventory_growth_minus_cogs_growth=coverage_below_0.75:0.633902
- 23 个 market_level research_evidence 因子被结构性排除：ext_alt_hs300_ah_premium_z, ext_alt_hs300_bond_mom_20d, ext_alt_hs300_bond_tf_mom_20d, ext_alt_hs300_credit_spread_5y_low, ext_alt_hs300_equity_risk_premium, ext_alt_hs300_equity_risk_premium_chg3m, ext_alt_hs300_etf_share_chg_1m, ext_alt_hs300_hs300_turnover_gate_flag_ext2017, ext_alt_hs300_hs300_turnover_z, ext_alt_hs300_hs300_turnover_z_ext2017, ext_alt_hs300_hsciei_mom_20d, ext_alt_hs300_hsi_mom_20d, ext_alt_hs300_hsi_rel_hs300_20d, ext_alt_hs300_m1_m2_scissors, ext_alt_hs300_m2_yoy, ext_alt_hs300_margin_safety_z, ext_alt_hs300_market_skew_60d_low, ext_alt_hs300_nh_nl_diff_z, ext_alt_hs300_qvix_z_252, ext_alt_hs300_shibor_tightness_z, ext_alt_hs300_term_spread_10y_2y, ext_alt_hs300_top30_amount_share_z, ext_alt_hs300_turnover_hhi_z
- 超 cap 未评估的 23 个合格因子：macd_dif_pct, macd_hist, macd_hist_pct, max_ret_20d, momentum_10d, momentum_120d, obv_trend_20d, overnight_ret_20d, position_240d, receivable_growth_minus_revenue_growth, receivable_turnover_improvement_yoy, receivable_turnover_ttm, ret_skew_20d, rsi_14, turnover_mean_20d, turnover_rate, turnover_ratio_5d, turnover_std_20d, turnover_z_60d, up_days_20d, vol_price_corr_20d, vol_ratio_10d, vwap_bias

- 本报告是 statistical_screen，只做横截面 rank IC、偏相关与相关性统计，不是组合收益、回撤、执行或策略准入结论。
- 股票池为 2026-12-07 当前 300 成分中按 2022-01-05..2024-12-31 KLINE 覆盖 >=95% 选的 283 只固定池；universe_policy=fixed_current_constituents，survivorship_bias=acknowledged，historical_pit_claim=false。
- 增量控制变量仅是 R578 13 核心因子的等权 core_score；没有控制规模、行业、beta、估值等完整风险模型，不能把 residual IC 解释为因果 alpha。
- 候选集按预注册规则从 118 个 research_evidence 因子中剔除核心/已确认增量/市场级后，按 ic_q_value 升序取前 60；超出 cap 的 23 个合格因子未在本轮评估。
- market_level 因子在同一交易日横截面为常数，无法产生横截面 rank IC，按 R575 既有口径不进入候选池（23 个已冻结列出）。
- BH-FDR 只在可计算候选的 train 单侧 NW(20) p 上进行；无法计算的候选不进入检验族。
- 年化符号一致性只作为诊断字段，不是四档分级的门槛。
- 2022 和 2026 为不完整自然年；recent 段只作诊断，不参与定向或分级。
- log_amount 若进入 orthogonal_incremental，其 scale_free=false，R635 必须考虑规模/行业中性化与可交易性。
- 扩展字段为项目本地 v3 快照，历史值可能经过供应商回填；本报告只验证本地数据树哈希，不声称供应商 vintage。

## 10. 输出政策

- `active_version=null`；不生成订单、纸面目标或生产配置。
- 本文件与 result JSON、preregistration 均进入 ResearchLedger；组合验证属于 R635。
