# R564B 资本回报 × 供给纪律 × 股东增持修订设计

## 修订关系

R564 attempt 1 在正式运行前因 `cf_r564_holder_alignment_control` 只物化了 holder ratio 一条腿而失败，未产生任何候选 IC 或结果。失败记录见：

`data/factor_research/research/r564_attempt1_missing_dependency_failure.json`

R564B 保留 R564 的全部候选公式、权重、样本、门槛和输出策略，只修正控制项依赖映射：`cf_r564_holder_alignment_control` 同时物化 holder ratio 和 holder count 两条腿。原 R564 预注册和 runner 保持不可变，仅作为失败证据绑定。

## 研究问题与候选

与 `2026-11-29-r564-capital-allocation-design.md` 相同：

- `cf_r564_capital_return`
- `cf_r564_supply_discipline`
- `cf_r564_shareholder_alignment`
- `cf_r564_capital_allocation_additive`
- `cf_r564_capital_allocation_interaction`

所有方向、权重、20/60 日双周期、stable7 基线、Newey-West 增量、BH-FDR、覆盖率、相关性、60 日构造优势和近期仅诊断规则不变。

## 失败边界

- 失败发生在 `run_study` 的特征装配阶段，尚未计算任何候选 IC。
- 没有结果文件、订单、纸面目标、active version 或收益结论发布。
- R564B 不从失败结果中改阈值，只修复依赖装配。
- 5x 成本仍只作警告，无杠杆，最大暴露 100%。

## 可复现产物

- R564B 预注册、结果 JSON/Markdown 与 sidecar。
- ResearchResultEnvelope、ResearchLedger 绑定。
- R564 attempt 1 失败记录及原始预注册/runner 哈希绑定。
