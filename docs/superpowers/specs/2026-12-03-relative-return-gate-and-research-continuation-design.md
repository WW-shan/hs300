# 超额收益门禁改革与后续研究路线设计

> 状态：设计阶段，待确认。
> 研究类型：架构设计（非单一研究运行）。
> 目标：把研究目标从「绝对收益为正」切换为「相对 HS300 持续超额」，并重排因子研究优先级。
> 决策依据：用户已明确选择目标 B —— 相对超额（跑赢 HS300 指数或 HS300 等权基准）。

## 1. 问题定义

当前 51 个研究结果的分布：41 rejected / 5 watch_only / 3 diagnostic_only / 2 admitted_for_research。0 个 active 因子集、0 个订单、0 个纸面目标、0 个生产启用。

走到组合层面的三个候选，其实都产生了显著超额收益：

| 研究 | 结论 | 全样本超额(vs HS300) | 近一年超额 | 全样本超额(vs HS300等权) |
|---|---|---|---|---|
| R555B | rejected | +40.7% | +19.7% | -13.0% |
| R557C | rejected | +73.7% | +14.4% | +20.0% |
| R558 | watch_only | +72.0% | +13.5% | +18.3% |

但它们被拒绝或停在 watch 的原因是：

- 门禁要求 `full_annual_min=0.10`、`recent_return_positive`、`full_sharpe_min=0.9`；
- 在 HS300 近一年为 -9.4% 的环境下，即使超额收益 +13.5%，绝对收益也只有约 +4.2%，达不到 10% 年化门槛；
- 现有门禁全部为绝对收益指标，对目标 B 是误配的。

## 2. 门禁改革设计

### 2.1 两套门禁并存

在 `backend/app/factor_research/gate_policy.py` 中增加 `target_type` 字段（`absolute` | `excess`），默认 `absolute` 以保持向后兼容。

### 2.2 超额收益门禁定义

| 维度 | 绝对收益门禁（现有） | 超额收益门禁（新增） |
|---|---|---|
| 主结论 | `annual_return` ≥ 10% | `excess_hs300_annual` ≥ 8% |
| 最近期 | `recent_return` > 0 | `excess_hs300_recent` > 0 |
| 回撤控制 | `max_drawdown` > -20% | `relative_mdd` > HS300 等权 |
| Sharpe | `sharpe` ≥ 0.9 | `excess_sharpe` ≥ 0.4 |
| 下行捕获 | — | `downside_capture` < 1.0 |
| 上行捕获 | — | `upside_capture` > 1.0 |
| 退休条件 | `consecutive_watch` ≥ 2 | `consecutive_excess_negative` ≥ 2 |

### 2.3 新增指标定义

```text
excess_hs300_return = strategy_return - hs300_return
excess_equal_weight_return = strategy_return - equal_weight_hs300_return
excess_sharpe = excess_return / std(strategy_returns - hs300_returns)
upside_capture = strategy_up_days_return / hs300_up_days_return
downside_capture = strategy_down_days_return / hs300_down_days_return
relative_mdd = strategy_mdd - hs300_mdd
```

### 2.4 向后兼容

- 现有研究结果的 `target_type` 默认为 `absolute`，不追溯改写。
- 新研究在预注册时显式声明 `target_type="excess"`。
- 既有策略 R555B/R557C/R558 可通过 amendment 用超额门禁重新评估，发布新结论而不覆盖原结果。

## 3. 后续研究优先级

### 3.1 第一优先：80 个未测增量因子的补充筛选

当前 114 个扩展因子中有 80 个从未做过增量 IC 检验。按 5 日 IC 强度排序，最值得先测的：

| 因子 | IC | 类型 | 理由 |
|---|---|---|---|
| `ext_alt_hs300_idio_vol_60d_low` | 0.0269 | 波动结构 | IC 最高但未测增量 |
| `ext_alt_hs300_idio_vol_20d_low` | 0.0249 | 波动结构 | 20日版 |
| `ext_alt_hs300_cs_spread_60d` | 0.0228 | 流动性 | R530 已 admit 60d 版 |
| `ext_alt_hs300_vol_of_vol_20d_low` | 0.0177 | 波动结构 | 60d 版已有增量通过 |
| `ext_alt_hs300_net_financing_4q_low` | 0.0169 | 财务质量 | IC > 0.015 |
| `ext_alt_hs300_gross_margin_stability_4q_low` | 0.0115 | 财务质量 | 稳定性维度 |
| `ext_alt_hs300_ocf_margin_4q` | 0.0109 | 财务质量 | 现金流盈利能力 |

#### 执行要求

- 研究 ID：R575
- 研究类型：`statistical_screen`
- 数据版本：当前 `alt_hs300_v3_2026_12_02`
- 窗口：训练 2022-05-05 至 2024-12-31，验证 2025-01-01 至 2025-10-13，近期仅披露
- 门槛沿用 R547/R574：coverage ≥ 0.75、incremental_train_positive、validation_ic_positive、fdr_q_le_0.20
- 输出不可变 JSON/MD/sidecar，进 ResearchLedger 和 trial registry

### 3.2 第二优先：宏观条件门控筛选

27 个宏观/择时/跨市场因子的 IC 和增量均为 `None`：

- 货币：`M1-M2剪刀差`、`M2同比`、`SHIBOR 3M`、`期限利差`
- 市场情绪：`market_breadth_above_ma20`、`market_profit_score`、`market_speculation_score`
- 跨市场：`AH premium`、`HSI momentum`、`IF net short`
- 波动率：`QVIX z-score`、`HS300 turnover z-score`
- 新高/新低：`nh_nl_diff_20d`、`nh_nl_diff_z`

这些因子不适合直接做股票选股因子（日级时间序列，非横截面），但适合做**因子生效/失效的条件门控**。

#### 执行要求

- 研究 ID：R576
- 研究类型：`statistical_screen`
- 做法：
  1. 定义市场状态（如 QVIX < 20 / 20-30 / >30；M1-M2剪刀差 > 0 / < 0）
  2. 在每个状态下分别计算候选因子的 IC
  3. 判断是否存在系统性差异（置换检验 p 值）
  4. 通过的条件门控作为新候选进入组合测试
- 门槛：条件 IC 差异显著（置换检验 p < 0.05），且 FDR 校正后 q < 0.20
- 输出：因子-环境交互知识，不直接产生新因子

### 3.3 第三优先：竞价扫描因子

当前只有 1/40 个有效审计日。到 2026-12-31 约 21 个交易日，继续运行到 2027-01-31 约 40 日。

**现在不写任何竞价因子脚本。** 等样本满 40 个有效日后：

1. 先做描述性统计（命中标的 T+1 收益分布、高开幅度和量比分组表现）
2. 只有描述性结果显示某种结构存在，才进入预注册的统计筛选

### 3.4 第四优先：严格 PIT 数据源

当前 0 个 strict PIT 资产是系统性限制。

- 短期：配置 Fuyao API Key，刷新 THS 行业快照
- 中期：探索付费 PIT 数据源（Wind/Bloomberg/Choice/聚宽）
- 长期：如果拿不到，在因子候选文档中显式声明为永久已知限制

## 4. 执行顺序

### 阶段一（本周）：门禁改革

1. 写 gate policy 超额模式代码
2. 用 R557C/R558 已有结果做 amendment 重审验证
3. 配置 Fuyao API Key
4. 运行所有研究审计测试

### 阶段二（下周）：80 个未测因子增量筛选（R575）

1. 写 R575 runner
2. 冻结预注册
3. 执行统计筛选
4. 发布结果

### 阶段三（1–2 周）：宏观条件门控筛选（R576）

1. 写 R576 runner
2. 冻结预注册
3. 执行条件 IC 筛选
4. 发布结果

### 阶段四（2–3 周）：超额收益组合正式回测

1. 用阶段二 + 三通过的新因子构造 rank composite
2. 按超额收益门禁做正式 `run_with_evidence()` 回测
3. 对照：HS300 指数、HS300 等权、R558 策略
4. 输出不可变证据 + ResearchLedger

## 5. 风险与限制

1. **门禁改革不等于降低标准**：退休条件改为 `consecutive_excess_negative ≥ 2`，否则会把没有超额收益的垃圾因子放进来
2. **80 个未测因子中可能有大量噪声**：预注册门槛不降低
3. **27 个宏观因子中大部分可能是噪声或已知宏观滞后**：必须先做 conditional IC 差异显著性检验
4. **竞价扫描数据最干净但样本最少**：不提前拆
5. **严格 PIT 问题是系统性限制**：即使找到好因子，如果没有 available_at，就不能进入 active

## 6. 验收标准

- [ ] 门禁改革代码通过所有现有测试
- [ ] R557C/R558 amendment 重审结果符合超额门禁逻辑
- [ ] R575 runner 通过预注册、执行、结果发布
- [ ] R576 runner 通过预注册、执行、结果发布
- [ ] 所有研究审计（contract/conformance/assets/hygiene）通过
- [ ] `git diff --check` 通过
