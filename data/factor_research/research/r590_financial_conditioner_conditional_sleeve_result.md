# R590 财务 conditioner 条件化 sleeve

> research_type=`diagnostic_simulation`；仅诊断组合模拟，不是 project_formal 或交易建议。

## 结论

- 合同结论：`rejected`
- 研究 gate 语义：`rejected`
- admitted：0 / rejected：8（8 个 conditioner variants）

## 8 个 conditioner variant

| conditioner | train delta annual excess 2x | train p 2x | train q 2x | corr to stable7 | status |
| --- | ---: | ---: | ---: | ---: | --- |
| `gross_margin_latest` | -0.010190 | 0.6358301503 | 0.9286887908 | 0.757536 | reject |
| `net_margin_latest` | 0.031888 | 0.330915571 | 0.9286887908 | 0.815366 | reject |
| `roe_latest` | 0.008506 | 0.7999102884 | 0.9286887908 | 0.80872 | reject |
| `net_income_yoy_latest` | -0.016453 | 0.4722275197 | 0.9286887908 | 0.8215 | reject |
| `revenue_yoy_latest` | 0.002430 | 0.9286887908 | 0.9286887908 | 0.848757 | reject |
| `ocf_ni` | -0.012588 | 0.5535083458 | 0.9286887908 | 0.790353 | reject |
| `ocf_debt` | -0.000894 | 0.901517249 | 0.9286887908 | 0.801725 | reject |
| `operating_margin_ttm` | 0.005857 | 0.8728464959 | 0.9286887908 | 0.843701 | reject |

## 条件化权重

- 59 个 R589 pairs；8 个 conditioner；每 conditioner 的 pair 列表见 prereg `parameters.pairs`。
- stable7 = 0.80；conditioned sleeve = 0.20。
- 单 pair 基础权重 = 0.10；|ic_diff| 缩放 = 2.0；反向 clip 到 0。
- pair importance 在单一 conditioner 内等权；每个 symbol/date 对可用 pair 权重重归一化；缺失值不插补，回退 stable7。

## 边界

- R590 is a diagnostic custom simulation, not project-formal evidence.
- R589's 59 finalists are a frozen source; R590 does not modify R589 bytes.
- R584 and R586 already reject standalone financial turnover sleeves; R590 tests only conditional weighting of the R576 factor panel.
- The r526/R581 panel retains the documented survivorship limitation (median effective cross-section ~248/300).
- Train/validation/recent are separate portfolio restarts; validation/recent are reporting-only and not used for selection.
- Conditional weights use R589 direction-agnostic |ic_diff|; no post-run direction flipping or pair re-selection is allowed.
- No 5x warning run, GBM suite, parameter search, active version, order, paper target, or production enablement is produced.
- The conditional sleeve is not a new factor: it uses the 59 frozen R589 pair IC differences only.
- The conditioner state is a same-date cross-sectional median split and is not a time-series macro regime.
- The variant score renormalises available pair weights; missing financial/factor values fall back to stable7 rather than being imputed.

## 负知识

- R590 is a diagnostic simulation, not a project_formal backtest; no active version or execution output is approved.
- R584/R586 already rejected standalone financial sleeves; R590 tests only conditional weighting of the existing R576 factor panel.
- Variant statuses: gross_margin_latest=reject, net_margin_latest=reject, roe_latest=reject, net_income_yoy_latest=reject, revenue_yoy_latest=reject, ocf_ni=reject, ocf_debt=reject, operating_margin_ttm=reject
- Validation and recent windows are reporting-only and never select a variant.
- No 5x warning run, GBM suite, parameter search, or continuous full-period holdback is claimed.
