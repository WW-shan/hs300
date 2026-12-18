# R808 修复后 R794 同条件重测方案

## 问题与假设

共享市值过滤和策略矩阵字段依赖已修复，R806 只读诊断显示旧路径与当前路径 entry 信号不一致。R794 的冻结收益来自修复前运行时，因此需要重新测量原固定组合在当前共享代码下的历史结果。假设不预设收益方向。

## 固定方案

- 只复用 R794 的固定 R775 + `asset_turnover_ttm` 高向 0.05 组合定义及原窗口、成本和 R630 固定 283 股票池。
- 运行 24 条既定 control/candidate 2x/3x/5x 路径；不改变方向、权重、过滤器或选择标准。
- 旧 R794 preregistration/result 只作为父证据并保留原字节；新输出使用 R808 独立 ID、路径和 ResearchLedger 记录。
- 比较 R775 对照和 R794 候选的训练/验证/近期/全期结果；validation/recent 只按原预注册职责披露，不选参。
- 复用共享 `run_with_evidence`、正式 manifest、标准研究验证与发布模块。收益是否改善不是验收条件。

## 数据与执行边界

- 仅本地历史快照，截止日 2026-11-05；不联网、不采集、不创建定时任务。
- 不修改 R794/R775/R787/R630 冻结证据，不写纸面账户、目标或订单，不激活任何组合。
- 必须先冻结并推送 R808 preregistration，再允许正式运行；若 runtime/input binding 不匹配则 fail closed。
- 结果无论正负均保留；本轮只测共享代码更新影响，不构成独立 OOS 或模拟盘准入。

## 验收

1. 新 preregistration 通过 `ResearchPreregistration` schema、sidecar、父证据哈希和当前 runtime 绑定。
2. 24 条运行全部有不同的 run ID/manifest，配置与冻结 R794 定义相同；不覆盖已存在 R808/R794 输出。
3. shared evidence guard、标准验证回执、ResearchLedger 发布均通过。
4. 报告与 R794 旧结果分开披露，不改变历史候选状态或 active version。
