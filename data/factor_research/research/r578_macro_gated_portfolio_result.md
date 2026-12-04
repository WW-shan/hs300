# R578 宏观门控条件因子组合

> 研究类型：`project_formal`。
> 目标：目标 B（相对 HS300 超额），不是绝对收益。
> 无杠杆、最大敞口 100%、无订单、无 active version。

## 结论

- 结论：`admitted_for_research`
- 主变体：`conditional_equal`（宏观门控 + 等权仓位）
- 全样本 2x 年化超额：+12.23%
- 近期 2x 年化超额：+10.76%
- 验证期 2x 年化超额：-0.68%
- 超额 Sharpe（代理）：0.85
- 下行/上行捕获：-0.62 / 1.24

## 主变体 vs 静态等权对照

| 窗口 | 条件组合年化 | 静态对照年化 | 条件超额 | 静态超额 |
| --- | ---: | ---: | ---: | ---: |
| full | +12.62% | +8.38% | +64.97% | +39.25% |
| validation | +22.63% | +6.13% | -0.50% | -12.26% |
| recent | +1.61% | -1.58% | +11.03% | +7.75% |

## 门槛

- primary_core_excess: 通过
- primary_symmetric_capture_diagnostic: 通过
- full_excess_annual_min: 通过
- recent_excess_annual_positive: 通过
- excess_sharpe_min: 通过
- downside_capture_max: 通过
- upside_capture_min_defensive: 通过
- validation_excess_noise_floor: 通过
- validation_beats_static_control: 通过
- full_beats_static_control: 通过
- recent_beats_static_control: 通过
- stress_3x_excess_annual_min: 通过
- formal_evidence_all_passed: 通过
- no_leverage_max_exposure: 通过

## 宏观门控

- 确认 pair：73
- 候选因子：13
- 宏观状态变量：18
- 平均活跃因子数：6.03

## 标准验证

- GBM 路径：100
- GBM 约束错误：[]
- 参数 MC：`not_applicable`（无参数搜索）

## 已知限制

- Pre-freeze engineering smoke tests observed aggregate full/validation/recent metrics for conditional vs static and equal vs vol-target sizing; no factor weights, pair set, thresholds, windows, or gates were changed afterward.
- R577A confirmed the pairs on the same historical sample; this is not independent out-of-sample evidence.
- Macro states are persistent by construction; the yearly capture proxy is not a daily tracking-error estimate.
- GBM validates risk mechanics only and cannot prove financial alpha.
- HS300 membership and industry history are reconstruction proxies, not strict PIT vintages.
- Equal sizing is the primary relative-return variant; the 14% vol target is a risk-managed secondary variant.
- No active version, orders, paper targets, or leverage are produced.
- 5x cost is warning-only; 2x is baseline and 3x is the stress gate.
