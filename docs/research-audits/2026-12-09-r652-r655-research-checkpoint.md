# 2026-12-09 R652–R655 研究检查点

## 结论

- **R645 K6/w1.5 仍是高收益主研究候选**：全窗 2x 年化收益 19.22%、年化超额 18.91%、MDD -19.90%，风险由收益补偿充分；不按月盈利做硬淘汰。
- **R649C/R653A K7 锚点**：全窗 2x 年化超额 16.86%、MDD -17.75%，14 项历史检查通过。R653A 的 K/权重大网格未产生超过 R649C 锚点的全窗点。
- **R652A 旧因子再利用**：12 个变体全部保留处置。`cash_quality_residual_w0p10` 相对 K7 底座全窗超额 +0.21pp、MDD 改善 0.43pp，但 validation 年化超额 -4.98%，只能保留为平衡/状态化候选。
- **R654 EP 残差组合**：96 条正式历史回测完成。两个底座均在三折训练选择原始 EP，而非 EP residual 或 50/50 混合；EP 残差显著降低核心相关（0.710→0.185）但损失收益。K7 的 `ep_mix50_cq_w0p10` 全窗超额 18.68%、MDD -13.83%，但 validation -4.98%，不追高、不替代 EP raw。
- **R655 状态化实验工程未收敛**：低成交额与 Merton 的固定 T-1 状态设计、prepared 与 12/12 基座曲线复用均已通过；但 R655C–H 执行适配器连续在预注册生命周期、评价年化函数和 runner 哈希归属上失败。R655G 曾完成 36 条新回测，但结果未发布，因此不得晋升、不得称为有效状态因子结论。原始尝试链已归档在 `2026-12-09-r655-adapter-chain-failures.json`。

## 因子库处置

- 当前 research-only 因子集仍为 `research_ep_gated_v1`，状态 `watch`，`active_version=null`。
- EP raw 保留主 alpha；EP residual 保留正交化候选；cash-quality 0.10 保留状态化候选；cash-quality 0.25/0.50 保留为后续可重启候选。
- low_amount/log_amount 视为同一方向轴，不重复入库。
- Merton、low_amount20、短期风险反转等旧因子不删除；未获 state 增量前只作 `watch_stateful`/`reserve`。

## 下一步

1. 停止 R655 适配器后缀扩张，另起**单一干净历史 runner**，直接复用 R654 已验证的执行/评价/发布函数，不跨模块重定向 `__file__`。
2. 在新预注册中只测试 R655 的 4 个冻结变体，明确 base 12 条复用与 36 条新 run；先完成 1 条非证据 diagnostic run，再整批执行。
3. 用户偏好仍是高收益优先、允许风险提高；只报告收益是否补偿风险，不用月度/季度亏损或 bootstrap 正收益概率一票否决。
4. 不联网补数、不做前向采集、不定时任务；固定当前成分池的幸存者偏差继续披露。

## 2026-12-10 R656A 只读归因

R655G 的 36 条未发布回测已按 `created_at=2026-12-09T15:42Z`、score field 和冻结配置精确识别，未混入 R655E 的 9 条诊断或 R655H 的 36 条重复执行。

- 三个状态变体全窗 2x 均弱于 R653A base：低成交额 15.86%、MDD -20.73%；Merton 15.08%、MDD -19.07%；组合 16.03%、MDD -22.10%；base 17.19%、MDD -17.75%。
- 训练选择仍是 `base_ref`。Merton 在近期窗口有 +0.77pp 收益改善，但没有训练期支持，不能追高或晋升。
- R656A 结论：`state_conditioned_variants_fail_to_improve_base`；状态因子标记 `state_tested_not_promoted`。
- 原始归因：`data/factor_research/research/r656a_state_conditioned_attribution_result.json`。
- 正式 envelope：`data/factor_research/research/r656a_state_conditioned_attribution_envelope_result.json`。

### 2026-12-10 R657 因子集 v2

`research_ep_gated_v1@v2` 已登记 `uf_cash_quality` high 方向、weight 0.25、membership `watch`、`research_only=true`。v1 字节与内容哈希保持不变；head 为 watch，`active_version=null`。R657 只计划新增 K6 底座上的 cash-quality 0.10/0.25 共 24 条回测，并复用 R645 K6 base 与 R652A K7+cash0.25 各 12 条。

### 2026-12-10 R657A K6 cash-quality 正式结果

R657A 实际新增 24 条正式回测，复用 R645 K6 base 12 条和 R652A slot E 12 条，共 48 条证据；prepared、48 条 manifest、24 条复用曲线 replay 全部通过。

| 变体 | full 2x 年化 | full 超额 | MDD | excess Sharpe | validation 超额 |
|---|---:|---:|---:|---:|---:|
| K6 base | 19.22% | 18.91% | -19.90% | 1.187 | +0.27% |
| K6 cash 0.10 | 16.97% | 16.63% | -16.82% | 1.025 | -4.98% |
| K6 cash 0.25 | **21.45%** | **21.16%** | **-15.24%** | **1.297** | -4.53% |
| K7 cash 0.25 | **22.17%** | **21.89%** | **-13.21%** | **1.351** | -4.90% |

训练三折收益 Pareto 前沿为 K6 cash0.25 和 K7 cash0.25，最终选中 K7 cash0.25；validation confirmation=false，未回选。K6 cash0.25 相对 K6 base 年化超额增加 2.25pp、excess Sharpe +0.111、MDD 改善 4.65pp，保留为高收益候选。因子状态仍为 watch/research_only，active_version=null。

### 2026-12-10 R658 高收益归因

R658 对 R657A 的 `base_k6`、K6 cash-quality 0.25、K7 cash-quality 0.25 做了 6 次确定性曲线 replay，6/6 curve SHA、stats、trade_count 与已发布结果逐位一致；新增正式回测 0 条、run_id 0 个。

- 全窗集中度较低：K6 cash0.25 symbol top1=5.42%、top5=23.51%、HHI=0.0269；K7 cash0.25 top1=5.56%、top5=24.07%、HHI=0.0281。
- validation 集中度显著升高：K6 cash0.25 symbol top1=20.45%、top5=63.39%、HHI=0.1048；K7 cash0.25 top1=20.42%、top5=63.27%、HHI=0.1045，且只有 40 笔交易。
- K6 cash0.25 的 2025 全年超额为正（+0.66pp），但 validation 子窗为 -3.35pp；K7 cash0.25 的 2025 全年超额为 -6.95pp、validation 子窗为 -3.62pp。
- 全窗最大回撤仍未在数据截止前恢复：K6 cash0.25 从 2025-11-19 峰值到 2026-06-30 谷底 -15.24%；K7 cash0.25 从 2025-11-13 到 2026-06-30 -13.21%。
- 结论：收益分散度合格，但 validation 与当前回撤集中度偏高；保留 K7 为高收益首选、K6 为平衡高收益候选，状态仍 watch/research_only，`active_version=null`。

### 2026-12-10 R659A 执行风险预算

R659A 只改变 K7 cash-quality 0.25 的 `max_positions` 与 `industry_cap`，新增 36 条、复用 12 条，共 48 条正式证据。train 三折收益 Pareto 后选中 `p15_c3`；validation 年化超额从 `p10_c3` 的 -4.90% 改善到 -0.95%，确认通过，未回选。

| variant | full 2x 年化 | 超额 | MDD | excess Sharpe | validation 超额 | symbol top1/top5/HHI |
|---|---:|---:|---:|---:|---:|---|
| p10_c3 | 22.17% | 21.89% | -13.21% | 1.351 | -4.90% | 5.56% / 24.07% / 0.0281 |
| p15_c3 | 20.32% | 20.02% | -12.36% | 1.299 | -0.95% | 4.60% / 18.85% / 0.0206 |
| p10_c5 | 19.42% | 19.11% | -14.19% | 1.153 | -4.80% | 7.40% / 27.38% / 0.0325 |
| p15_c5 | 17.26% | 16.93% | -13.61% | 1.069 | -5.57% | 4.07% / 17.63% / 0.0207 |

p15/c3 相比 p10/c3 牺牲约 1.85pp 年化收益，换取 0.85pp 的 MDD 改善、3.95pp 的 validation 超额改善和更低的单票集中度。p10/c3保留为高收益首选，p15/c3保留为高收益风险预算候选。因子集 `research_ep_gated_v1@v3` 登记为 watch、research_only、`active_version=null`。v3 原始字节保持冻结；2026-12-10 通过标准 `FactorSetStore.create_version` 发布 `@v4` watch head，仅修复 resolver 注册后的成员定义指纹合规差异，研究语义不变。

### 2026-12-10 R660 执行预算归因

R660 只读复用 R659A 已发布结果，不新增回测、不创建 run_id。

- p15/c3 相对 p10/c3：full 交易数 209→314，symbol top1 5.56%→4.60%，top5 24.07%→18.85%，HHI 0.0281→0.0206；validation symbol top1 20.42%→11.63%，top5 63.27%→43.02%，HHI 0.1045→0.0598。
- 行业集中度只部分改善：full industry top5 78.75%→66.36%、HHI 0.1671→0.1356，但 industry top1 26.12%→28.08%，说明改善不是单纯由行业上限带来。
- full MDD -13.21%→-12.36%，p15 的最差回撤在 2026-10-08 恢复、峰谷后 66 个交易日；p10 到数据末端仍未恢复。
- 代价：full 2x 年化收益 22.17%→20.32%（-1.85pp）、excess Sharpe 1.351→1.299；validation 年化超额改善 +3.94pp，但仍为 -0.95%。
- 决策：绝对收益目标继续以 p10/c3 为高收益首选；p15/c3 只作回撤敏感条件候选，不晋升、不激活。
