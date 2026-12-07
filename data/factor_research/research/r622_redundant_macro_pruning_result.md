# R622 R578 冗余 macro 联合精简验证

> 研究类型：`diagnostic_simulation`；仅作历史非劣性诊断，不是 `project_formal`，不是准入。
> 4 个预注册 variant：full_baseline 73 pair / drop_margin_safety_z 71 / drop_cpi_yoy 72 / drop_both 70。
> 窗口：train / validation / recent；额外 2022H2 / 2023 / 2024 / 2025 / 2026YTD；PIT 截止 2026-11-05。
> 主成本 2x；3x 为全 4 variant 成本压力。44 run = 4×3×2 + 4×5。

## 结论

- 结论：`rejected`
- research gate：`rejected`
- 主假设：`drop_both` vs `full_baseline`
- full_baseline train / validation / recent 年化超额：+23.20% / -6.09% / +2.59%
- drop_both train / validation / recent 年化超额：+25.53% / -5.88% / +7.59%

## Baseline 一致性

- max |score diff| vs R578：0.000e+00
- max |core_score diff|：0.000e+00
- active_factor_count 全等：True
- R578 发布 coverage 全等：True
- R618 复现 max |Δ|：0.000e+00（阈值 1e-08）
- R619 子时段复现 max |Δ|：0.000e+00（阈值 1e-08）

## 4 variant：2x 年化超额与相对 baseline

| 变体 | pairs | train | Δtrain | validation | Δval | recent | Δrecent | train NW20 p | val NW20 p | recent NW20 p | corr(train) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `full_baseline` | 73 | +23.20% | +0.00% | -6.09% | +0.00% | +2.59% | +0.00% | n/a | n/a | n/a | 1.0000 |
| `drop_margin_safety_z` | 71 | +25.49% | +2.29% | -5.88% | +0.21% | +3.07% | +0.48% | 0.356 | 0.892 | 0.369 | 0.9896 |
| `drop_cpi_yoy` | 72 | +23.89% | +0.69% | -6.09% | +0.00% | +7.16% | +4.57% | 0.866 | 1.000 | 0.102 | 0.9590 |
| `drop_both` | 70 | +25.53% | +2.33% | -5.88% | +0.21% | +7.59% | +5.00% | 0.504 | 0.892 | 0.064 | 0.9767 |

## 防御性 beta（NW20 HAC OLS；日超额 ~ HS300 日收益）

| 变体 | train beta | val beta | recent beta | pooled beta | pooled p | 显著为负 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `full_baseline` | -0.2502 | -0.4997 | -0.8905 | -0.4406 | 0.000005 | True |
| `drop_margin_safety_z` | -0.2619 | -0.5175 | -0.8837 | -0.4485 | 0.000001 | True |
| `drop_cpi_yoy` | -0.2958 | -0.4997 | -0.9189 | -0.4762 | 0.000000 | True |
| `drop_both` | -0.2649 | -0.5175 | -0.9160 | -0.4585 | 0.000004 | True |

## 2x vs 3x 成本对比

| 变体 | train 2x | train 3x | Δtrain 3x vs base | val 2x | val 3x | recent 2x | recent 3x |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `full_baseline` | +23.20% | +22.44% | +0.00% | -6.09% | -6.91% | +2.59% | +2.01% |
| `drop_margin_safety_z` | +25.49% | +24.63% | +2.20% | -5.88% | -6.72% | +3.07% | +2.45% |
| `drop_cpi_yoy` | +23.89% | +23.07% | +0.63% | -6.09% | -6.91% | +7.16% | +6.51% |
| `drop_both` | +25.53% | +24.62% | +2.18% | -5.88% | -6.72% | +7.59% | +6.93% |

## 子时段（2x 年化超额）

| 变体 | 2022H2 | 2023 | 2024 | 2025 | 2026YTD | 正超额数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `full_baseline` | +19.51% | +31.09% | +37.96% | -6.43% | +9.68% | 4/5 |
| `drop_margin_safety_z` | +19.51% | +31.66% | +38.55% | -5.46% | +9.68% | 4/5 |
| `drop_cpi_yoy` | +19.96% | +31.09% | +38.29% | -6.43% | +12.53% | 4/5 |
| `drop_both` | +19.96% | +31.66% | +38.88% | -5.46% | +11.75% | 4/5 |

## 7 条非劣性 gate（drop_both vs full_baseline）

| gate | 结果 | 证据 |
| --- | --- | --- |
| `train_excess_delta_nonnegative` | 通过 | Δtrain=+2.33% |
| `validation_excess_non_inferior_0_5pp` | 通过 | Δval=+0.21%（边界 -0.5pp） |
| `recent_excess_non_inferior_0_5pp` | 通过 | Δrecent=+5.00%（边界 -0.5pp） |
| `three_window_nw20_p_all_gt_0_20` | 未通过 | p(train/val/recent)=0.5035/0.8921/0.0643 |
| `defensive_beta_significantly_negative` | 通过 | pooled beta=-0.4585, p=0.000004 |
| `stress_3x_train_excess_delta_nonnegative` | 通过 | Δtrain 3x=+2.18% |
| `subperiod_positive_count_ge_80pct_baseline` | 通过 | 4 vs 要求 ≥4（baseline 4/5） |

## 执行与完整性 gate

- `all_variants_present`：通过
- `main_runs_24_complete`：通过
- `subperiod_runs_20_complete`：通过
- `total_runs_44_complete`：通过
- `all_windows_complete`：通过
- `all_subperiods_complete`：通过
- `baseline_score_values_match_r578`：通过
- `baseline_published_coverage_match`：通过
- `r618_reproduction_pass`：通过
- `r619_subperiod_reproduction_pass`：通过
- `all_formal_evidence_pass`：通过
- `output_policy_safe`：通过

## 标准验证

- GBM：`not_applicable`（纯历史 PIT 冗余 macro 精简诊断，无合成行情主张）
- parameter MC：`not_applicable`（预注册固定 4 variant 精简验证，非参数搜索）

## 已知限制

- R622 是 diagnostic_simulation，仅验证历史冗余 macro 精简的非劣性，不是 project_formal，不是新 alpha 发现，不进入 admitted_for_research。
- 历史非劣性支持精简，但不得据此升级 active/生产，需独立 OOS。
- R578/R618/R619/R620/R621 均来自同一段历史样本；R622 的三窗口与子时段不是独立样本外验证，存在数据窥探与幸存者偏差。
- R622 保留 R578 的 null-as-zero 投票、完整 factor-pair 分母与 fallback 规则；不引入 R599 null-aware 修正，也不评价 73 对本身的统计显著性。
- R622 的防御性 beta 是 R620 风格 NW20 HAC OLS 日超额~HS300 日收益，按 train/validation/recent 拼接计算；窗口为独立回测，不是一条连续权益曲线，仅作近似复核。
- 子时段为独立重跑的切片，起始持仓与预热状态与连续全窗口不同，不能与连续切片收益直接混用。
- HS300 成分与行业历史是重建代理，不是严格交易所 vintage PIT；存在幸存者偏差与重建偏差。
- 仅报告 2x 主成本与 3x 压力；没有 5x、容量、冲击成本或流动性结论。
- 不执行 BH 多重比较准入：主假设只有 drop_both，family_size=1；两个单 macro 对照只用于 R618 复现。
- 无 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取；PIT 终点为 2026-11-05。

## 证据

- R578 result SHA-256：`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`
- R618 result SHA-256：`4b14e95e78a4493b9534e66ff0ce1a92f365dfbac341ea7d0f4f121c935e7596`
- R619 result SHA-256：`2c6ddb6ae86410bd51a33d4ca56be3a9099711205c4a459317ab0a5c3f416e99`
- 原始 73-pair hash：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`
