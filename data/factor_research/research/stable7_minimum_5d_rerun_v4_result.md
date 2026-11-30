# Stable7 五日标签最小复跑

> 这是统计 IC 筛选，不是组合收益、交易或生产启用结论。

## 冻结参数

- stable7：amount_level, bollinger_width, dividend_yield_quantile, fund_holding_ratio_absolute, max_return, turnover_level, vol_of_vol
- 对照：dividend_yield_absolute, atr_risk
- 标签：`forward_return_5d`，`label_end` 参与训练/验证切割
- 结论：`rejected`

## IC 与中性化

| 口径 | train IC | validation IC | recent IC | train NW p | train block CI low | q |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| stable7 raw | 0.07320968 | -0.03085665 | 0.06205176 | 0.0001160915 | 0.03374613 | 0.000232183 |
| stable7 size-neutral | 0.0726376 | -0.02811667 | 0.06229912 | 3.73688e-05 | 0.03601767 | 0.0001494752 |
| incremental vs control | 0.00549464 | -0.01562953 | -0.00079737 | 0.2481085904 | -0.00356907 | 0.2481085904 |

## 门禁

- coverage_ge_0_75: 通过
- valid_dates_ge_500: 通过
- raw_train_ic_ge_0_005: 通过
- raw_validation_ic_positive: 失败
- raw_train_nw_p_le_0_20: 通过
- size_neutral_train_ic_ge_0_005: 通过
- size_neutral_validation_ic_positive: 失败
- size_neutral_train_nw_p_le_0_20: 通过
- incremental_train_positive: 通过
- incremental_validation_nonnegative: 失败
- incremental_train_nw_p_le_0_20: 失败
- incremental_train_ci_low_positive: 失败
- global_fdr_q_le_0_20: 失败
- recent 仅诊断：True

## 全局 FDR

- trial family：`stable7_minimum_5d_rerun_v4`
- scope size：4
- scope sha256：`721c82b7908343ebe8359df5dfa12e56d1d8525b7c0a459e1117fd4a2c0c690c`
- 校正范围包含本 family 已登记和本次全部试验；recent 不参与选择。

## 边界

- 成分与行业为重建代理，不是严格 PIT；行业中性只作敏感性分析。
- 财务字段使用法定截止日 fallback + T+1，未取得首次披露和重述版本。
- 五日重叠标签不是可交易组合；等权均值仅作诊断基准。
- 标准 GBM 和参数 MC 显式标记为 not_applicable；若统计门禁通过，下一步才是独立正式组合研究。
- 无 active_version、订单、纸面目标或生产启用。
