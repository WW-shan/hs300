# R661 本地因子全库增量筛选计划

## 背景

R645–R660 已把 EP K6/K7 与 cash-quality residual 推到当前高收益前沿；继续微调 K、权重、持仓数或行业上限只会重复同一信息轴。下一步需要从本地 258 因子库重新寻找**独立、可交易、对高收益基线有增量**的新信息轴。

本轮不把月度、季度、bootstrap 正收益概率或单一 validation 符号作为否决门槛。高收益候选可以伴随更高波动和阶段性亏损；因子是否值得继续，取决于成本后潜在收益、风险补偿、信息独立性和数据诚信。弱因子、负 IC 因子、历史 reject/冗余因子仍保留反向、降权、残差化、状态化和行业内用途。

## 单一研究假设

固定 `K7 cash-quality 0.25 / p10_c3` 为高收益基线，在控制该基线评分后，本地因子库中仍可能存在少量未组合测试的独立信息轴。它们应先通过统计增量筛选，再进入 R662 的组合回测；R661 本身不产生组合收益结论、不晋升版本、不生成订单。

## 固定口径

- 数据截止：`2026-11-05`。
- 股票池：与 R652A/R657A/R659A 相同的固定当前成分池；披露 `historical_pit_claim=false` 和幸存者偏差。
- 扩展数据：显式使用 `alt_hs300_v8_cutoff_2026_11_05`，绑定树哈希；默认 v3 保持冻结，避免污染历史 runner。
- 基线：R657A `K7 cash-quality residual 0.25` full prepared score；基线只作控制变量，不在 R661 重跑组合。
- 因子范围：`library_manifest_2026-12-03_v2.json` 全部 258 因子；无法从本地依赖物化的因子标 `not_computable`，不联网补数。
- 时间窗口沿用 `full/train/validation/recent`。方向只允许用 train 选择；validation/recent 只披露，不参与选方向或候选排序。

## 统计与处置

1. 每个因子计算 5 日前瞻 rank IC、覆盖率、有效横截面、年度符号、NW(20) t 值。
2. 对每个因子同时计算相对于基线 score 的每日双残差 partial IC；该 partial IC 衡量组合增量信息，不冒充因果 alpha。
3. 根据 train 原始方向/反向方向和 partial t 值评估直接、反向、残差、降权和状态化用途。
4. 不因 validation 为负、某月亏损、bootstrap 不显著或单一年度失效而删除因子；只记录风险画像和后续验证建议。
5. 与基线或候选轴高度相关时标 `redundant`，但仍保留降权/残差化候选，不做硬删除。
6. 覆盖不足标 `coverage_limited`，保留在库中等待本地数据条件满足。
7. 对历史已加入基线、已直接/反向/残差/状态化测试的轴标 `already_tested_component`，避免把同轴换名当新发现。

## 候选选择

- 先按 train-only partial directional t 值、train IC 信息量、覆盖率、与基线/其他候选的相关性排序。
- 只从**未被高收益基线或 R645–R660 组合研究占用**的独立轴中推荐最多 3 个进入 R662；若独立候选不足，则少于 3 个。
- 负 IC 因子如果反向后的 train partial t 更高，进入 `inverse_candidate`；不因原始符号为负淘汰。
- 高相关但因残差信息保留的因子进入 `residual_candidate`；近期失效但历史有效者进入 `state_candidate`。
- candidate 只是 R662 的统计前置，不是策略、收益或 active 结论。

## 输出

R661 发布不可变 `preregistration`、`result.json`、`result.md`、sidecars，并 bind ResearchLedger：

- 全部因子处置表：直接、反向、残差、降权、状态化、冗余、coverage_limited、not_computable、already_tested_component。
- 每个因子的 full/train/validation/recent 覆盖率、raw/partial IC、t 值、年度符号、基线相关和候选相关摘要。
- 最多 3 个 R662 推荐轴及推荐用途、理由、所需下一轮检验。
- 明确负知识和历史被筛掉因子的重新处置，不删除既有因子定义或历史结果。
- `active_version=null`；无订单、纸面目标、生产启用；不生成任何定时任务、前向采集或网络请求。

## 验收

- 258 因子均有处置记录（可计算或明确 not_computable）。
- 单测覆盖方向反用、coverage_limited、redundant/residual、候选 cap、validation 不参与选择、active null。
- runner/prereg/result/Markdown/sidecar/ledger 全部通过 contract、conformance、asset audit。
- 聚焦回测/统计测试通过；不声称 R661 是组合收益或生产证据。

## 执行结果

- 首版 R661 已发布但因 5 个 P1 被 invalidation amendment 标记为不得用于 R662；原字节未改。
- R661A 已重新预注册、运行和发布，ResearchLedger 记录 `lr_80e1832359d1bbe501bfbef8`。
- 258/258 因子均有处置，5 个明确 `not_computable`；`label_end` purge 已用于所有统计窗口。
- R662 统计候选为 `ext_alt_hs300_margin_chg_1m_low`（high）、`ext_alt_hs300_industry_mom_20d`（low/reversed）、`inventory_growth_minus_cogs_growth`（low，coverage_limited）；只进入组合增量研究，不激活。
- `inventory_turnover_improvement_yoy` 和 `amihud_20d` 均为 `statistical_pass` prior component，不作为新轴；state_candidate 仅 posthoc 负知识。
- `inventory_growth_minus_cogs_growth` 的 R468 历史组合拒绝结论必须保留；R661A 只针对当前 K7 cash-quality 0.25 基线做一次新的条件增量验证。
- R661 → R661A 失效关系已通过 ResearchLedger supersedes 记录绑定；prior-component provenance 与 auction not-computable 证据各有独立 label/input-binding amendment，不改原研究字节。
