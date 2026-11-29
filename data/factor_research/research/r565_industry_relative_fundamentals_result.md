# R565 行业内相对价值 × 成长 × 质量

> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。
> 预注册前只做字段覆盖诊断，没有计算候选 IC；本轮是未污染协议确认。

## 事件与覆盖诊断

| 字段 | 非空覆盖 | 非零事件率 | 非零/非空 | 解释 |
| --- | ---: | ---: | ---: | --- |
| `pb_latest` | 95.27% | 100.00% | 100.00% | continuous_fundamental_score |
| `ocf_debt` | 80.73% | 100.00% | 100.00% | continuous_fundamental_score |
| `debt_ratio_latest` | 95.39% | 100.00% | 100.00% | continuous_fundamental_score |
| `revenue_yoy_latest` | 95.27% | 100.00% | 100.00% | continuous_fundamental_score |
| `net_income_yoy_latest` | 95.27% | 100.00% | 100.00% | continuous_fundamental_score |
| `gross_margin_latest` | 77.70% | 100.00% | 100.00% | continuous_fundamental_score |
| `roe_latest` | 95.27% | 100.00% | 100.00% | continuous_fundamental_score |
| `ocf_ni` | 76.10% | 100.00% | 100.00% | continuous_fundamental_score |

## 结果

| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cf_r565_debt_control` | 20d | 95.39% | 0.039773 | -0.00081 | 0.01735 | 0.014775 | -0.005285 | 0.34785099 | None | 0.32346 | reject |
| `cf_r565_debt_control` | 60d | 95.39% | 0.065413 | 0.008683 | 0.021866 | 0.00809 | -0.00796 | 0.27566224 | None | 0.322463 | reject |
| `cf_r565_gross_margin_control` | 20d | 77.70% | -0.017345 | -0.01584 | -0.006988 | 0.030652 | -0.008815 | 0.21322445 | None | 0.147805 | reject |
| `cf_r565_gross_margin_control` | 60d | 77.70% | -0.031381 | -0.038592 | 0.015942 | 0.059051 | -0.018455 | 0.13041388 | None | 0.146233 | reject |
| `cf_r565_industry_fundamental_additive` | 20d | 52.93% | 0.00738 | 0.016674 | 0.041675 | 0.024718 | -0.005213 | 0.32027375 | 0.40390579 | 0.047779 | reject |
| `cf_r565_industry_fundamental_additive` | 60d | 52.93% | 0.009795 | 0.04615 | 0.078301 | 0.055414 | -0.009453 | 0.16130414 | 0.32260828 | 0.046221 | reject |
| `cf_r565_industry_growth` | 20d | 66.15% | -0.032495 | 0.043401 | 0.010418 | 0.046508 | -0.017168 | 0.00207217 | 0.01036085 | 0.158923 | reject |
| `cf_r565_industry_growth` | 60d | 66.15% | -0.066533 | 0.078688 | 0.043849 | 0.081891 | -0.032544 | 0.00017612 | 0.0017612 | 0.157308 | reject |
| `cf_r565_industry_quality` | 20d | 68.10% | -0.003082 | 0.015792 | 0.018773 | 0.019776 | -0.005448 | 0.23535813 | 0.39226355 | 0.100805 | reject |
| `cf_r565_industry_quality` | 60d | 68.10% | -0.010844 | 0.032129 | 0.02954 | 0.034568 | -0.010765 | 0.09132282 | 0.22830705 | 0.099452 | reject |
| `cf_r565_industry_value` | 20d | 72.24% | 0.052581 | -0.018024 | 0.068115 | -0.020571 | 0.003926 | 0.32312463 | 0.40390579 | 0.189028 | reject |
| `cf_r565_industry_value` | 60d | 72.24% | 0.095051 | -0.024983 | 0.095465 | -0.028771 | 0.00961 | 0.05558008 | 0.18526693 | 0.190548 | reject |
| `cf_r565_industry_value_quality_interaction` | 20d | 68.10% | 0.026714 | -0.007114 | 0.060141 | 0.002275 | 7.1e-05 | 0.984295 | 0.98488942 | 0.056493 | reject |
| `cf_r565_industry_value_quality_interaction` | 60d | 68.10% | 0.045243 | -0.002966 | 0.099349 | 0.011606 | 9.5e-05 | 0.98488942 | 0.98488942 | 0.058114 | reject |
| `cf_r565_net_income_growth_control` | 20d | 95.27% | -0.050874 | 0.106178 | -0.009826 | 0.052898 | -0.023528 | 0.00214298 | None | 0.211981 | reject |
| `cf_r565_net_income_growth_control` | 60d | 95.27% | -0.091277 | 0.152481 | 0.035266 | 0.079441 | -0.042723 | 0.00085594 | None | 0.206449 | reject |
| `cf_r565_ocf_debt_control` | 20d | 80.73% | -0.015558 | 0.003364 | 0.032536 | 0.008374 | -0.003351 | 0.62953631 | None | 0.171004 | reject |
| `cf_r565_ocf_debt_control` | 60d | 80.73% | -0.033967 | 0.010332 | 0.052285 | 0.008371 | -0.010657 | 0.26581042 | None | 0.170133 | reject |
| `cf_r565_ocf_ni_control` | 20d | 76.10% | 0.05563 | -0.015013 | 0.054902 | -0.033232 | 0.006519 | 0.14331738 | None | 0.157391 | reject |
| `cf_r565_ocf_ni_control` | 60d | 76.10% | 0.096049 | 0.001962 | 0.076382 | -0.046074 | 0.009653 | 0.19863494 | None | 0.150326 | reject |
| `cf_r565_pb_control` | 20d | 95.27% | -0.08896 | 0.017724 | -0.094661 | 0.034728 | -0.018735 | 0.04392298 | None | 0.57862 | reject |
| `cf_r565_pb_control` | 60d | 95.27% | -0.157379 | -0.009503 | -0.111434 | 0.063491 | -0.038172 | 0.00071841 | None | 0.574764 | reject |
| `cf_r565_revenue_growth_control` | 20d | 95.27% | -0.065416 | 0.080339 | -0.016503 | 0.051282 | -0.024743 | 0.00021628 | None | 0.302756 | reject |
| `cf_r565_revenue_growth_control` | 60d | 95.27% | -0.122815 | 0.105289 | 0.027846 | 0.087052 | -0.045168 | 9.312e-05 | None | 0.297904 | reject |
| `cf_r565_roe_control` | 20d | 95.27% | -0.040955 | 0.03385 | 0.027841 | 0.060321 | -0.019161 | 0.02057278 | None | 0.133971 | reject |
| `cf_r565_roe_control` | 60d | 95.27% | -0.086391 | 0.065844 | 0.075327 | 0.096166 | -0.036183 | 0.00639149 | None | 0.129287 | reject |

## 入选与缺口

- finalists：无
- data gaps：['cf_r565_industry_value', 'cf_r565_industry_growth', 'cf_r565_industry_quality', 'cf_r565_industry_fundamental_additive', 'cf_r565_industry_value_quality_interaction', 'candidate factor coverage is below the 75% selection threshold']

## 负知识

- cf_r565_industry_fundamental_additive failed 60-day gates: coverage_ge_0_75, incremental_train_positive, fdr_q_le_0_20.
- cf_r565_industry_fundamental_additive failed its pre-registered 20-day confirmation: coverage_ge_0_75, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r565_industry_fundamental_additive failed its pre-registered construction dominance check.
- cf_r565_industry_growth failed 60-day gates: coverage_ge_0_75, train_ic_ge_0_005, incremental_train_positive.
- cf_r565_industry_growth failed its pre-registered 20-day confirmation: coverage_ge_0_75, train_ic_ge_0_005, incremental_train_positive.
- cf_r565_industry_quality failed 60-day gates: coverage_ge_0_75, train_ic_ge_0_005, incremental_train_positive, fdr_q_le_0_20.
- cf_r565_industry_quality failed its pre-registered 20-day confirmation: coverage_ge_0_75, train_ic_ge_0_005, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r565_industry_value failed 60-day gates: coverage_ge_0_75, validation_ic_positive.
- cf_r565_industry_value failed its pre-registered 20-day confirmation: coverage_ge_0_75, validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r565_industry_value_quality_interaction failed 60-day gates: coverage_ge_0_75, validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r565_industry_value_quality_interaction failed its pre-registered 20-day confirmation: coverage_ge_0_75, validation_ic_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20.
- cf_r565_industry_value_quality_interaction failed its pre-registered construction dominance check.

## 边界

- This is a statistical incremental screen, not a portfolio backtest or trading recommendation.
- Only field coverage was inspected before the protocol freeze; no candidate IC or return was used for design.
- The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.
- Financial fields use the project statutory-deadline fallback and T+1 publication gate; this proves timing, not alpha.
- Industry groups with fewer than five valid stocks remain null and are never backfilled from the full market.
- Recent values are diagnostic only; selection uses training and validation.
- Industry and size neutralization is a robustness disclosure and does not add a selection gate.
- The candidate definitions remain draft and no active version, orders or leverage are produced.
