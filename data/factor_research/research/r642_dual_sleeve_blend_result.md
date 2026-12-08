# R642 双 sleeve 固定权重混合结果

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

## 选中 w 的 validation beta/alpha（NW20）

- beta：`-0.4484051911`，alpha 年化：`-0.04304716748`

## BH-FDR（3 点，train 2x 混合日超额 NW20）

- blend_w0.25：q=0.6176142662
- blend_w0.5：q=0.6176142662
- blend_w0.75：q=0.6176142662

## 已知限制

- R642 是诊断模拟：混合曲线由两条冻结 sleeve 曲线逐日收益线性混合得到，无独立回测 run，不产生新 run_id。
- manifest schema v1 不持久化逐日 equity_curve；18 条 sleeve 曲线由冻结 config + prepared matrix 在内存中确定性重建，并以冻结 curve_sha256 逐字节校验。
- 固定当前成分池有幸存者偏差；HS300 行业权重为成员等权代理。
- beta/alpha 与逐月对照均为历史条件描述，不构成因果或前向可交易证据。
- 成本已含在各 sleeve 曲线内；混合无额外交易成本、无杠杆。
