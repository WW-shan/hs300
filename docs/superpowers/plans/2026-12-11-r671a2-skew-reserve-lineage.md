# R671A2 执行计划

先验证 runner/prereg/result 路径相互独立且符合合同，再提交、冻结、preflight、执行。

保留 R671 的 inconclusive 与不可变发布。R671A 先测试/修复预过滤序列的窗口起点审计，
验证、提交推送、独立冻结新预注册后再生成结果，并用 `supersedes_record_id` 记录血缘。
除该审计错误外不改变任何统计或准入协议。

保留未执行的初版预注册，以 v2 修正结果输出路径并重新验证、冻结后执行。

1. 固定 h=5、low 方向、20 日偏度、K7 控制、历史负知识与 watch 资格；写测试并
   观察 runner 缺失失败。完成标准：没有组合收益或自动权重路径。
2. 新增统计 runner，绑定 R661A、R249/R261、R663、R670、因子定义、K7 和输入树；
   本地重算 20 日偏度并逐值比较，计算 purge 后 raw/partial、相关性与资格。
3. design/preflight、聚焦相关测试、Ruff、三审计和 diff check 后 signed commit/push。
4. 冻结预注册并 signed commit/push；冻结后 runner 字节不得改变。
5. 运行统计，独立重算标签、raw/partial 与 watch 处置；不可变发布并追加 ledger。
6. 更新结果审计和研究史，跑全量后端、三审计、ledger evidence、Ruff/diff check，
   signed commit/push。若 watch 通过，下一轮只设计固定小权重组合，不自动执行。
