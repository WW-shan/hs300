# R671A2 20 日低偏度储备因子统计复核修正版

- 原 R671 结果保持 inconclusive；ledger `lr_48454e1e2fb840493918f49f`；本修正版只修窗口审计切片。
- 结论：`watch_only`；train-only 横截面统计，不是组合收益或生产证据。
- watch candidate：`True`；自动组合/自动 R672：false。
- 只测试 ret_skew_20d low/h=5；R249/R261/R663 的历史负知识保留。
- 不联网采集、不新增定时任务、不生成订单或 active。

| 口径 | 窗口 | directional IC | NW t | 有效日 |
| --- | --- | ---: | ---: | ---: |
| raw | full | 0.013245 | 2.138618 | 1088 |
| raw | train | 0.017406 | 2.592815 | 644 |
| raw | validation | 0.000784 | 0.033231 | 181 |
| raw | recent | 0.010739 | 0.971369 | 253 |
| partial | full | 0.011807 | 2.062957 | 1088 |
| partial | train | 0.011041 | 1.802051 | 644 |
| partial | validation | 0.008195 | 0.378553 | 181 |
| partial | recent | 0.017768 | 1.738016 | 253 |

## 处置与限制

- 原因：`[]`。
- watch 只授权另写固定小权重组合预注册，不自动决定 raw/residual 权重。
- R249 是 60 日非金融低偏度失败；R261 是质量+低 max_ret_20d 复合失败，不等同当前因子。
- R671 is statistical_screen only, not portfolio alpha, tradable execution, causal inference or production readiness.
- Fixed current 283-symbol pool has survivorship/selection bias; historical_pit_claim=false.
- R661A already computed K7-partial statistics; R671 is independent lineage/recompute, not a first-ever K7 control.
- R661A used per-date max(label_end) before purging; R671 correctly purges individual symbol labels first, so numerical equality is not required or claimed.
- R671A's label-end purge is intentionally narrower than R661A's historical whole-date rule; both statistical values and any differences are disclosed without requiring equality.
- R671A corrects only the audit of window starts on already end-purged daily frames; it retains R671's inconclusive result and does not alter any computed statistic or watch threshold.
- The two R661A prefix-invariance dates are sampled historical checks, not an all-date PIT proof; the fixed current pool retains survivorship bias.
- R249 is 60-day nonfinancial low-skew failure; R261 is quality plus low max_ret_20d composite failure; neither is an identical current 20-day K7 test.
- R663 exclusion and cf_tail_risk_low tested composite remain negative knowledge, not erased evidence.
- Only low/20d/h5 are tested; no high direction, window, weight, stop, holding-period or state grid.
- Close-to-close forward labels with purge are not T+1 executable returns; validation/recent/full do not select.
- Train NW t>=1 is a permissive watch precheck, not statistical or production proof; no automatic R672.
- No forward OOS, network collection, scheduled task, active version, order, paper target or production enablement.
- DeepSeek read-only reviews and primary-agent recomputation remain distinct; a missing review is not counted as passed.
