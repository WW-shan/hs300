# R681 净负债权益比同比改善反向机制检验审计

## 范围与结论

R681 检验固定候选 `net_debt_to_equity_improvement_yoy direction=low raw weight=0.05`
是否能在 K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R661A 将其标为
`state_candidate / not_validated`、`candidate_eligible=false`（同轴
`uf_merton_dd`）、`candidate_decision=null`，PIT 为 `verified`，future-data
`clear`。R681 是新的预先声明机制假设，direction=low 来自 train-only reversed
orientation（相对 declared_high），不继承、验证或晋升 R661A 的 posthoc state
标签；与 `uf_merton_dd` 同轴，不是独立确认样本。

- result SHA-256：`065aec2cffba78c5019bb55a4226d783ecf535842fe147aef3e0458cfc243970`
- preregistration SHA-256：`c5e1188c1ebc567d51c28cf7dcb92fe02ccc1b9c6101409529694929f40ea5bc`
- ledger：`lr_6b1842f19f598936edd2b4a8`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 覆盖率与 coverage-limited 披露

R681 是覆盖受限的财务因子诊断：

- 源因子 non-null coverage：full `0.926542`、train `0.876298`、
  validation `1.0`、recent `1.0`
- full/train 各有 `71` 个 `constant_or_single_dates`
- candidate-rank coverage：f1 `0.514485`、f2 `0.997692`、f3 `0.998889`、
  full `0.925972`、train `0.875339`、validation `1.0`、recent `1.0`
- `MIN_EVENT_SPARSE_WINDOW_COVERAGE=0.514485`，按实际最低 F1 覆盖显式披露
- 缺失、NaN、非有限值保持 null，不填零；F1 候选 run 与 control 的 trades/stats
  完全一致，说明该折的候选 rank 没有改变组合选择，是覆盖受限的直接诊断

## R681 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| net-debt improvement low raw 0.05 | 21.0973% | 20.8036% | 1.3424 | 1.3051 | -13.2648% | 1.5905 |

full 2x 候选相对控制年化收益增量 `-1.072735pp`、超额增量 `-1.083091pp`，
MDD 恶化 `0.057589pp`。train F1/F2/F3 2x：

- 平均增量年化超额：`-1.578246pp`
- 复合增量收益：`-6.151706%`
- F1/F2/F3 增量年化超额：`0.000000pp / -0.845216pp / -3.889521pp`
- F1/F2/F3 增量总收益：`0.0000% / -0.8000% / -3.6800%`
- F1 无增量交易，增量 Sharpe 为 unknown；F2/F3 增量 Sharpe 为
  `-0.2390 / -0.8586`；最差折 MDD `-13.5400%`

两项 train 收益资格均不成立，`selected_variant=null`，validation 不进入确认。
full 负增量、F2/F3 负增量与 F1 的零增量共同说明本轮没有可确认的收益增量；
单窗、单月、Sharpe、MDD 不作为否决理由。

## R570 旧负知识与处置

R570 `net_debt_to_equity_improvement` 的统计筛选结论为 `rejected`，但使用旧口径
（train 与 validation IC 同时为正、行业/规模中性化门禁），不是组合收益检验。
R681 只将它作为 prior negative knowledge并硬绑定 result/prereg/runner 哈希；它
不验证也不否证 R681。R681 无 winner，停止 net-debt-to-equity 同轴：不扩
residual/high/0.10/blend/state gate/horizon/weight 网格。

不新增因子集版本；没有 winner，不写 active、订单或纸面目标。固定 283 当前成分
池的幸存者/选择偏差继续披露；无网络、同步、向前采集、定时任务、订单、纸面目标
或生产启用。
