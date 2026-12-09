# R657 K6 高收益 cash-quality 增量预注册计划

## 目标

在用户“高收益优先、允许风险提高但不接受无补偿风险”的口径下，验证 R652A 的高收益 cash-quality 0.25 候选能否与 R645 K6/w1.5 结合，并保留原始 K6 与 K7 作为严格对照。

## 输入证据

- R645 K6/w1.5：full 2x 年化收益 19.22%、超额 18.91%、MDD -19.90%、Sharpe 1.24。
- R652A slot E `cash_quality_residual_w0p25`：K7/w1.5 + cash residual 0.25，full 2x 年化 22.17%、超额 21.89%、MDD -13.21%、Sharpe 1.41、profit factor 2.61；validation 超额 -4.90%。
- R656A 已确认低成交额/Merton 状态化未提供增量，故 R657 不再扩状态网格。

## 四个固定候选

| id | 底座 | EP | cash-quality residual | 来源 |
|---|---|---|---|---|
| `base_k6` | K6/w1.5 | raw 1.5 | 0 | R645 复用 |
| `k6_cq_w0p10` | K6/w1.5 | raw 1.5 | 0.10 | 新 12 run |
| `k6_cq_w0p25` | K6/w1.5 | raw 1.5 | 0.25 | 新 12 run |
| `k7_cq_w0p25` | K7/w1.5 | raw 1.5 | 0.25 | R652A slot E 复用 |

预算：新跑 24 条，复用 24 条，总证据 48 条。

## 评分与执行

- cash-quality：逐日 rank(high) 对 `core_score/100` 带截距 OLS，残差逐日 rank percentile，复用 R652A `_residualize_rank_against_core`。
- EP：保持 raw 1.5；K6/K7 是冻结的策略层状态阈值，不写成静态因子权重。
- 执行：`top_rank=20`、`max_positions=10`、`industry_cap=3`、`hold=60`、`stop=-0.12`、equal、open_t+1、无杠杆、max exposure 1.0。
- 成本：2x/3x/5x；5x 只作压力披露。

## 选择与评价

1. 只使用 F1/F2/F3 的 2x 训练结果。
2. 先构造三折收益 Pareto 前沿，再在 Pareto 内按 max-min excess Sharpe、总超额、冻结顺序选择。
3. validation/recent/full 不参与选参；validation 只确认。
4. 完整报告年化收益、超额、Sharpe/Sortino、Calmar、MDD、盈亏比、profit factor、胜率、tracking error、上下行捕获及成本梯度。
5. 月度、bootstrap、time_concentrated、因子相关只作诊断，不作单指标否决。
6. 若 `k6_cq_w0p25` 成本后收益高于 base 但 MDD 加深，仍保留为高风险候选；只有收益不足以补偿风险时才降级，不能仅因 validation 为负删除。

## 复用与 fail-closed

- R645 K6 base 12 条与 R652A slot E 12 条必须已经发布且 sidecar、manifest hash、lookahead、execution timing 全部通过。
- 对两套复用曲线做确定性 replay，要求曲线 SHA、stats、trade_count 逐位一致；否则失败并换 R657A，不得把不匹配结果混用。
- 固定当前 283 只 HS300 成分，`historical_pit_claim=false`；幸存者偏差继续披露。
- `active_version=null`，无订单、无纸面目标、无生产启用。
- 不联网、不采集、不同步、不定时。

## 因子库登记

`research_ep_gated_v1@v2` 已登记 cash-quality 0.25 research-only watch 候选。R657 只有在新数据与风险画像完成后，才允许基于结果创建 v3；v1/v2 均不可改写，active_version 仍为 null。
