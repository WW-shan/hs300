# R575 未测扩展因子增量筛选

> 这是项目数据上的统计筛选，不是组合收益或交易结论。finalist 只代表可以进入下一轮正式加一测试。
> 80 个未测因子的完整分类：33 个股票横截面因子在本轮评估，42 个市场级因子推迟到 R576，5 个竞价因子等待 40 日审计窗口。

## 基线

- stable7：`amount_level`, `bollinger_width`, `dividend_yield_quantile`, `fund_holding_ratio_absolute`, `max_return`, `turnover_level`, `vol_of_vol`
- 基线覆盖行：382,526
- 最终结论：`rejected`

## 候选结果

| 候选 | 覆盖 | valid dates | train IC | validation IC | recent IC | 增量 IC | 增量 p | q | stable7 相关 | 筛选 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `ext_alt_hs300_capex_intensity_low` | 100.00% | 1414 | 0.014282 | 0.01134 | -0.005136 | -0.002913 | 0.37655283 | 0.64975768 | 0.11892 | reject |
| `ext_alt_hs300_cash_flow_stability_4q_low` | 80.68% | 1093 | 0.030432 | -0.010474 | 0.040777 | 0.001041 | 0.71313071 | 0.85575685 | 0.187985 | reject |
| `ext_alt_hs300_cash_to_assets` | 95.27% | 1334 | -0.022186 | 0.008193 | -0.027878 | -0.003284 | 0.47990177 | 0.71985266 | 0.292237 | reject |
| `ext_alt_hs300_cs_spread_60d` | 100.00% | 1414 | 0.063763 | 0.011462 | 0.047971 | 0.002549 | 0.25192294 | 0.58136063 | 0.643922 | reject |
| `ext_alt_hs300_equity_supply_ratio_180d_low` | 100.00% | 1414 | 0.005885 | -0.006658 | 0.005701 | -0.001698 | 0.20229337 | 0.55170919 | 0.10253 | reject |
| `ext_alt_hs300_express_surprise_60d` | 100.00% | 1414 | 0.00646 | -0.018771 | 0.015631 | 0.000214 | 0.83852294 | 0.94116 | 0.063982 | reject |
| `ext_alt_hs300_forecast_surprise_60d` | 100.00% | 1414 | -0.01647 | 0.042688 | -0.00975 | -0.004599 | 0.03029063 | 0.18174378 | 0.173488 | reject |
| `ext_alt_hs300_goodwill_ratio_low` | 71.96% | 1414 | 0.014718 | -0.003235 | 0.016399 | -0.006176 | 0.01338367 | 0.10037752 | 0.2289 | reject |
| `ext_alt_hs300_gross_margin_stability_4q_low` | 66.25% | 1093 | -6.5e-05 | 0.014491 | 0.013105 | -0.002538 | 0.38985461 | 0.64975768 | 0.059226 | reject |
| `ext_alt_hs300_gross_margin_yoy_improvement_q` | 66.25% | 1093 | -0.000684 | 0.022892 | -0.002122 | -0.003794 | 0.28160302 | 0.60343504 | 0.077832 | reject |
| `ext_alt_hs300_holder_net_buy_count_90d` | 100.00% | 1414 | -0.011532 | -0.0097 | 0.00425 | -0.002609 | 7.101e-05 | 0.0021303 | 0.054496 | reject |
| `ext_alt_hs300_holder_net_buy_ratio_90d` | 100.00% | 1414 | -0.007991 | -0.007942 | 0.006237 | -0.002103 | 0.00134352 | 0.0201528 | 0.056452 | reject |
| `ext_alt_hs300_idio_vol_20d_low` | 100.00% | 1414 | 0.065488 | 0.011476 | 0.056979 | 0.002194 | 0.33050603 | 0.64975768 | 0.711477 | reject |
| `ext_alt_hs300_idio_vol_60d_low` | 100.00% | 1414 | 0.068679 | 0.003321 | 0.058638 | 0.001644 | 0.367353 | 0.64975768 | 0.789957 | reject |
| `ext_alt_hs300_industry_mom_60d` | 100.00% | 1414 | -0.020722 | 0.014215 | 0.029678 | -0.008053 | 0.07993588 | 0.34258234 | 0.280329 | reject |
| `ext_alt_hs300_insider_buy_20d` | 3.66% | 1413 | None | None | None | None | None | None | None | reject |
| `ext_alt_hs300_insider_net_buy_20d` | 3.66% | 1413 | None | None | None | None | None | None | None | reject |
| `ext_alt_hs300_insider_sell_20d_low` | 3.66% | 1413 | None | None | None | None | None | None | None | reject |
| `ext_alt_hs300_intangible_ratio_low` | 99.42% | 1414 | 0.011602 | 0.014194 | 0.014514 | -0.006032 | 0.06316197 | 0.31580985 | 0.190451 | reject |
| `ext_alt_hs300_mainline_leader_flag` | 100.00% | 1414 | -0.00023 | -0.000617 | 0.00052 | -0.000402 | 0.59074414 | 0.8439202 | 0.048109 | reject |
| `ext_alt_hs300_mainline_strength` | 100.00% | 1414 | 0.015424 | 0.01044 | -0.010667 | 0.001227 | 0.68464562 | 0.85575685 | 0.061975 | reject |
| `ext_alt_hs300_mainline_top1_flag` | 100.00% | 1414 | 0.023528 | 0.019198 | 0.008235 | 0.001053 | 0.64989339 | 0.85575685 | 0.101804 | reject |
| `ext_alt_hs300_management_expense_ratio_4q_low` | 79.11% | 1093 | -0.023688 | -0.006422 | 0.002897 | -0.009356 | 0.00707345 | 0.0707345 | 0.153294 | reject |
| `ext_alt_hs300_margin_chg_1m_low` | 93.55% | 1316 | 0.020223 | 0.001684 | 0.013667 | -0.000134 | 0.96197385 | 0.96197385 | 0.132791 | reject |
| `ext_alt_hs300_net_financing_4q_low` | 80.40% | 1093 | 0.016844 | -0.020877 | 0.027811 | -0.000193 | 0.93088472 | 0.96197385 | 0.121104 | reject |
| `ext_alt_hs300_ocf_margin_4q` | 80.73% | 1093 | 0.022428 | -0.001384 | 0.047945 | -0.000859 | 0.70131383 | 0.85575685 | 0.150201 | reject |
| `ext_alt_hs300_pledge_ratio_chg_1m_low` | 22.08% | 570 | -0.002325 | 0.001436 | -0.030043 | -0.004394 | 0.1424636 | 0.5342385 | 0.087457 | reject |
| `ext_alt_hs300_rd_intensity` | 80.36% | 1414 | -0.011227 | 0.03145 | -0.015673 | 0.000633 | 0.92453187 | 0.96197385 | 0.344343 | reject |
| `ext_alt_hs300_sga_ratio_4q_industry_neutral` | 62.61% | 1093 | -0.0021 | 0.023756 | 0.02396 | -0.003671 | 0.18390704 | 0.55170919 | 0.057835 | reject |
| `ext_alt_hs300_sga_ratio_4q_low` | 64.54% | 1093 | 0.00563 | 0.031038 | 0.037402 | -0.005107 | 0.24010526 | 0.58136063 | 0.13324 | reject |
| `ext_alt_hs300_sga_ratio_4q_qoq_improvement` | 64.53% | 1093 | 0.006375 | 0.027195 | -0.00211 | -0.002062 | 0.42770417 | 0.67532237 | 0.10107 | reject |
| `ext_alt_hs300_sga_ratio_stability_4q_low` | 64.54% | 1093 | 0.017197 | 0.023245 | 0.031672 | -0.000714 | 0.847044 | 0.94116 | 0.140107 | reject |
| `ext_alt_hs300_vol_of_vol_20d_low` | 100.00% | 1414 | 0.048528 | -0.008673 | 0.053296 | -0.00257 | 0.18247821 | 0.55170919 | 0.680628 | reject |

## 入选与数据缺口

- finalists：无
- data gaps：ext_alt_hs300_goodwill_ratio_low, ext_alt_hs300_gross_margin_stability_4q_low, ext_alt_hs300_gross_margin_yoy_improvement_q, ext_alt_hs300_insider_buy_20d, ext_alt_hs300_insider_net_buy_20d, ext_alt_hs300_insider_sell_20d_low, ext_alt_hs300_pledge_ratio_chg_1m_low, ext_alt_hs300_sga_ratio_4q_industry_neutral, ext_alt_hs300_sga_ratio_4q_low, ext_alt_hs300_sga_ratio_4q_qoq_improvement, ext_alt_hs300_sga_ratio_stability_4q_low

## 推迟项

- 市场级因子（推迟到 R576）：42 个
- 竞价因子（等待 40 日审计）：5 个

## 边界

- Historical constituent and industry vintages are reconstructed project inputs, not provider publication snapshots.
- Extension fields are declared PIT, not independently byte-audited in this round.
- Catalog raw 5-day IC was visible before freeze; incremental, validation and recent results were not.
- Recent-year results are diagnostic only; finalist selection uses training and validation.
- A statistical incremental IC result is not a portfolio return, order instruction or production authorization.
- Market-level factors are deferred to R576; auction factors require the 40-day audit window.
- The research candidates remain draft definitions; no active version or leverage is produced.
