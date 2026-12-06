# R597 R595 OOS 验证 pair 条件化 sleeve

> research_type=`diagnostic_simulation`；仅诊断组合模拟，不是 project_formal 或交易建议。

## 结论

- 合同结论：`rejected`
- 研究 gate 语义：`rejected`
- admitted：0 / rejected：2（2 个 conditioner variants）

## 2 个 conditioner variant

| conditioner | train delta annual excess 2x | train p 2x | train q 2x | corr to stable7 | status |
| --- | ---: | ---: | ---: | ---: | --- |
| `ocf_debt` | -0.007349 | 0.7401360276 | 0.7401360276 | 0.66843 | reject |
| `roe_latest` | 0.053139 | 0.1575216495 | 0.315043299 | 0.404608 | reject |

## 条件化权重

- 8 个 R595 OOS pairs；2 个 conditioner；每 conditioner 的 pair 列表见 prereg `parameters.pairs`。
- stable7 = 0.80；conditioned sleeve = 0.20。
- 单 pair 基础权重 = 0.10；|ic_diff| 缩放 = 2.0；反向 clip 到 0。
- pair importance 在单一 conditioner 内等权；每个 symbol/date 对可用 pair 权重重归一化；缺失值不插补，回退 stable7。

## 边界

- R597 is a diagnostic custom simulation, not project-formal evidence.
- R595's 8 OOS-validated finalists are a frozen source; R597 does not modify R589 bytes.
- R584 and R586 already reject standalone financial turnover sleeves; R597 tests only conditional weighting of the R576 factor panel.
- The r526/R581 panel retains the documented survivorship limitation (median effective cross-section ~248/300).
- Train/validation/recent are separate portfolio restarts; validation/recent are reporting-only and not used for selection.
- Conditional weights use R595 direction-agnostic |ic_diff|; no post-run direction flipping or pair re-selection is allowed.
- No 5x warning run, GBM suite, parameter search, active version, order, paper target, or production enablement is produced.
- The conditional sleeve is not a new factor: it uses the 8 frozen R595 OOS pair IC differences only.
- The conditioner state is a same-date cross-sectional median split and is not a time-series macro regime.
- The variant score renormalises available pair weights; missing financial/factor values fall back to stable7 rather than being imputed.

## 负知识

- R597 is a diagnostic simulation, not a project_formal backtest; no active version or execution output is approved.
- R584/R586 already rejected standalone financial sleeves; R597 tests only conditional weighting of the existing R576 factor panel.
- Variant statuses: ocf_debt=reject, roe_latest=reject
- Validation and recent windows are reporting-only and never select a variant.
- No 5x warning run, GBM suite, parameter search, or continuous full-period holdback is claimed.
