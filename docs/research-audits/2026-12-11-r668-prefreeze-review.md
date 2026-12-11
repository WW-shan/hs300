# R668 冻结前 DeepSeek 审查与主代理核验

## 范围

- 对象：R668 未冻结 runner、纯评分/选择 helper、回归测试、固定 v8 因子集与本地 R659A/R657A/R661A 输入链。
- 类型：`diagnostic_simulation`，只用截至 2026-11-05 的本地历史数据；24 条新正式回测与 12 条基线 replay 尚未执行。
- DeepSeek `r668_prefreeze_code_review` 只读审查，不运行回测、不改文件；主代理独立复现并验证其发现。

## 审查发现与处置

1. P1：样本与基线 replay 曾通过 R664 的全局绑定，不能证明使用 R668 prepared matrices。
   已改为 R668 自有样本/replay，使用 R668 binding，显式 `hs300=False`，逐窗口签名校验。
   R659A 上游源键固定为 `p10_c3`，R668 内部基线键保留原 R659A p10/c3 变体；显式映射并校验 12 条源记录。
2. P1：`_aggregate_incremental_fold_point`、`performance_analysis` 与 `dispositions` 曾读取 R664 注册表。
   已改为 R668 自有三个变体聚合、收益风险画像与处置；用禁用 R664 注册表的回归测试验证。
3. P1：标准验证图和选择口径曾混入 R664 字符串、8 变体与旧规则。
   已改为 R668 三变体网格、R668 三图附件、真实曲线 moving-block bootstrap 和 canonical protocol。
4. P2：回放 SHA 字符串曾被要求布尔 `True`；attempt/publication 曾写入旧 R664 身份。
   现只要求四个具名布尔检查，SHA 另作字符串证据；attempt 与 ledger operation 均使用 R668 身份。
5. P2：正式结果回执与保存清单证据未完整互查。
   `_record_formal_run` 现校验 saved/lookahead/execution-timing、manifest SHA、run id 及逐项执行配置。

## 主代理实测

- 真实 prepared 矩阵：raw/residual 覆盖率均 1.0，基线重构最大误差 0，固定 283 个符号。
- score fingerprint：`275ff54d22f4dffd523f2841af98ddb5107be91357b462952632474732656277`。
- 预注册模型校验通过：`portfolio_binding_required=true`，`gates.known_limits` 非空，辅助模块 SHA 绑定。
- 非证据基线 validation/2x 样本通过曲线 SHA、stats 和交易数精确重放；raw/residual 样本均通过准备矩阵签名。
- 三个样本均未保存正式证据或 manifest，未发布结果；当前成分缓存前后 SHA 均为 `45b6540f44e49708a79593a98ada97c9af1bbc4b3efed50d9e26502bd8897b66`，mtime 未改变。
- 41 个聚焦测试通过，Ruff 通过。所有已冻结 R664/R667 runner、预注册、结果和 Markdown 均未修改。

## 边界

本文为预冻结审查记录，不是结果或 alpha 证明。冻结前 DeepSeek 最终复审和主代理 git diff 复核完成后，
才允许生成不可变预注册；任何后续科学或 runner 字节变化必须保留失败并另开恢复编号。
不得启用 active、订单、纸面目标、生产、网络采集或定时任务。

## 最终复审关闭

DeepSeek `r668_final_prefreeze_review` 对最终 runner SHA `d1f722636a0c0d79f85566e521c3c745a5a92591dba5a88563b0324834224bf8`
和 scoring SHA `6680e67342ef29701fe87f6f3de9c139352b5bea123fefa1df731fecdf0a268d`
独立只读复审，确认无剩余 P0/P1/P2。主代理接受关闭，但完整后端测试单独记录，不能由聚焦测试替代。

- 当前 `runtime_version()` 的 code SHA 与全部逐文件哈希，在预注册生成和 preflight 均与冻结绑定精确比较；变化 fail-closed。
- R661A result/preregistration/Markdown/runner 四类文件均有固定预期 SHA；前三种 sidecar 同时校验。
- Pareto 的 MDD/mean-Sharpe 缺失、NaN、Inf 均不合格；manifest 的 `hs300/window/cost/scoring` 错误有直接拒绝测试。
- 审查者独立执行 R668 runner/scoring 聚焦测试 32 passed、Ruff 与 diff 检查；主代理联合合同/卫生测试 75 passed、1 个既有本地快照 skip。
- 首次完整 pytest 暴露 `tests/fixtures/r667_frozen_screen_test.py` 被误收集；已恢复原 fixture 路径/字节，仅在 conftest 精确忽略收集。完整测试结果不提前宣称通过。
