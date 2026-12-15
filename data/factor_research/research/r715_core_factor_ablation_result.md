# R715 核心因子与现金质量成分剔除

固定 R714 当前对照，共 17 个固定变体和 204 条正式路径；不选择赢家。

|变体|全期2x年化差|全期2x超额差|回撤差|Sharpe差|
|---|---:|---:|---:|---:|
|drop__ext_alt_hs300_cs_spread_60d|-5.96%|-6.03%|+1.00%|-0.34|
|drop__ext_alt_hs300_dividend_yield|-4.44%|-4.49%|+1.72%|-0.27|
|drop__ext_alt_hs300_fund_holding_ratio_low|-2.99%|-3.02%|+0.46%|-0.17|
|drop__ext_alt_hs300_holder_top10_share_chg_qoq|-1.15%|-1.16%|-0.48%|-0.06|
|drop__ext_alt_hs300_holder_top10_share_chg_yoy|-1.81%|-1.82%|+4.12%|-0.09|
|drop__ext_alt_hs300_idio_vol_20d_low|-0.27%|-0.27%|+0.24%|-0.02|
|drop__ext_alt_hs300_idio_vol_40d_low|+1.56%|+1.57%|+0.36%|+0.07|
|drop__ext_alt_hs300_idio_vol_60d_low|-0.78%|-0.79%|-0.36%|-0.06|
|drop__ext_alt_hs300_lhb_event_count_20d_low|-1.87%|-1.89%|-0.81%|-0.11|
|drop__ext_alt_hs300_lhb_inst_net_buy_ratio_20d|-2.11%|-2.14%|-1.51%|-0.13|
|drop__ext_alt_hs300_short_ratio_low|-3.06%|-3.09%|-4.81%|-0.18|
|drop__ext_alt_hs300_vol_of_vol_20d_low|-1.28%|-1.30%|+1.54%|-0.09|
|drop__ext_alt_hs300_vol_of_vol_60d_low|-3.60%|-3.64%|+0.45%|-0.23|
|cash_quality_off|-2.56%|-2.59%|-0.84%|-0.12|
|ocf_ni_residual_w0p25|-0.46%|-0.47%|+0.00%|-0.02|
|accrual_low_residual_w0p25|-1.01%|-1.02%|+0.72%|-0.04|

## 限制

- 固定 R630 的 283 只股票，存在幸存者、重复选择和财务修订偏差；验证期已反复使用。
- 逐项剔除改变核心分母和现金质量对核心的残差，所得差值是该完整流程的边际结果，不能解释成孤立因子系数。
- 现金质量原始值为 ocf_ni 减 accrual；成分试验保持相同的 0.25 残差权重，不增加新权重网格。
- 只做本地历史诊断，不选择赢家、不自动调权、不修改观察版本、不激活组合。
