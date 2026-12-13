# R683 应计项低向残差机制检验审计

## 范围与结论

R683 检验固定候选 `accrual direction=low rank-core-residual weight=0.05` 是否能在
K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R661A 将其标为
`state_candidate / not_validated`、`candidate_eligible=false`（同轴
`uf_cash_quality`）、`candidate_decision=null`，PIT `verified`、future-data
`clear`。R683 是新的预先声明机制假设，direction=low 为 declared_low，不继承、
验证或晋升 R661A 的 posthoc state 标签；与 `uf_cash_quality`/K7 cash-quality
同轴，不是独立确认样本。

- result SHA-256：`40f84164dc0d4b708d4b830688cb65cac98122c79111ad794e017a07bff3c133`
- preregistration SHA-256：`e08523ee28bcdae0bb3bd27addbea066da30493bd0566448f7785a1eeea5b757`
- ledger：`lr_ab61efa8939b0f6fe7c44ff4`
- train selection：`selected_variant=accrual_low_rank_core_residual_w0p05`，
  `selection_eligible=true`
- validation：`not_confirmed`（selected 绝对超额为负，相对控制为正）
- conclusion：`diagnostic_only`（research_only；不晋升 active）
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 覆盖率与 residual

- full research coverage：`1.000000`；所有窗口 candidate coverage 均为 `1.0`
- 缺失、NaN、非有限值保持 null，不填零
- raw/residual 日均 rank 相关：`0.996865`（n_dates=1093）
- residual 为每日 candidate low percentile rank 对 `rank(core_score)` 带截距 OLS，
  再取残差 high percentile；高相关说明残差化几乎保留原始 accrual 信息

## R683 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| accrual low residual 0.05 | 23.1970% | 22.9232% | 1.4579 | 1.4403 | -11.0904% | 2.0916 |

full 2x 候选相对控制年化收益增量 `+1.026895pp`、超额增量 `+1.036493pp`，
MDD 改善 `2.116769pp`，Sharpe 提升 `+0.0513`。train F1/F2/F3 2x：

- 平均增量年化超额：`+1.183373pp`
- 复合增量收益：`+4.311562%`
- F1/F2/F3 增量年化超额：`+0.894835pp / +0.327587pp / +2.327698pp`
- F1/F2/F3 增量总收益：`+0.53% / +0.31% / +2.20%`
- F1/F2/F3 增量 Sharpe：`+0.4521 / +0.1849 / +0.4533`
- 最差折 MDD：`-12.6600%`

因此两项 train 收益资格成立，R683 是 train winner。validation 只确认（gate 口径
`metrics.validation_confirmation`）：selected 绝对年化超额 `-4.278622%`（control
`-4.897440%`），selected-minus-control `+0.618818pp`；绝对超额仍为负，所以
`validation_status=not_confirmed`，不进入 `confirmed_positive`。若按
`metrics.risk_return.profiles.validation.2x` 的曲线精度复核，selected/control 为
`-4.273247% / -4.897331%`，差值为 `+0.624085pp`；两种口径方向一致，但不得把
profile 绝对值与 gate 相对值混用。recent 仅披露：候选绝对超额 `+7.105137%`，
低于 control `+9.575538%`，不参与选择或确认。

## 结果 JSON 文案缺陷（必须记录）

R683 result JSON 的 `negative_knowledge` 模板仍包含静态句
`No winner stops the accrual axis`，与本 result 的 `selection_eligible=true`、
`selected_variant=accrual_low_rank_core_residual_w0p05`、
`validation_status=not_confirmed` 相矛盾。这是 runner 静态文案模板的缺陷；冻结
result 的字节不重写，权威结论以 `gate_results` 和 `metrics.selection` 为准。
后续因子库登记必须读取 `selected_variant`/`validation_status`，不得把该句当作
R683 无 winner 的证据。已发布
`data/factor_research/research/r683_result_label_amendment_2026-12-13.json`
（ledger `lr_217edc866646071b44107f4e`），只澄清该文本，不重写 result 字节。

## 处置

- R683 为 train winner、full 收益/风险改善、validation not_confirmed 的 watch
  candidate；不宣称 confirmed positive，不写 active。
- 与 `uf_cash_quality`/K7 cash-quality 同轴，不能作为独立确认样本；raw/residual
  相关 `0.996865` 继续披露。
- 不扩 raw/high/0.10/blend/state gate/horizon/weight 网格；不新增 active、订单、
  纸面目标或生产启用；固定 283 当前成分池的幸存者/选择偏差仍存在。
