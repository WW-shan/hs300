# R672 低偏度储备组合诊断执行计划

## 统一架构

复用 R659A/R657A prepared score、R664/R668 的正式回测与 replay、R661A 因子面板、
现有 `research_ep_gated_v1` 因子集和 ResearchLedger。R668 冻结文件字节保持不变；R672 在运行时
适配共享函数的常量与研究定义，执行、replay、风险画像、因子集和证据发布仍走现有链。
R672 薄配置负责候选、rank-core residual、收益优先 protocol 和确认语义。不新建评分/回测/因子库/工作台。

## Task 1：评分与选择纯函数

- DeepSeek 只负责必要测试，主代理审查实现。覆盖 low rank、tie、null/NaN/bool、源零、
  n<30、rank-core OLS 截距/正交/残差 rank，以及 raw-core 不得冒充。
- 固定恰好两个 0.05 备择，24 新+12 replay；无 blend、方向、权重、期限、状态网格。
- train 两项正收益资格先于三维 Pareto；最低折 Sharpe 只披露。覆盖负收益无赢家、
  单折负 Sharpe 不否决、缺失不补零、稳定 tie-break。
- validation 只有绝对超额和增量均正才 confirmed_positive；无 winner 的诊断网格
  不等同于确认。

## Task 2：因子集与薄 runner

- 新建 v9 注册器/测试，parent=v4、watch-only、fixed_r661a_283、watch head 不动、
  active=null，分别绑定 catalog/resolver 定义与 R661A/R671A2/R249/R261/R663。
- 新建 R672 薄 runner/测试，绑定输入树、矩阵、score、运行时、spec/plan、R662R5/
  R663C/R664B/R668 的选择协议负知识。
- design/dry/preflight 不读候选组合收益；冻结前不运行正式 IC/组合统计 smoke。
- 复用共享 `_run_window`、base replay、风险画像、参数图和发布函数，禁止复制一套
  平行工作台。运行既有 R668 回归以证明共享扩展不改变默认行为。

## Task 3：冻结与历史回测

- 先 signed commit/push 设计、实现和审查结果，再单独冻结预注册并 signed commit/push。
- preflight、非证据 base/candidate sample 通过后才运行 24 条正式历史回测与 12 条
  base replay；不根据 validation/recent 回选，不用 full 替代 train。
- 所有 manifest saved/lookahead/execution timing 通过；base replay 非空精确匹配。
  失败保留不可变 attempt 和已观察 manifest，不改预注册或临时加参数。

## Task 4：发布与下一轮

- 主代理独立复算三折收益资格/Pareto、至少一条新 run 和一条 base replay；DeepSeek
  复核 raw/rank-core/选择/确认语义，未返回或密文未读不冒称通过。
- 发布结果、Markdown、参数/Pareto/bootstrap 图、sidecar 和 ledger，更新研究史。
- 跑定向/全量后端、Ruff、既有研究审计、ledger evidence、diff check；等待所有
  子代理结束，signed commit/push。
- 无 winner 停止低偏度同轴；有 winner 仍不激活，下一步仅做机制归因或独立历史
  数据确认，不扩同轴权重/期限/状态后缀。
