# R677–R677A 换手率 surprise 残差机制检验审计

## 范围与结论

R677 检验固定候选
`turnover_z_60d direction=low rank-core-residual weight=0.05` 是否能在
K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R677 首次 preflight 暴露
`prepare_candidate_bindings` 误从 R676 base 而不是私有 R675 runner 取函数的
adapter 错误；preflight 在任何正式 run 之前失败，attempt 保留。R677A 只修复该
adapter，重跑 preflight 并完成 12 条候选正式历史 run 和 12 条 R673 equal
control replay，发布 `diagnostic_only` 结果。

冻结后 R677A test 文件曾被并发修改一次，导致 `_verify_binding` 拒绝运行；该
attempt 保留为 `r677a_turnover_z_test_hash_attempt.json`，随后恢复预注册绑定的
test bytes，真实 preflight 通过后才执行正式 run。该 attempt 没有生成 result 或
formal manifest。

- result SHA-256：`eda383e28bf9d1e3044de4e1b510b70f867bed50bbbc61c9097f023a4b4912ff`
- preregistration SHA-256：`e59225166253fad1ba418d00e4581734dd5c0baa2bdbaf433faa2646206b6455`
- ledger：`lr_db5e7f8cb430bcf066dbe6e4`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 候选来源

R661A 将 `turnover_z_60d` 标为 `weak_diagnostic / candidate_cap_reached`，
`candidate_eligible=true`，没有 same-axis peer，也不是 state candidate。其
train/full/validation/recent K7-partial NW t 分别为
`1.110875 / 2.089234 / 1.205985 / 1.412696`，coverage `1.0`，baseline signed
mean corr `0.004793`。R677A 把它作为新的预先声明机制假设，不把 weak diagnostic
当作已验证 alpha。

residual 固定为每日 low percentile rank 对 `rank(core_score)` 带截距 OLS，再取
残差 high percentile；raw/residual 日均 rank 相关约 `0.981533`。与已测
`vol_trend_5_60` 的历史相关约 `0.663606`，因此 residual 不是独立确认样本。

## R677A 结果

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| turnover residual 0.05 | 20.8822% | 20.5864% | 1.3377 | 1.2798 | -13.6431% | 1.5306 |

train F1/F2/F3 2x candidate-minus-control：

- 平均增量年化超额：`-0.724817pp`
- 复合增量收益：`-2.98673826%`
- F1/F2/F3 增量年化超额：`+0.404944pp / -0.507159pp / -2.072236pp`
- F1/F2/F3 增量 Sharpe：`+0.1037 / -0.1265 / -1.8854`

两项收益资格均为负，`selected_variant=null`，validation 不进入确认。full 2x
相对控制年化收益增量 `-1.287827pp`、超额增量 `-1.300302pp`、MDD 加深
`0.435882pp`。validation 诊断候选绝对超额 `-4.092185%`，相对控制约
`+0.805147pp` 但仍为负；recent 候选超额约 `9.636347%`，相对控制约
`+0.060797pp`。二者均不得回选。

## 处置

- 停止 `turnover_z_60d` 同轴：不扩 raw、high、0.10、vol_trend blend、state gate、
  期限或权重网格。
- 不新增因子集版本；没有 winner，不写 active、订单或纸面目标。
- R676V5 作为 prior negative 保留；R677/R677A 的 preflight/test-hash attempts
  均保留为失败知识，不改变正式实验参数。
- 固定 283 当前成分池的幸存者/选择偏差继续披露；无网络、同步、向前采集、
  定时任务、订单、纸面目标或生产启用。
