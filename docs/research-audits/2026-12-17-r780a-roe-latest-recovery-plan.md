# R780A：R780 ROE 低向正式运行恢复

## 背景

R780 已冻结 `roe_latest` 低向 raw 0.05，但正式运行在完成 24 条路径后、生成 Markdown 时因 `_report` 读取不存在的 `metrics.design.research_id` 中止；未写出结果 JSON、未发布 ResearchLedger。该失败是报告层字段错误，不改变因子、评分、候选、窗口、执行参数或选择规则。按不可变证据惯例，R780 保留为失败尝试，另立 R780A 恢复轮。

## 恢复内容

- 研究定义与 R780 完全一致：`roe_latest` low raw 0.05，R714 `static13_cq` 对照，24 条路径，全部共享 `run_with_evidence()`/证据 guard/manifest/SHA/运行时绑定。
- 唯一修改：`_report` 使用 research_id 参数，不再从 metrics.design 读取不存在的字段；新增报告函数单测。
- 新预注册和结果使用 `R780A`/`r780a_roe_latest` 命名；R780 的冻结预注册保留。
- 执行参数、窗口、成本、选择/验证/full 复核/同轴停止规则与 R780 plan 相同。

## 验收与停止

- 重新冻结并推送后运行 24 条正式路径；发布结果 JSON/MD、标准验证附件和 ResearchLedger。
- 若训练增量、validation、full 2x/3x 或风险补偿失败，按 R780 停止规则关闭 ROE/价值同轴扩展；不扩权重、不反向、不残差、不扩网格。
- 若再次出现报告或绑定错误，保留为不可验证，不重复第三次构建同一轮。
