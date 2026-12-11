# R669 K7 交易生命周期归因设计

## 目标与边界

R662--R668 已密集检验多个横截面增量，尚无新的 train-only 赢家。R669 不继续扩大
小权重因子网格，而是回答：K7 高收益由广泛交易能力支持，还是由少数赢家、特定年份、
持有期或退出路径支持；p15/c3 相对 p10/c3 的新增持仓是否稀释了赢家。

研究类型为 `derived_analysis_only`。只使用截至 2026-11-05 的本地历史输入、已发布
R658/R659A/R660 结果和正式 manifest；固定当前成分造成的幸存者偏差继续披露。禁止联网、
采集、同步、定时任务、订单、纸面目标、生产启用或移动 active/head。不得修改任何已冻结
runner、预注册、结果、Markdown 或因子集。

## 固定重放合同

只允许以下四条确定性非证据重放，不产生正式回测、正式 run_id 或新选择：

| variant | source | window | cost |
| --- | --- | --- | --- |
| `p10_c3` | R652A slot E，经 R657A/R659A 绑定 | full / validation | 2x |
| `p15_c3` | R659A 正式新运行 | full / validation | 2x |

每条重放必须先精确匹配所绑定公开行的 curve SHA-256、所选 stats 和 trade count，
再进行归因。source run_id、manifest path/hash 和正式证据三项状态必须逐项核对；
non-evidence replay 不得另存为正式证据。使用 R657A K7 cash-quality residual 0.25 的
prepared score，不从 R664/R668 全局配置继承参数。`top_rank=20`、`hold=60`、
`stop=-0.12`、`equal`、`open_t+1`、无杠杆、max exposure 1.0、industry cap 3；
仅持仓上限为预注册的 10/15。任何输入或运行身份漂移均 fail-closed，不能为通过重放
改变冻结输入。

## 归因口径

1. **赢家依赖**：按 symbol 和行业聚合净 `pnl_amount`；输出正贡献 top1/top3/top5、
   正贡献 symbol/industry HHI、赢家/输家和年度分布。重点披露 2024 与 2025，不将
   某年亏损、单窗 MDD 或集中度本身作为一票否决。
2. **交易生命周期**：按实际 `duration` 分 1--5、6--20、21--60 与超出范围桶；
   先由 Tivelo 源码确认交易日/自然日与端点语义。另按入场年/月及退出原因统计交易数、
   净/毛盈亏、胜率、profit factor、平均盈利/平均亏损绝对值、盈亏比和持有期。
3. **重复标的与稀释**：保留重复 symbol 每次交易，报告参与次数、每次平均贡献和首笔/
   后续笔描述性差异。p10 与 p15 以 symbol+entry_date 稳定 key 对齐，将 p15-only 作为新增交易集合、
   p10-only 作为不再出现集合；分别给出 PnL、赢家稀释、持有期、换手代理和成本占比。
   若 key 不能一一对应，明确 ambiguous/unmatched，不强行匹配。
4. **validation 失效来源**：仅描述哪些 symbol、行业、入场 cohort、生命周期和退出原因
   与 full 不同。validation 不得重新选择参数，也不得把 full 或 recent 当作确认。
5. **对账**：逐条校验必需字段和有限 PnL；每组交易数/PnL 必须加总回原始交易。
   给出 `exit_value-entry_value` 与 `pnl_amount` 的费用/舍入差。LOO 贡献只做会计
   反事实，不生成替代组合收益曲线，不声称删除某笔交易后仍满足仓位和现金约束。

所有比率分母显式命名；空组输出 null 和 unknown，不填零制造盈利。单票正贡献集中度
不是组合收益归因，权重、现金和持仓重叠限制必须写入限制。

## 判定与后续分支

R669 只产生机制诊断，不移动因子集。没有“每月都盈利”或“低回撤”门槛；高收益可以伴随
可承受风险，关键是收益来源是否可解释、风险是否获得补偿。

- 若收益主要由广泛交易和多个持有期支持，而 validation 显示横截面选股衰减：下一轮
  先做独立血缘与负知识复核，再考虑最多一个 `ret_skew_20d low` 固定小权重 raw/residual
  预注册诊断；它是低置信储备，不是已认可 alpha，不能从弱 IC 直接扩成权重/期限网格。
- 若 full 收益主要依赖少数赢家、2024 或特定长期/退出路径：停止横截面后缀，另行设计
  有界的持有期或交易机制假说；不得用新增因子掩盖交易层依赖。
- 若 p15 只是用收益换分散：保留 p10 高收益研究首选和 p15 条件 watch，均不 active。
- 任何新组合实验仍需独立预注册、train-only 选择、validation 确认、recent 只披露；
  负信号继续保留反向、降权、残差和状态用途，不因 R669 描述而归零删除。

## 执行与验收

先以纯函数测试固定分桶、盈亏比、空组、稳定 key、重复标的、对账和失败路径；再实现
独立薄 runner，复用 R658/R659A 的真实 prepared/replay 与不可变发布链。提供
`--design-check`、`--dry-diagnostic`、`--freeze-preregistration`、`--run` 和 `--status`。
设计和代码经独立 DeepSeek 审查、主代理核对真实源码和当前哈希后，先提交实现，再冻结
预注册并单独提交推送。运行四次 replay 后主代理独立重算核心统计，发布不可变
JSON/Markdown/sidecar 和 ledger 记录；最后 DeepSeek 只读证据审查、聚焦/全量测试、
Ruff、研究审计、ledger 校验和 diff 检查完成后提交推送。等待所有子代理结束后才总结。
