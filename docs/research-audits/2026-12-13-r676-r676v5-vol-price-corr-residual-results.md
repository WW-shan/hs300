# R676–R676V5 量价相关残差机制检验审计

## 范围与结论

R676 的正式目标是检验固定
`vol_price_corr_20d direction=low rank-core-residual weight=0.05` 是否能在
K7/R659A equal p10/c3 基线上提供成本后 train 收益增量。R676 原 runner 及
V2–V4 恢复层先后暴露并保留了四个 runtime/contract 适配错误，均未产生 result
或可晋升证据。最终 R676V5 成功完成 12 条候选正式历史 run 和 12 条 R673 equal
control replay，发布 `diagnostic_only` 结果。

- result SHA-256：`e39226ab2591f63b067115d16d04fd5b30810e9c7357e3ec51162d83f586973d`
- preregistration SHA-256：`dbc8c39b65f830f86b68ad8765336188171fb14ed68dc1bc52d47127dd017eb9`
- ledger：`lr_7b40e3f5916dda7189045808`
- conclusion：`diagnostic_only`；`selected_variant=null`；validation `not_run`
- 24 个唯一 run/manifest；12 条新正式候选 run，12 条非证据 control replay

## 失败与恢复链

| 版本 | 失败点 | 处理 |
| --- | --- | --- |
| R676 | private R675 runner 的 `_formal_run` 被替换成自调用 wrapper，RecursionError | attempt 保留；V2 用原始 R675 code 重新绑定非递归函数 |
| R676V2 | R676 `standard_analysis` 调用 R673 不存在的 `_cost_view` | attempt 保留；V3 把 `runtime_base._cost_view` 指向 R664 shared helper |
| R676V3 | prereg 文件名 `_preregistration_v3.json` 不满足发布合同的 `_preregistration.json` 后缀 | attempt 保留；V4 改用合法后缀 |
| R676V4 | 继承 R673 的 parameter artifact builder，生成已存在的 `r673_*` PNG，触发 partial publication | attempt 保留；V5 用 `r676_vol_price_corr_residual_v5` 前缀重新生成三张 PNG |

所有失败 attempt、冻结 preregistration 和 runner 均保留；V5 只在 runtime/contract
适配层修复，不重选因子、方向、残差模式、权重、窗口、成本、执行、选择、
validation/recent 策略或候选血缘。

## R676V5 结果

固定 K7/R659A equal p10/c3、top20、industry cap3、hold60、stop -0.12、
`open_t+1`、2x/3x/5x、固定 283 当前成分池。

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | 超额 Sharpe | MDD | Calmar |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R673 equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% | 1.6786 |
| Vol-price residual 0.05 | 18.0795% | 17.7547% | 1.1952 | 1.0947 | -17.5692% | 1.0290 |

train F1/F2/F3 2x candidate-minus-control：

- 平均增量年化超额：`-2.318157pp`
- 复合增量收益：`-8.7458704%`
- F1/F2/F3 增量年化超额：`-1.850377pp / -2.218165pp / -2.885929pp`
- F1/F2/F3 增量 Sharpe：`-0.6671 / -0.7081 / -0.9779`

两项收益资格均为负，`selected_variant=null`，validation 不进入确认。full 2x
相对控制年化收益增量 `-4.090591pp`、超额增量 `-4.132044pp`、MDD 加深
`4.362007pp`。残差与 raw rank 的日均相关约 `0.976621`，残差化没有形成独立
确认样本，且仍可能大量继承 raw 因子行为。

validation/recent 只作披露：validation 候选绝对超额为 `-4.043684%`，虽然相对
控制高约 `0.853647pp`，但绝对超额仍负；recent 候选超额约 `9.625174%`，相对
控制高约 `0.049636pp`。两者均不得回选。

## 处置

- 停止 `vol_price_corr_20d` residual 同轴：不扩 raw、high、0.10、blend、
  state gate、期限或权重网格。
- 不新增因子集版本；没有 winner，不写 active、订单或纸面目标。
- R661A 的 `state_candidate / not_validated` 仍是 posthoc 血缘；本轮不声称验证
  或晋升该 state 标签。
- 固定 283 当前成分池的幸存者/选择偏差继续披露；无网络采集、同步、向前采集、
  定时任务、订单、纸面目标或生产启用。
- 下一步转向 `net_debt_to_equity_improvement_yoy low raw 0.05` 或
  `ext_alt_hs300_cash_flow_stability_4q_low high residual 0.05` 的固定小权重
  组合检验；若涉及因子集，先处理 v5–v9 的 append-only ledger 历史缺口。
