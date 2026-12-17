# R774 候选前沿处置与下一阶段规则

## 一、当前唯一对照

R714 修复财务口径后的 `static13_cq` 仍是唯一对照：full 2x 年化 19.11%、年化超额 18.79%、最大回撤 −15.59%、Sharpe 1.28、Calmar 1.23。新因子、新组合和新执行实验继续以它为同条件比较基准。

## 二、候选前沿（全部训练入选、验证未确认）

| 候选 | full 2x 年化 | 最大回撤 | Sharpe | Calmar | 研究角色 | 选择依据 |
|---|---:|---:|---:|---:|---|---|
| **R769 K7+R711** | **21.83%** | −14.51% | **1.37** | 1.51 | 最高收益进攻候选 | R765 训练 +1.0079pp/+4.7905pp；R769 训练 +1.0984pp/+5.0741pp；R772 交易级归因净 PnL +156,379 |
| **R768 K6+R711** | 19.58% | **−12.51%** | 1.28 | **1.57** | 最低回撤/风险互补候选 | R767 训练 +1.2732pp/+6.3502pp；R768 训练 +1.5642pp/+7.0192pp；R771 归因以约 1.27pp 收益换 4.23pp 回撤 |
| R767 K6 修正 | 20.86% | −16.74% | 1.34 | 1.25 | 高收益单腿参照 | 训练入选、验证未确认；MDD 更深 |
| R765 K7 修正 | 19.92% | −15.19% | 1.31 | 1.31 | 收益/回撤折中参照 | R769 的底座；训练入选、验证未确认 |
| R773A p8/c2 | 19.17% | −16.36% | 1.23 | 1.17 | 已关闭的集中度实验 | 训练入选但 full/validation/recent 全面恶化 |

R769/R768 的 validation 绝对超额分别为 −9.37%/−9.02%，均未达到历史确认；R770/R771 显示二者的全期改善主要来自连续 full 路径，validation 路径与各自单腿完全相同，recent/F3 更差。它们不能替代 R714 对照、不能激活、不能生成订单或纸面目标。

## 三、固定处置规则

1. **R714 是唯一对照。** R769/R768/R767/R765 只能作为研究候选或参照，不能成为新研究的基线。
2. **R769 定位最高收益进攻。** 适用于可接受更深回撤、追求更高成本后收益的研究比较；不得因 full 表现直接晋升。
3. **R768 定位风险互补。** 适用于优先降低回撤/提高 Calmar 的研究比较；不得把“收益略低”单独解释为失败。
4. **R767/R765 只作前沿参照。** 用于解释 K6/K7 与 R711 的边际作用，不再单独扩权重或状态。
5. **p8/c2 关闭。** 集中度提高没有带来更高收益，反而加深回撤；不扩展 p9/p7、cap1、止损、持有期或行业上限网格。
6. **validation 未确认不是可忽略项。** full-only 改善只能称路径证据；在独立确认前保持 `active_version=null`。
7. **无前向数据。** 按用户约束不联网、不采集新数据、不扩展截止日；因此不得声称前向 OOS 或生产就绪。

## 四、下一阶段优先级

| 优先级 | 工作 | 验收 |
|---|---|---|
| P1 | 寻找能改善 validation 绝对超额和 recent 的独立经济信息 | 新字段/新机制、真实 PIT、与 R769/R768 不重合；train 选择、validation 只确认 |
| P2 | 仅对冻结前沿做归因与稳健性复核 | 不新增参数搜索；引用源哈希；不改变候选状态 |
| P3 | 若本地数据补齐 2020–2021 报表真实首发日，重启盈利/现金流 TTM 方向 | 仅本地历史；覆盖和可见时点满足后才预注册 |
| 暂停 | 0.05/0.10 同轴变体、残差/权重网格、执行参数网格 | 无新增独立信息时不重复 |

## 五、证据索引

- R714：`data/factor_research/research/r714_financial_correction_replay_result.md`
- R765：`data/factor_research/research/r765_k7_corrected_replay_result.md`
- R767：`data/factor_research/research/r767_k6_cq_corrected_result.md`
- R768：`data/factor_research/research/r768_k6_r711_risk_complement_result.md`
- R769：`data/factor_research/research/r769_k7_r711_risk_complement_result.md`
- R770：`data/factor_research/research/r770_r769_r765_attribution_result.md`
- R771：`data/factor_research/research/r771_r768_r767_attribution_result.md`（叙述修正 amendment）
- R772：`data/factor_research/research/r772_r769_trade_attribution_result.md`
- R773/R773A：`data/factor_research/research/r773a_r769_p8c2_result.md`

**结论：当前研究工作台只保留一个对照、一个最高收益进攻候选、一个风险互补候选；不激活、不扩参、不新建平行体系，继续寻找独立新信息。**
