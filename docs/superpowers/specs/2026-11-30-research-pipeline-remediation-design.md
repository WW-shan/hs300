# 研究链路整改与 stable7 最小复跑设计

> 状态：已实施。
> 范围：数据准入、标签窗口、全局试验登记、正式证据哈希、stable7 五日统计复跑与历史证据修订。

## 1. 目标

把已有研究合同从“预注册 + 结果 sidecar + 正式回测 guard”扩展为可审计的完整链路：

1. 每个研究输入都有来源、可得时间等级和 SHA-256；
2. 训练/验证按标签完成日切分，跨边界的标签样本被 purge；
3. 每项正式试验进入全局 family；family 完成后冻结 BH-FDR 校正范围；
4. 正式回测证据必须绑定 `data/backtest_runs/<run_id>.json` 的实际 SHA-256；
5. 历史结果只通过 amendment / supersedes 修订，不原地改写。

## 2. 数据准入

`app.factor_research.research_data_manifest` 定义：

- `ResearchDataAsset`：数据集、路径、source、provider、provider version、query/effective date、available_at、restated、PIT 等级；
- 文件或分区目录内容哈希；
- `strict_pit` 必须有 `available_at`；
- 缺少发布时间的成分、行业和财务重建输入标为 `reconstruction_proxy`；
- manifest 与 sidecar 不可覆盖发布，并进入 ResearchLedger。

首批 manifest 覆盖 HS300 成分、行业、财务、alt_hs300 扩展表及其冻结派生表。

## 3. 标签与窗口

`app.factor_research.research_windows` 统一提供：

- `label_end`：依据全市场交易日历计算第 N 个后续交易日；
- `_research_window`：`train / validation / recent / excluded`；
- 训练样本只接受 `label_end <= train_end`；
- 验证样本只接受 `date >= validation_start` 且 `label_end <= validation_end`；
- recent 仅披露，不参与选择；
- 可选 embargo session 数与窗口诊断。

R547/R530 的历史五日结果仍为探索性证据；新 runner 必须使用上述共享语义。

## 4. 全局试验登记与 FDR

`app.factor_research.trial_registry` 提供 append-only family registry：

- 记录 `trial_family、candidate、horizon、window、seed、preregistration_sha256`；
- 结果记录绑定 `result_sha256`、p 值和当时 q 值；
- 数据执行前失败可登记 `aborted`，不得伪造 p 值；
- family 完成后 `close_family()` 冻结 q 值与 FDR scope hash；
- 关闭后禁止加入新 trial；新候选必须使用新的 family；
- 合同审计重算关闭 family 的 BH-FDR 并检查结果文件存在。

## 5. 正式证据哈希

`require_formal_evidence()` 现在：

- 校验三项 guard 状态；
- 读取实际回测 manifest；
- 校验 result evidence 与落盘 manifest 完全一致；
- 在 `formal_status` 中输出 `manifest_path` 和实际 `manifest_sha256`。

合同生效后的 `project_formal` 结果必须使用 `schema_version=2` 并携带上述两个字段。ResearchLedger 的 input fingerprint 同步包含 manifest SHA-256。

## 6. stable7 最小复跑

新增 `scripts/research_stable7_minimum_rerun.py`，不新增 R575：

- 冻结 R547 七个成员及参数；
- 使用两因子 `dividend_yield_absolute + atr_risk` 作为既有简化对照；
- 训练/验证使用 `label_end` purge；
- 主口径为 raw 与 size-neutral，行业中性只作敏感性；
- 同一 family 登记 4 项试验并统一 BH-FDR；
- recent 只披露；
- 统计门禁未通过时不得进入 `project_formal`，不得用 GBM 或调参补救。

复跑结论为 `rejected`：stable7 raw 和 size-neutral 的 validation IC 为负；incremental validation 未保持非负，且增量试验的全局 q 值超过 0.20。结果保留为负知识，未运行新的正式组合和 GBM 轴。

## 7. 历史证据修订

- R572–R574：新增 label amendment，保留原结果字节，声明正确候选标签；
- R526：新增 metadata amendment，纠正 4 个文件、13,320,498 bytes、424,200 membership rows 和 1,414 sessions；
- LHB/回购/大宗交易：旧 alt table 不覆盖；生成版本化事件 overlay，并进一步生成完整 `alt_hs300_v2_2026_11_30` 全表。共享研究 loader 在完整版本存在时优先使用它；25 个 P3 注册变体全部通过 parity，原表继续服务历史复现。`scripts/build_alt_factor_data_versioned.py` 可重放该版本化构建；
  - 2026-12-02 刷新后当前数据版本为 `alt_hs300_v3_2026_12_02`，v2 保留为历史快照；P3 parity 已在新版本和补充代码映射下重新通过。
- R572–R574 的 runner 字节未改写，不追溯伪造新结果。

## 8. 验收

- 数据 manifest、标签窗口、trial registry 和 formal evidence 均有单元测试；
- contract / conformance / asset ledger / P7 audit 通过；
- stable7 family 已关闭且 q/scope 可重算；
- 无 active_version、杠杆、订单、纸面目标或生产启用。
