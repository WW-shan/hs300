# R642A 双 sleeve 固定权重混合结果（R642 披露修复延续）

- 结论：`rejected`
- 选中混合权重：`w=0.25`（blend_w0.25）
- 18 条 sleeve 曲线 curve_sha256 核对：`True`

## 14 条 gate

- `downside_capture_max`：-1.2191 — PASS by +2.2191
- `excess_sharpe_min`：+1.0869 — PASS by +0.6869
- `formal_evidence_all_passed`：true — PASS
- `full_beats_static_control`：+15.21% vs +14.93% (spread +0.28%) — PASS by +0.0028
- `full_excess_annual_min`：+15.21% — PASS by +0.0721
- `no_leverage_max_exposure`：1.0000 — PASS by +0.0000
- `primary_core_excess`：true — PASS
- `primary_symmetric_capture_diagnostic`：true — PASS
- `recent_beats_static_control`：+7.20% vs +7.21% (spread -0.00%) — FAIL by -0.0000
- `recent_excess_annual_positive`：+7.20% — PASS by +0.0720
- `stress_3x_excess_annual_min`：+14.46% — PASS by +0.0846
- `upside_capture_min_defensive`：+1.1818 — PASS by +1.1818
- `validation_beats_static_control`：-11.80% vs -14.35% (spread +2.55%) — PASS by +0.0255
- `validation_excess_noise_floor`：-11.80% — FAIL by -0.0980

## 各 w 窗口相对指标

| w | full 超额 | validation 超额 | recent 超额 | excess Sharpe |
|---|---|---|---|---|
| blend_w0.25 | +15.21% | -11.80% | +7.20% | 1.08686638 |
| blend_w0.5 | +15.21% | -9.53% | +7.14% | 1.08769076 |
| blend_w0.75 | +15.18% | -7.24% | +7.05% | 1.07253466 |

## 每 w 的 validation beta/alpha（NW20）

| w | beta_excess | beta_t | alpha_annualized | alpha_cumulative | alpha_t |
|---|---|---|---|---|---|
| blend_w0.25 | -0.4484051911 | -7.70641752 | -0.04304716748 | -0.031431265144 | -0.60685727 |
| blend_w0.5 | -0.4787153072 | -9.04664887 | -0.013328241414 | -0.009731731826 | -0.16824944 |
| blend_w0.75 | -0.5090254233 | -9.86884551 | 0.016390684652 | 0.011967801492 | 0.17708022 |

## 选中 w 的 validation 逐月超额对照

| 月份 | 混合超额 | static13 超额 | conditional 超额 | 混合-static |
|---|---|---|---|---|
| 2025-01 | +3.63% | +3.40% | +3.42% | +0.24% |
| 2025-02 | -3.37% | -3.01% | -4.45% | -0.36% |
| 2025-03 | +1.03% | +0.56% | +2.41% | +0.46% |
| 2025-04 | +0.22% | -0.80% | +3.33% | +1.02% |
| 2025-05 | +0.82% | +0.11% | +2.99% | +0.72% |
| 2025-06 | +1.00% | +1.23% | +0.30% | -0.23% |
| 2025-07 | -2.01% | -2.47% | -0.63% | +0.46% |
| 2025-08 | -6.18% | -6.11% | -6.42% | -0.07% |
| 2025-09 | -5.88% | -5.78% | -6.19% | -0.10% |
| 2025-10 | +0.70% | +0.82% | +0.33% | -0.12% |

## 2025-08/09 改善披露

- 2025-08：混合超额 -6.18%，static13 -6.11%，conditional -6.42%，混合-static -0.07%，混合-conditional +0.24%。
- 2025-09：混合超额 -5.88%，static13 -5.78%，conditional -6.19%，混合-static -0.10%，混合-conditional +0.32%。

## BH-FDR（3 点，train 2x 混合日超额 NW20）

- blend_w0.25：q=0.6176142662
- blend_w0.5：q=0.6176142662
- blend_w0.75：q=0.6176142662

## 已知限制

- R642A 是诊断模拟：混合曲线由两条冻结 sleeve 曲线逐日收益线性混合得到，无独立回测 run，不产生新 run_id。
- manifest schema v1 不持久化逐日 equity_curve；18 条 sleeve 曲线由冻结 config + prepared matrix 在内存中确定性重建，并以冻结 curve_sha256 逐字节校验。
- 固定当前成分池有幸存者偏差；HS300 行业权重为成员等权代理。
- beta/alpha 与逐月对照均为历史条件描述，不构成因果或前向可交易证据。
- 成本已含在各 sleeve 曲线内；混合无额外交易成本、无杠杆。
