# R806 市值过滤共享逻辑修正说明（追加，2026-12-19）

本文件仅追加说明，不修改 R806 冻结报告、原始输出或 ResearchLedger #497。

## 发现与修正

R806 原审计正确指出普通历史矩阵以复权 `close` 乘 `total_shares`，但共享过滤器随后被改为使用 `raw_close`。独立审查发现修正范围仍不完整：`float_cap` 仍采用复权价；每日 `StrategyEngine` 字段计划在仅启用流通市值时未请求 `raw_close`；显式存在的无效 raw 价/股本可能在矩阵路径或 Polars 路径中通过过滤。现统一总市值及流通市值使用 raw close（缺字段时不回退到复权 close），并在启用市值过滤时拒绝非正/非有限价格、股本和市值。进一步审查发现 configured cap 条件下全缺股本也会跳过筛选，构成 fail-open；现将矩阵与 DataFrame 路径统一为缺字段、全缺或单行无效均 fail-closed。ETF/其他非股票仍由既有 asset-type sanitizer 在进入该过滤前中和股票专属市值界。

同时，R806 的 `shared_close` 与 `raw_close` 在上一轮代码修改后已从同一数组取值，原“raw/shared 差异”诊断会恒为零。脚本现将该字段改为：独立按 raw 价、股本和上下限构造预期 mask，与真实共享 mask 对比；新增测试注入错误共享 mask，证明差异可被发现。

## 验证边界

截至本追加说明：

- 70 个市值过滤、R806 预检、字段计划、ETF 中和、矩阵缓存定向测试通过；
- 原 R806 脚本尝试仅写 `/tmp`，但在准备输入时由冻结的 R804C 预注册 binding guard 报 `binding drift`，未生成修订后的 R806 对照报告；后续必须使用单独版本，以 R630 冻结成员输入而非可变 current-members cache，显式区分旧“缺股本跳过门槛”基线与新 fail-closed 共享过滤。
- 因此旧报告中的 7 窗零信号差异只代表旧共享过滤代码，不能推断修正后口径仍零影响。不得重写 R802/R806 冻结结果，也不得以本次测试替代影响测量；如需更新数值，须按研究规范预注册新的诊断/复验路径并满足共享 runtime binding。
- 本次没有运行收益、IC、matcher、paper account 或真实行情采集。

R630 冻结预注册包含300成员名单、283 selected名单及coverage表，可作为新的只读影响诊断输入，但不代表恢复了原 current_members 文件字节。R630/R804C旧runtime guard会因当前共享代码变化拒绝复用旧身份，新的诊断必须将当前源码指纹显式绑定，并继续验证其余历史数据和回测输入。完整影响范围仍未确认，R802/R806影响评估保持未完成状态。由于 `matrix.py` 字节变化，旧 runtime fingerprint 的 fail-closed 拒绝属于预期保护，不得改写冻结哈希。
