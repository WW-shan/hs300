# R659A 现金质量执行风险预算

> 研究类型：`diagnostic_simulation`；固定 R657A K7/w1.5 + cash-quality residual 0.25 评分，仅改变 `max_positions` 与 `industry_cap`。
> `active_version=null`，不生成订单、纸面目标或生产启用。
> 派生修正：本文件由原始 Markdown 与 result JSON 生成；仅把月度诊断表的 worst month 标签从 `None` 修正为 JSON 的 `period` 字段，原始文件与结果字节未改。原 Markdown SHA-256：`2ca574ed80a485f7625c6f521f044c5ae9a25b5fc428180e56e07dfd073bc8b8`。
> 机器可读修正记录见 `r659a_markdown_render_correction_2026-12-10.json`。

## 结论

- train 三折收益 Pareto 前沿：p10_c3, p10_c5, p15_c3, p15_c5；选中 `p15_c3`。
- validation 确认：`True`；selected 年化超额 -0.95%，base -4.90%，差 +3.95pp。
- 选中 full 2x：年化收益 20.32%，年化超额 20.02%，excess Sharpe 1.299，MDD -12.36%。
- full 2x 集中度：symbol top1 4.60%，top5 18.85%，HHI 0.0206；industry top1 28.08%，HHI 0.1356。
- 扩仓是否改善风险预算以完整风险画像为准；集中度、月度和回撤恢复只作诊断，不单独否决。

## 执行预算

| variant | max_positions | industry_cap | status |
|---|---:|---:|---|
| `p10_c3` | 10 | 3 | reuse |
| `p15_c3` | 15 | 3 | new |
| `p10_c5` | 10 | 5 | new |
| `p15_c5` | 15 | 5 | new |

其余执行参数冻结：`top_rank=20`、`max_hold_days=60`、`stop_loss=-0.12`、equal、`open_t+1`、无杠杆、`max_exposure=1.0`。

## train 三折选择

| variant | F1 excess | F2 excess | F3 excess | min excess Sharpe | total excess | Pareto | selected |
|---|---:|---:|---:|---:|---:|:---:|:---:|
| `p10_c3` | 30.52% | 27.18% | 29.85% | 1.248 | 90.97% | Y | N |
| `p15_c3` | 29.42% | 24.01% | 30.74% | 1.360 | 86.06% | Y | Y |
| `p10_c5` | 27.98% | 24.82% | 29.98% | 1.250 | 85.02% | Y | N |
| `p15_c5` | 30.69% | 23.44% | 22.04% | 1.055 | 75.81% | Y | N |

## full 2x 风险收益

| variant | ann ret | ann excess | excess Sharpe | Sortino | Calmar | MDD | symbol top1 | top5 | HHI | industry top1 | industry HHI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `p10_c3` | 22.17% | 21.89% | 1.351 | 2.177 | 1.679 | -13.21% | 5.56% | 24.07% | 0.0281 | 26.12% | 0.1671 |
| `p15_c3` | 20.32% | 20.02% | 1.299 | 2.102 | 1.644 | -12.36% | 4.60% | 18.85% | 0.0206 | 28.08% | 0.1356 |
| `p10_c5` | 19.42% | 19.11% | 1.153 | 1.928 | 1.369 | -14.19% | 7.40% | 27.38% | 0.0325 | 32.73% | 0.2045 |
| `p15_c5` | 17.26% | 16.93% | 1.069 | 1.816 | 1.268 | -13.61% | 4.07% | 17.63% | 0.0207 | 34.22% | 0.1971 |

## full 成本压力

| variant | cost | ann ret | ann excess | excess Sharpe | MDD | Δ ann ret vs 2x | Δ ann excess vs 2x |
|---|---:|---:|---:|---:|---:|---:|---:|
| `p10_c3` | 2x | 22.17% | 21.89% | 1.351 | -13.21% | +0.00pp | +0.00pp |
| `p10_c3` | 3x | 21.35% | 21.06% | 1.304 | -13.49% | -0.82pp | -0.83pp |
| `p10_c3` | 5x | 19.76% | 19.46% | 1.211 | -14.14% | -2.41pp | -2.43pp |
| `p15_c3` | 2x | 20.32% | 20.02% | 1.299 | -12.36% | +0.00pp | +0.00pp |
| `p15_c3` | 3x | 19.53% | 19.22% | 1.250 | -12.74% | -0.79pp | -0.80pp |
| `p15_c3` | 5x | 17.99% | 17.66% | 1.153 | -13.35% | -2.33pp | -2.36pp |
| `p10_c5` | 2x | 19.42% | 19.11% | 1.153 | -14.19% | +0.00pp | +0.00pp |
| `p10_c5` | 3x | 18.65% | 18.33% | 1.109 | -14.56% | -0.77pp | -0.78pp |
| `p10_c5` | 5x | 17.05% | 16.71% | 1.015 | -15.47% | -2.37pp | -2.40pp |
| `p15_c5` | 2x | 17.26% | 16.93% | 1.069 | -13.61% | +0.00pp | +0.00pp |
| `p15_c5` | 3x | 16.48% | 16.14% | 1.021 | -13.98% | -0.78pp | -0.79pp |
| `p15_c5` | 5x | 14.97% | 14.61% | 0.926 | -14.88% | -2.30pp | -2.32pp |

## 分窗 2x 风险画像

| variant | window | ann ret | ann excess | excess Sharpe | MDD | symbol top1 | top5 | HHI | industry top1 | industry HHI |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `p10_c3` | full | 22.17% | 21.89% | 1.351 | -13.21% | 5.56% | 24.07% | 0.0281 | 26.12% | 0.1671 |
| `p10_c3` | train | 32.93% | 33.45% | 2.494 | -10.09% | 7.47% | 31.07% | 0.0364 | 25.27% | 0.1536 |
| `p10_c3` | validation | 18.19% | -4.90% | -0.763 | -6.89% | 20.42% | 63.27% | 0.1045 | 30.65% | 0.2318 |
| `p10_c3` | recent | 0.39% | 9.58% | 0.436 | -15.81% | 11.67% | 47.17% | 0.0696 | 56.20% | 0.3822 |
| `p15_c3` | full | 20.32% | 20.02% | 1.299 | -12.36% | 4.60% | 18.85% | 0.0206 | 28.08% | 0.1356 |
| `p15_c3` | train | 27.18% | 27.72% | 2.298 | -11.47% | 5.99% | 26.09% | 0.0294 | 22.87% | 0.1257 |
| `p15_c3` | validation | 22.34% | -0.95% | -0.528 | -4.78% | 11.63% | 43.02% | 0.0598 | 29.42% | 0.1794 |
| `p15_c3` | recent | 0.02% | 9.21% | 0.453 | -12.63% | 9.71% | 40.43% | 0.0532 | 35.89% | 0.2293 |
| `p10_c5` | full | 19.42% | 19.11% | 1.153 | -14.19% | 7.40% | 27.38% | 0.0325 | 32.73% | 0.2045 |
| `p10_c5` | train | 27.99% | 28.53% | 2.042 | -13.36% | 8.52% | 34.77% | 0.0417 | 27.15% | 0.1783 |
| `p10_c5` | validation | 18.29% | -4.80% | -0.743 | -7.38% | 20.34% | 59.39% | 0.0967 | 29.77% | 0.2003 |
| `p10_c5` | recent | 0.55% | 9.74% | 0.430 | -17.19% | 11.06% | 45.92% | 0.0681 | 56.27% | 0.4446 |
| `p15_c5` | full | 17.26% | 16.93% | 1.069 | -13.61% | 4.07% | 17.63% | 0.0207 | 34.22% | 0.1971 |
| `p15_c5` | train | 25.20% | 25.75% | 1.970 | -12.15% | 5.94% | 25.31% | 0.0293 | 32.58% | 0.1721 |
| `p15_c5` | validation | 17.48% | -5.57% | -0.907 | -5.75% | 12.42% | 43.32% | 0.0608 | 35.19% | 0.1919 |
| `p15_c5` | recent | -2.67% | 6.51% | 0.302 | -15.49% | 9.84% | 39.18% | 0.0535 | 35.66% | 0.2521 |

## 最大回撤与恢复

| variant | window | peak | trough | max DD | recovered | recovery date | trading days to recovery |
|---|---|---|---|---:|:---:|---|---:|
| `p10_c3` | full | 2025-11-13 | 2026-06-30 | -13.21% | N | None | None |
| `p10_c3` | train | 2023-05-08 | 2023-06-26 | -10.09% | Y | 2024-02-20 | 158 |
| `p10_c3` | validation | 2025-08-25 | 2025-10-13 | -6.89% | N | None | None |
| `p10_c3` | recent | 2025-11-12 | 2026-06-30 | -15.81% | N | None | None |
| `p15_c3` | full | 2025-11-13 | 2026-06-30 | -12.36% | Y | 2026-10-08 | 66 |
| `p15_c3` | train | 2023-05-08 | 2024-01-22 | -11.47% | Y | 2024-04-08 | 47 |
| `p15_c3` | validation | 2025-08-25 | 2025-09-04 | -4.78% | N | None | None |
| `p15_c3` | recent | 2025-11-12 | 2026-06-30 | -12.63% | N | None | None |
| `p10_c5` | full | 2025-08-25 | 2026-06-30 | -14.19% | N | None | None |
| `p10_c5` | train | 2023-05-08 | 2023-12-26 | -13.36% | Y | 2024-04-17 | 72 |
| `p10_c5` | validation | 2025-08-25 | 2025-09-23 | -7.38% | N | None | None |
| `p10_c5` | recent | 2025-11-12 | 2026-06-30 | -17.19% | N | None | None |
| `p15_c5` | full | 2025-08-25 | 2026-06-30 | -13.61% | N | None | None |
| `p15_c5` | train | 2023-07-31 | 2024-01-22 | -12.15% | Y | 2024-05-10 | 68 |
| `p15_c5` | validation | 2025-01-08 | 2025-04-07 | -5.75% | Y | 2025-05-13 | 23 |
| `p15_c5` | recent | 2025-11-12 | 2026-06-30 | -15.49% | N | None | None |

## 月度诊断

| variant | window | positive months | months | worst month | worst month return |
|---|---|---:|---:|---|---:|
| `p10_c3` | full | 32 | 55 | 2026-06 | -5.77% |
| `p10_c3` | train | 18 | 32 | 2024-08 | -4.31% |
| `p10_c3` | validation | 6 | 10 | 2025-09 | -4.84% |
| `p10_c3` | recent | 5 | 14 | 2026-06 | -6.90% |
| `p15_c3` | full | 35 | 55 | 2026-06 | -5.59% |
| `p15_c3` | train | 21 | 32 | 2023-08 | -4.39% |
| `p15_c3` | validation | 7 | 10 | 2025-09 | -2.19% |
| `p15_c3` | recent | 7 | 14 | 2026-01 | -4.17% |
| `p10_c5` | full | 33 | 55 | 2026-06 | -5.82% |
| `p10_c5` | train | 19 | 32 | 2024-08 | -5.54% |
| `p10_c5` | validation | 5 | 10 | 2025-09 | -5.13% |
| `p10_c5` | recent | 7 | 14 | 2026-06 | -7.40% |
| `p15_c5` | full | 33 | 55 | 2023-08 | -4.38% |
| `p15_c5` | train | 19 | 32 | 2023-08 | -4.38% |
| `p15_c5` | validation | 6 | 10 | 2025-09 | -3.32% |
| `p15_c5` | recent | 8 | 14 | 2026-01 | -5.04% |

## 证据与边界

- 发布证据：48 条 = 36 条新增正式 + 12 条 R657A/R652A slot E 复用；非证据 diagnostic 1 条、非证据 replay 12 条。
- p10/c3 replay 全匹配：`True`；curve SHA、stats、trade count 三项逐条核对。
- 标准验证：`complete`；参数路径/Pareto/bootstrap 图进入 attachments。
- 固定当前 283 只 HS300 成分池，`historical_pit_claim=false`，存在选池前视/幸存者偏差。
- 5x 只在 full 窗作为压力披露；train/validation/recent 为 2x/3x。
- 无前向 OOS；结论最多 `diagnostic_only`，不构成 active、订单、纸面目标或生产启用。

### 负知识

- monthly/concentration/bootstrap/correlation are diagnostic only and cannot veto.
- one non-evidence diagnostic run and twelve non-evidence base replays are excluded from the published 48 evidence records.
- 5x cost is available only for the full window in the frozen 12-run-per-variant budget.
- no forward OOS; active_version remains null.
- R659A does not modify research_ep_gated_v1@v2; a stable execution-budget increment would require a separate factor-set v3 preregistration.

- 生成时间：`2026-12-10T11:31:25+08:00`
