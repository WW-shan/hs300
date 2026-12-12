# R673A v0.4.4 K7 score_weight 恢复诊断

- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。
- train winner：`None`；validation：`not_run`。
- 24 条新正式回测，不复用旧 runtime manifest；固定 283、截止 2026-11-05。
- score_weight 是高 score 保持满额、低 score 减仓的原生倾斜，不是杠杆。

| variant | full 2x 年化收益 | full 2x 年化超额 | Sharpe | excess Sharpe | MDD |
| --- | ---: | ---: | ---: | ---: | ---: |
| k7_equal_p10_c3_v044 | 0.2217 | 0.2189 | 1.4066 | 1.3508 | -0.1321 |
| k7_score_weight_p10_c3_v044 | 0.2215 | 0.2186 | 1.4079 | 1.3511 | -0.1316 |

## 限制
- R673A recovers 24 saved R673 formal manifests; it does not create a new independent sample.
- R673 original failed after all 24 saved formal runs but before publication due to a runner-local Sharpe convention check; R673A attempt 1 (runner import) and replay attempt 1 (dict-vs-config replay) are retained before publication.
- The fixed 283 current-symbol pool retains historical survivorship and selection bias.
- Replay is deterministic non-evidence reconstruction from the original manifest configs; no new run_id or formal manifest is created.
- No active version, orders, paper targets, production enablement, network collection or scheduled task is generated.
