# R666 执行计划

> 状态：设计阶段。本计划在独立评审和冻结前不生成预注册、不计算条件结果。

1. 实现代理新增 R666 专用纯统计 helper，复用 R665 已验证的滚动状态、前瞻标签、
   条件摘要、完整有序状态 OLS-HAC、连续块置换和控制回归语义；不原地修改 R665
   runner/helper，避免破坏已发布证据字节。补充月度向后携带值、tie、失败路径和
   无未来泄漏测试。主代理与另一评审独立检查时间边界和数值定义。
2. 主 runner 通过显式 `dataset_id=alt_hs300_v8_cutoff_2026_11_05` 读取
   `etf_share_chg_1m` 与冻结控制变量，并沿 R659A 既有 prepared/service 路径只读
   replay full 2x K7；通过 `repo.get_index_daily` 获取 HS300 日收益。
3. 在任何真实条件统计之前，验证源结果/sidecar、原始 manifest、预期待测曲线哈希、
   saved/lookahead/execution timing、runner/helper/数据树/目录/因子构建器哈希，
   然后冻结 R666 预注册和 sidecar。预注册记录 source、windows、state、labels、
   controls、uncertainty、selection、followup、known limits 和 no-output policy。
4. 只按 train 的固定 20/60 支持条件得出 `watch_only` / `rejected` /
   `inconclusive`；validation/recent/full 只披露。发布不可变 JSON/Markdown、sidecar、
   ResearchLedger，`formal_evidence=null`，新增正式回测为零。
5. 主代理独立复算核心序列和统计，另一评审检查结果；运行 R666 定向 pytest、Ruff、
   三项研究审计和 `git diff --check`。若 train 支持，只登记 watch candidate；任何
   `state_gate_0p5` 组合诊断必须另写设计、另做预注册。

## 验证重点

- 月度字段在 v8 中日级向后携带；252 日状态窗口中重复值不得被宣称为独立月度样本。
- 状态仅用 t-1，控制也仅用 t-1；标签严格从 t+1 开始且 `label_end` 不越窗。
- 同一交易日市场级因子必须至多一个非空值；冲突时 fail-closed，不取 first 掩盖错误。
- 两个成交额控制在 recent 末尾有 14 个缺失；控制回归使用完整样本，不填零。
- HAC 使用完整有序状态序列，连续块置换的块长分别等于 20/60 且 seed 固定。
- 只读 replay 的曲线 SHA、stats、成交数量与 R659A 已发布证据精确一致。
- 结果标记 `statistical_screen` 的标准验证 suites 为 not-applicable 并给出原因；
  不生成订单、纸面目标、active 版本或生产启用。
