# R809 严格过去 R775＋资产周转率修正实验设计

**状态：设计草稿；未冻结预注册、未运行、未产生收益结论。** 本文不是可执行预注册，不授权收益计算、账户、订单或模拟盘。2026-12-19 只读检查时，scripts、backend/tests、docs 和研究证据目录未发现 R809 占用；真正立项前仍须重新核对。

## 本轮实现检查点（未合入的预检草稿）

工作区已新增 R809 runner 和必要测试，但尚未提交/推送代码、未创建 canonical 预注册，更未计算收益。主代理复核运行：R809 与 R794/R808 相关聚焦测试共 20 passed（其中 R809 为 12 项），适用 Ruff 与 `git diff --check` 通过；metadata design-check、真实本地输入 schema-preflight 通过。已有 preflight 用 R803 `gate_new`、R802 纯评分叶和原资产周转率公式重建两列，按 prepared 矩阵实际日期/股票轴检查数值及 NaN mask 相等；full 覆盖只统计冻结 full 区间。schema 通过不等于正式实验就绪。

**尚不能冻结/运行，不能宣称全部收口：**

- 当前草稿仍继承 R794 的 `diagnostic_simulation` 与 `standard_validation=not_applicable`，不满足新正式组合研究所需的 `project_formal` 标准回执；必须复用现有验证模块提供 GBM 至少100路径、既定场景/相关性/成本及真实图表回执，不能改标签冒充完成。当前 run 在任何 matcher/发布前硬拒绝。
- 当前 seed 仅准备 train/validation/recent/full 四个外窗；f1/f2/f3 三折准备、24条执行配置及全部实际信号/回测绑定尚未验收。不能把四窗 schema-preflight 描述为七窗正式实验完成。
- canonical 文件不存在；`--freeze-preregistration` 目前只读校验已发布 canonical，不负责生成它。审计声明虽已指向拟定 docs 路径，但缺正式文件时仍应拒绝。代码草稿在上述缺口完成前不作为可运行收益 runner 提交验收。
- 原字节副本 helper 只在临时目录测试；正式物化仍需独占/原子写和路径边界验证。不得让尚未验证的 helper 进入正式 data 写入。

此检查点说明预检进展与下一步缺口，不将未推送草稿当作冻结证据；已有正式 R807/R808 字节不变。

## 问题与优先级

R808 仅重放共享市值过滤等当前代码修复条件下的原 R794 定义。其评分仍沿 R794 → R775 → R768/R769 → R715 使用原全训练中位数宏观校准，并没有接入 R707 严格过去阈值。因此 R808 的 full 2x 年化约 25.50% 不能称为宏观前视修复后的收益。

[R804C](2026-12-18-r804c-impact.md)的严格过去 R775 年化约 16.742%，但该轮没有重建 R794 资产周转率组合，不能直接外推。若继续评估 R794，先回答这一已知方法修正的影响，比新增同轴因子或权重变体更优先。本文不预设修正后收益方向，也不以验证转正作为修复验收条件。

## 预注册发布位置冲突与拟议方案（尚未实现/验证）

CONTRIBUTING.md 禁止提交 data/ 运行时用户数据；research-goal.md 要求收益运行前冻结、签署提交、推送并核对预注册。拟将权威、机器可读且通过 ResearchPreregistration schema 校验的 canonical JSON 放到以下受版本控制路径，并提交同路径的 SHA-256 sidecar：

    docs/research-audits/2026-12-19-r809-strict-past-asset-turnover-design_preregistration.json

### 冻结审查步骤

1. 先提交并推送 runner、设计和测试代码；确认本地 HEAD 与 origin/main 一致。runner 本身不得包含依赖预注册字节的自哈希常量，预注册中的 runner_sha256 绑定已推送 runner。
2. freeze 命令只把待审 payload 写入系统临时路径，调用 ResearchPreregistration.model_validate_json/model_validate，并校验 R630、父证据、数据/代码/runtime/matrix bindings。此阶段不调用 matcher、收益、IC，不发布结果，不覆盖冻结文件。临时 payload 交人工审查。
3. 审查通过后，把完全相同的 JSON bytes 和标准 SHA sidecar 写入上述 canonical 路径；复核 schema、研究身份、run count、父子 hash 与 sidecar。将 JSON、sidecar 用 DCO 签署提交并推送。通过 git show HEAD:<canonical path> 及 HEAD 中 sidecar 验证推送字节，再用 ls-remote 确认远端 main 指向该 HEAD。
4. 运行守卫从 HEAD 读取 canonical bytes/sidecar，确认工作区与 HEAD 完全相同、schema/研究ID/runner/计划/父证据/参数均匹配，远端包含同一 HEAD。任何设计或字节变化须新研究身份和新预注册，不原位覆盖。

### schema 与 publisher 的边界，以及最小薄 runner 适配

ResearchPreregistration Pydantic 模型校验 payload 内容，本身不限制文件目录。但现有 publish_research_artifacts 不能直接用 docs 路径：它从 preregistration_path 读取 JSON/sidecar，用该路径的 parents[3] 推导 repository root，并由 _result_targets() 把 result/Markdown 写在预注册旁边。docs/research-audits 路径不满足这个现有布局约定。

无需修改共享模块，R809 薄 runner 可在正式 run 阶段适配：先验证 HEAD、远端、canonical sidecar/schema；检查本地 data/factor_research/research/ 下预注册副本及结果、报告、attempt、attachment 目标均不存在；再以 git show HEAD:<canonical path> 取得原始 bytes，原样物化至 data/factor_research/research/r809_strict_past_asset_turnover_preregistration.json，并生成标准 sidecar。断言 data 副本 SHA 与 canonical bytes/sidecar 一致，再以副本路径调用现有 publisher。由此 parents[3] 回到仓库根，result/Markdown/attachments 和 ledger 仍按既有机制只落本地 data。副本、结果和 ledger 不提交。

publisher 校验的 prereg hash 必须等于 canonical SHA；物化副本任何字节差异、sidecar 不符或路径/identity 不符均 fail closed。该方案不改共享 schema、publisher、ledger 或历史证据。当前代码尚无此 canonical-to-data adapter，须由 R809 薄 runner 增加适配及测试；本文仅说明技术上可行的接线，不能声称已经实现或验证。

### 失败闭锁

- runner/设计/测试未先推送，或远端 HEAD 不匹配：不 freeze、不运行。
- 临时 payload schema、假设、父证据或数据/runtime/matrix binding 校验失败：不写 canonical 文件、不运行。
- canonical JSON/sidecar 未人工复核、DCO 提交并推送，或工作区 bytes 与 HEAD 不同：拒绝运行。
- runner、计划、prereg、父结果/预注册或副本 SHA 任一不一致：拒绝运行。
- data 目标有既存文件、符号链接、部分旧输出，或无法证明不会覆盖：停止，不迁移、不覆盖。
- 网络不可用，无法核对远端：本地提交不视为推送确认，不运行。
- design/freeze 路径触发 matcher、收益、IC、账户、订单或 publish：验收失败。

这只是待审设计；方案尚未实现、未通过测试、未冻结、未运行。禁止静默提交 data/、绕过推送确认或将摘要冒充 canonical 预注册。

## 拟固定的单一实验

- 对照：R707 严格过去阈值下的 R775；候选：同一对照＋原 `asset_turnover_ttm` high、raw、weight=0.05。
- 保持 R775 两腿各半及原配对；不调整宏观窗口、资产方向、权重、残差化、行业中性或持有期。
- 固定 R630 冻结 283 股票池，历史截止 2026-11-05；沿用原窗口、费用、排名、持仓、行业候选上限、止损、缺值规则与次日开盘执行。
- 预计沿用原 24 条路径：两个组合各 12 条（2x 的 f1/f2/f3/train/validation/recent/full，3x 的 train/validation/recent/full，5x 的 full）。最终预算以正式预注册为准。
- 训练选择和验证职责沿用原方案，validation/recent 不用于新回选。R808 仅作已知原评分定义的条件性历史参照，不要求新实验复现旧收益。
- 不扩展完整新旧宏观×撮合×成员收益网格，不联网、不采集、不定时、不加杠杆、不做空、不创建目标、账户或订单，保持 `active_version=null`。

## 可复用的最小接线（尚未实现）

### 严格过去评分

复用 `preflight_r802_signal_equivalence._runtime`，由 `preflight_r803_real_inputs._load_inputs` 装配本地输入，调用 `_gate_frames` 并只取 `gate_new`。该分支使用 R707 `trailing_t1_states` 的过去 252 个有限观测规则。随后复用 R802 的 `_raw_inputs`、`materialize_scores`，得到严格过去 R768/R769/R775 评分。不得另写一套经济公式。

不要直接调用 R804C `prepare()` 或 R802 `prepare()`：这些入口会重建并校验旧冻结矩阵/runtime binding；当前市值过滤修复后，旧绑定不匹配应继续 fail closed，不能改旧哈希迎合新代码。这里只复用它们已有的纯评分叶及输入装配能力。

### 原资产周转率

复用 `research_r787_asset_turnover.load_factor_panel("asset_turnover_ttm")`、R794 原高向横截面排名和 `asset_blend_score`。保持金融行业排除及原缺值分支：资产因子缺失时保留严格过去 R775 对照分，不填零。

### 矩阵、回测与发布

参考 R808 已验证的 R630 sidecar/父子证据校验重建冻结 300/283 名单，不依赖可变 current-members 缓存。以当前共享服务准备矩阵，所有窗口同时写入新的对照与候选分数，并重新绑定当前 runtime、矩阵和评分指纹。

可沿用 R794 的 `_base_module`/`_module`、R717 `formal_runs`/`analyse`、R794 `_study` 及现有正式 manifest、标准验证和 ResearchLedger 发布链，仅新增本轮薄 runner 与必要测试。具体 prepared/loaded 适配仍待实现前验证。若借旧 loaded 作为几何种子，必须替换相关 R768/R769/R775 评分与绑定，禁止旧对照、旧候选或旧 score binding 残留进入运行。不能因为函数名或设计草案就假定新入口已经存在。

## 实现前和正式运行前的验收需求

1. 先复审并实现上述 canonical 方案的薄 runner 适配与测试，验证 publisher 的父目录和相邻产物约定；旧冻结文件原字节不变。
2. 检验 R630 名单/轴及全部父证据 sidecar、父子 SHA；283 轴与当前 raw_close 市值过滤必须一致，不能降低池要求。
3. 新对照评分与 R803 纯评分叶输出相同；固定五截点进行 prefix 数值、有效/缺失掩码检查。此检查不等于独立 PIT 证明。
4. 覆盖 R775 两腿单边缺失、双缺失，资产缺失保留对照，以及矩阵内所有窗口实际使用新对照/候选的测试；不能只检相关性。
5. 验证当前配置、矩阵、runner、计划、数据及 runtime 绑定；24 条路径具有唯一 run ID，拒绝覆盖已有输出。
6. design/freeze 路径不得触发 matcher、收益、IC、账户、订单或研究结果发布。收益运行必须在 canonical 预注册/sidecar 提交推送、远端核验且 data 副本 SHA 一致之后，并遵循上述闭锁。
7. 聚焦测试应覆盖新增 R809 及相关 R803 real-input、R794/R808 复用边界；执行适用 Ruff、合同审计和 `git diff --check`。尚未执行这些新增测试，不写成已通过。
8. 完整披露全部冻结窗口及成本的收益、超额、回撤、风险补偿和验证状态；无论正负均留档，不修改原选择标准，不自动晋升或模拟绑定。

## 不能消除的历史限制

“严格过去”仅指宏观阈值不使用之后的训练观测，不等于整个策略已达严格 PIT。原宏观配对曾使用验证信息，宏观数据仍为 reconstruction_proxy；财务历史修订、行业映射、固定池幸存者偏差和重复检验问题均保留。本轮拟按原定义复用资产周转率，不能据此声称其所有组成分量的历史可见时间已独立证明。

即使后续该实验完成，也不自动形成独立样外确认、可绑定 Alpha 或模拟盘准入。是否迁移、无订单观察或账户模拟，必须按当时研究规范、实际可运行版本与用户授权另行评估。
