# R581 未测因子首轮筛查

> statistical_screen；不产生任何组合收益结论；`active_version=null`。

## 数据完整性

- 隔离清单（全部声明）：date=2026-10-15, date=2026-10-16, date=2026-10-19, date=2026-10-20, date=2026-10-21, date=2026-10-22
- 直接丢弃：date=2026-10-15（非交易日）
- 全市场快照按 r526 PIT 横截面归一：2026-10-16, 2026-10-19, 2026-10-20, 2026-10-21, 2026-10-22

## 19 个候选

| 因子 | 覆盖率 | 有效日期 | train IC | validation IC | recent IC | 增量Δ | 增量p | q | stable7 corr | 判定 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `change_pct` | 100.00% | 1414 | 0.002613 | 0.024563 | -0.003943 | -0.002228 | 0.43956409 | 0.59655127 | 0.250475 | reject |
| `ext_alt_hs300_dividend_ttm_cash` | 95.70% | 1414 | 0.000148 | 0.002972 | -0.020257 | -0.001477 | 0.71825051 | 0.86724504 | 0.121023 | reject |
| `ext_alt_hs300_fund_holding_value_chg_qoq_low` | 94.81% | 1327 | 0.002041 | 0.002176 | -0.00928 | -0.006448 | 0.06629688 | 0.41988024 | 0.224046 | reject |
| `ext_alt_hs300_holder_top10_free_float_share` | 100.00% | 1414 | 0.038497 | -0.036427 | 0.030294 | -0.001825 | 0.43671943 | 0.59655127 | 0.444891 | reject |
| `ext_alt_hs300_hs300_stock_rel_industry_top3_flag` | 100.00% | 1414 | 0.008527 | -0.003365 | 0.015992 | -0.000256 | 0.35273915 | 0.56338434 | 0.135016 | reject |
| `ext_alt_hs300_pledge_ratio_low` | 22.57% | 580 | 0.01837 | 0.041307 | 0.017098 | -0.000846 | 0.81976326 | 0.86724504 | 0.137835 | reject |
| `gap_return` | 100.00% | 1414 | 0.009076 | -0.005819 | 0.00617 | -0.003831 | 0.04654241 | 0.41988024 | 0.229185 | reject |
| `inventory_turnover_ttm` | 64.69% | 1093 | 0.031618 | -0.012196 | 0.028971 | 0.003593 | 0.2560203 | 0.56338434 | 0.271483 | reject |
| `kdj_d` | 100.00% | 1414 | 0.000798 | 0.014669 | -0.002245 | -0.008457 | 0.03075263 | 0.41988024 | 0.259927 | reject |
| `kdj_j` | 100.00% | 1414 | 0.010956 | -0.013152 | 0.003309 | -0.004065 | 0.31995752 | 0.56338434 | 0.239693 | reject |
| `kdj_k` | 100.00% | 1414 | 0.00567 | 0.003319 | 0.001047 | -0.00663 | 0.09278231 | 0.44071597 | 0.255983 | reject |
| `kdj_kd_diff` | 100.00% | 1414 | 0.012928 | -0.023307 | 0.004271 | -0.000696 | 0.86724504 | 0.86724504 | 0.217598 | reject |
| `log_amount` | 100.00% | 1414 | 0.048055 | -0.002712 | 0.037807 | -0.000719 | 0.82698557 | 0.86724504 | 0.585463 | reject |
| `macd_dea_pct` | 100.00% | 1414 | 0.033277 | 0.003977 | -0.006992 | 0.005963 | 0.2773902 | 0.56338434 | 0.275641 | reject |
| `macd_dif_pct` | 100.00% | 1414 | 0.029738 | 0.007541 | -0.006433 | 0.005174 | 0.340538 | 0.56338434 | 0.276104 | reject |
| `macd_hist` | 100.00% | 1414 | 0.002436 | -0.013988 | 0.008859 | -0.005077 | 0.23717231 | 0.56338434 | 0.268735 | reject |
| `macd_hist_pct` | 100.00% | 1414 | 0.002371 | -0.011086 | 0.00663 | -0.006346 | 0.13163443 | 0.50021083 | 0.269953 | reject |
| `receivable_turnover_ttm` | 71.41% | 1093 | 0.001391 | 0.01909 | -0.007111 | -0.000929 | 0.86213832 | 0.86724504 | 0.111047 | reject |
| `vwap_bias` | 100.00% | 1414 | 0.049185 | -0.002902 | 0.023672 | 0.002819 | 0.35582169 | 0.56338434 | 0.314868 | reject |

## 入选与缺口

- finalists：无
- rejected：19 个（已写入负知识）
- data gaps：ext_alt_hs300_pledge_ratio_low, inventory_turnover_ttm, receivable_turnover_ttm

## 边界

- Historical constituent and industry vintages are reconstructed project inputs, not provider publication snapshots.
- Survivorship: the r526 PIT cross-section reports a median of 248 of 300 names, and 637 of 1093 sessions fall below 250 names.
- Orientation for every candidate is fixed from the training window only; validation and recent windows are strictly out-of-sample.
- The five full-market snapshot dates are universe-normalised to the r526 PIT cross-section rather than deleted, because deleting real trading days would distort horizon=5 forward returns.
- Rolling indicator windows are computed on the 460 ever-member price panel before the daily membership join, so windows are not distorted by membership gaps.
- No portfolio path, transaction cost, or capacity claim is made; this is a statistical screen only.
- Extension fields are declared PIT, not independently byte-audited in this round.
