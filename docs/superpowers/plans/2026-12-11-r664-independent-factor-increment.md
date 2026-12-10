# R664 独立信息轴与弱因子增量历史研究计划

## 目标与边界

沿用 R659A p10/c3 执行和 R657A K7 cash-quality 0.25 prepared score，检验少量未占用信息轴及已识别弱因子的组合增量能否在成本后提高绝对/超额收益，同时合理补偿风险。只使用截至 2026-11-05 的既有本地历史数据；不联网采集、不向前同步、不新增定时任务、不启用生产或生成订单。所有候选仍以 research-only/watch 管理，未通过前不得 active。

## 候选预注册（不据 validation/recent 调权）

| key | factor_id | 固定方向 | train partial IC / NW t | 全窗覆盖 | 关键限制 |
| --- | --- | --- | ---: | ---: | --- |
| price_delay | `ext_alt_hs300_price_delay_60d` | low | 0.016911 / 1.409806 | 1.000000 | R209 高 delay、R634A weak 为负知识；不是新 alpha 声明 |
| payables | `payables_to_cogs_ttm` | low | 0.005023 / 0.571544 | 0.836766 | 覆盖有限；营业成本无效时保留 null；作为更低重复性的另一未占用轴 |
| core_earnings | `core_earnings_ratio` | high | 0.003652 / 0.641408 | 0.934143 | 与 `uf_core_earnings_quality` 同公式，是同轴 weak 再检验，不是独立第三轴；亏损或季度不完整时保留 null |

来源为 DeepSeek 对 R661A 和既往结果的只读审计，主代理必须在实现前重新验证字段、定义指纹、train 方向、覆盖、同轴负知识和基线去重。统计相关只作轴选择，不作收益结论。独立审计认定只有两个未占用轴：price_delay 与 payables；core_earnings 仅保留为显式同轴弱因子组合复核，不宣称新信息或首次检验。优先采用低相关的 payables 轴，其 train 证据较弱；`vol_regime_5_60` 与 R663 vol_trend 相关约 0.512，仅保留备选，不并入本轮以避免同簇重复。

## 设计与测试任务

1. 候选审计：独立核对 manifest/resolver 定义、数据实际日期、三折覆盖、null/zero 规则和方向；排除 R662/R663 已测同轴重包装、基线包含项及已有执行负知识。R209 高方向、R634A、R393/R429/R431 和 core-earnings 同轴先验进入非阻断披露；R663 自身三轴及 blend 进入阻断注册表。注册 v7 research-only factor set，不改 v4/v5/v6 字节。
2. 冻结固定变体：三个候选（两未占用轴 + 一同轴复核）raw 0.05 + core-residual 0.05；可加一个 available-candidate raw blend 总预算 0.10。权重为非负暴露，low 仅反 rank；无负权重、无做空、无杠杆。残差按日、带截距，横截面不足保持 null。
3. 输入绑定：逐窗 prepared symbols/dates/rows/close、score arrays/fingerprint、运行时/helper、数据树、成本、执行参数和源结果哈希进入预注册。先 dry/design，再 freeze/preflight，再真实 base 和 candidate sample replay；验证原始评分字段/别名均存在。
4. 新正式网格：如采用三个候选，则 7 个新变体 × 12 = 84 条正式证据；base 12 条复用并 replay。所有新 manifest 必须 saved、lookahead passed、execution timing passed；不要先假定恢复预算可代替正式运行。
5. 选参与确认：只用 F1/F2/F3 2x；逐点 Pareto + 正增量收益与最低增量 Sharpe；validation 确认，recent 披露，不回选。无赢家保留有效空结论。
6. 收益—风险与负知识：报告 full/train/validation/recent 的绝对、超额、Sharpe/Sortino/Calmar、MDD、盈亏比、profit factor、捕获、2x/3x/5x；月度、单期回撤、集中度、bootstrap 不独立否决。弱/拒绝/冗余因子按直接、反向、降权、残差、状态化保留并登记。
7. 完成前：主代理独立复算选择、至少一条新正式和一条 base replay；DeepSeek 独立审查；clean checkout 运行结果合同；pytest/Ruff/合同/conformance/资产审计与 `git diff --check` 全通过；DCO 提交推送并核对 CI。
