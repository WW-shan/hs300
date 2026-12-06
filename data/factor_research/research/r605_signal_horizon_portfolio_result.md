# R605 信号持有期（signal horizon）组合变体

> research_type=`diagnostic_simulation`；诊断组合模拟，不是 project_formal。
> h5_baseline = R578 原 score；h10/h20 = R603 finalist pair 重建 gating score。
> recent 仅作预注册稳健性 gate，不参与 pair 集选择或权重拟合。

## 结论

- 合同结论：`rejected`
- research gate：`rejected`
- passing variants：无
- admitted：0；rejected：2
- h10 pair：31；h20 pair：45

## 三 variant 窗口超额（2x，年化 relative HS300）

| variant | train excess | validation excess | recent excess | train delta vs h5 | train NW p | BH q | corr to h5 | gate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `h5_baseline` | +0.176500 | -0.006794 | +0.107578 | — | — | — | — | baseline |
| `h10_gated` | +0.212931 | -0.092787 | -0.033442 | +0.036431 | 0.1977372063 | 0.5932116189 | 0.92749995 | reject |
| `h20_gated` | +0.165454 | -0.148989 | +0.043419 | -0.011046 | 0.569475091 | 0.8542126365 | 0.87915208 | reject |

## Gate 明细

### `h10_gated`

- train_excess_hs300_delta_positive: 通过
- train_nw_p_le_0_20: 通过
- train_bh_fdr_q_le_0_20: 未过
- baseline_corr_le_0_95: 通过
- validation_excess_hs300_annual_gt_minus_0_05: 未过
- recent_excess_hs300_annual_positive: 未过
- max_exposure_le_1: 通过
- formal_evidence_all_passed: 通过

### `h20_gated`

- train_excess_hs300_delta_positive: 未过
- train_nw_p_le_0_20: 未过
- train_bh_fdr_q_le_0_20: 未过
- baseline_corr_le_0_95: 通过
- validation_excess_hs300_annual_gt_minus_0_05: 未过
- recent_excess_hs300_annual_positive: 通过
- max_exposure_le_1: 通过
- formal_evidence_all_passed: 通过

## Score 与 baseline 的差异

| variant | changed rows | changed ratio | mean abs diff | max abs diff | active count changed ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| `h10_gated` | 262046 / 338017 | 77.5245% | 5.11725266 | 56.55576572 | 77.1165% |
| `h20_gated` | 312599 / 338017 | 92.4803% | 6.8281255 | 86.58743656 | 82.7695% |

## Pair 集与 baseline 校验

- h5 baseline 重建 score max abs diff：0.0
- h5 baseline 与 R578 published coverage 一致：True
- h10 pair sha256：`3c1819555fe72320e500220c1a865f1bca8764cdd0476d9bd57095dc0351f280`
- h20 pair sha256：`2f9bb018119a878e9dfb30b6220f19a19babaedc916f841f68c019f4671431a0`

## 边界

- R605 是 diagnostic_simulation，不是 project_formal；不改变 R578 的 admitted_for_research 状态。
- R603 h10/h20 finalist 与 h5 的 73 对高度重叠（h10 31/31、h20 32/45），变体与 baseline 可能高度相关。
- BH 家族只有 3 个 p 值（baseline p=1，有效 2 个检验），q=p×3/rank 相对宽松但已预注册。
- recent 是非独立 OOS，只作为预注册稳健性 gate，不参与 pair 集合选择或权重拟合。
- null-as-zero 语义与 R578 一致；R599 已审计其与 null-aware 的差异。
- R603 finalist 在 v4 数据上验证，R605 组合面板使用 R578 的 v3 数据；这是跨数据集迁移假设。
- R581/R587C 价格面板仍保留 PIT 幸存者偏差限制。
- 不产生 active version、orders、paper target、leverage 或 production enablement。
- R578 baseline score is reproduced from R578.build_score_panel and checked against the published coverage profile; no published score vector is available in the R578 result JSON.
- The h10/h20 variants are not independent replications; they use the same R578 price/factor panel and overlapping forward-return labels.
- Recent is a pre-registered robustness gate only; it is not used to select pairs, weights, or execution parameters.
