# 研究审计与历史绑定收口（2026-12-18）

针对 R792 交付时暴露的历史合同问题，本轮只修复审计输入和历史声明，不改变任何研究结论：

- `research_contract_declaration_amendment.json` 追加 14 个已冻结 runner 的显式类型/预注册声明；除下述 R785 恢复冻结节外，其他 runner 字节保持不变，R792 本身由预注册绑定。
- 为 R779、R779A、R785、R785A、R788 补充 pre-result failed-attempt 记录：这些轮次没有发布结果，旧预注册和 runner 字节不变。
- R785 runner 当前工作树曾包含 frozen 预注册之后的改动（`CONTROL_VARIANT` 等适配），导致 prereg runner SHA 不一致；已恢复为冻结提交 `f5f1171c` 中的原始字节 `fef3fd17…`，并保留 R785/R785A 的失败链。R785A 使用自己的 runner，不依赖改回后的 R785。
- `audit_research_conformance.py` 承认标准类型 `diagnostic_simulation`，并优先识别带 guard 的正式调用；资产台账发布为 `2026-12-18_v320`。
- 合同审计结果为 0 error、0 invalid、0 contract-required；冲突审计的 `non_project_backtest_or_custom_simulation` 为 0。固定当前池、价格指数基准和 `active_version=null` 限制不变。

这些修复只清理历史绑定与审计表达，不重新选择因子、不重新运行 R779/R785/R788、不修改冻结结果，也不启动任何定时任务或数据采集。
