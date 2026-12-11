# R666 510300 ETF 份额状态历史统计筛选设计

> 状态：设计草案，尚未冻结、运行或发布。本文件不创建 runner、预注册、结果或
> ResearchLedger 记录，也不授权任何组合 gate、订单或生产启用。

## 问题与边界

R661A 将 `ext_alt_hs300_etf_share_chg_1m` 处置为
`weak_diagnostic`，理由是该市场级字段没有可用的横截面 rank IC，保留用途仅为
`state_or_macro_diagnostic_not_candidate`。R587A/R587C 也已对 ETF 份额 conditioner
做过条件 IC 预审且没有 finalist；R665A 的信用利差市场状态同样在 train 阶段被拒绝。
因此 R666 不重复横截面因子检验，也不把 ETF 份额变化包装成选股 alpha，只回答一个
更窄的问题：

> 在固定 K7/R659A 曲线上，T-1 的 510300 份额月度变化高状态，是否对应更高的未来
> 20/60 日市场超额，并能在冻结 ERP/换手控制后保留正的 train 描述性增量？

本轮是 `statistical_screen`。唯一收益路径为已发布 R659A `p10_c3` full 2x manifest
的确定性只读 replay；新增正式回测为零。结果不是组合回测、成本后交易策略、前向 OOS
或因果证据，不生成 active 版本、订单、纸面目标、生产配置、数据采集或定时任务。

## 冻结数据与来源

- 本地扩展表固定为 `alt_hs300_v8_cutoff_2026_11_05`，行情和扩展数据截止日均为
  2026-11-05。读取必须显式调用
  `load_existing_market_factors(..., dataset_id=...)`，不得回退到其他默认数据集。
- K7/R659A 源 run 固定为 `backtest_runs/24ac4ccc15.json`，预期 manifest SHA-256
  为 `8bff69629e1e5f133cf1bf20a8eb1d8f5f437a41f3bc9525f410cbfde3ab3379`，
  预期曲线 SHA-256 为
  `670145bd5c24a2441f87092fd8ba38dd4277b2c0c3a2a6cfa854e33f6589ab48`。
  manifest 必须保持 `persistence=saved`、`lookahead=passed`、
  `execution_timing=passed`、截止日一致且 `max_exposure_pct=1.0`。
- 只读 replay 必须精确匹配源 manifest 的曲线 SHA、统计摘要和成交数；replay 自身
  不是新增正式证据，`new_formal_runs=0`。
- 因子固定为 `ext_alt_hs300_etf_share_chg_1m`。目录声明方向为 `high`，
  `pit_status=declared`、`future_data_status=clear`。这里的 `clear` 只表示现有未来
  数据审计通过，不证明历史发布 vintage 或真实时点可得性。
- 因子定义是 510300 当前月度份额快照除以上一月度快照减一，不是精确 30 个自然日
  变化。构建器在快照日后一个自然日生效，并对交易日期做 backward as-of join；
  快照最多向后携带 45 个自然日。设计检查时原始快照末值为 2026-10-16，生效日为
  2026-10-17，到截止日仅过去 19 个自然日，因此 2026-11-05 的字段值仍来自该快照。
- 预注册必须绑定：R659A 结果 sidecar、源 manifest/曲线、v8 config 与 timeseries tree、
  library manifest、因子构建器和加载器、R666 统计 helper 与其测试、本设计和执行计划，
  以及 R661A、R587C、R665A 的相关冻结结果 sidecar。字段指纹与输入哈希不匹配时
  fail-closed。

## 窗口与标签

- 统一窗口：
  - train：2022-05-05 至 2024-12-31；
  - validation：2025-01-01 至 2025-10-13；
  - recent：2025-10-14 至 2026-11-05；
  - full：2022-05-05 至 2026-11-05。
- 日度超额为同一交易日 K7 replay 日简单收益减去 HS300 日简单收益；不使用对数差、
  杠杆放大或复利近似。
- 标签固定为 20 与 60 个交易日，定义为 `sum(daily_excess[t+1:t+h+1])`。标签不得
  包含 t；任一未来日缺失或非有限则标签未知，不补零。
- 每个评估样本的决策日 t 和 `label_end` 必须同时位于当前窗口内。因此 train 末尾
  未满 20/60 日的前瞻标签、validation 末端以及 recent 末端都按同一规则剔除。
- validation、recent 和 full 只披露，不参与方向、阈值、状态、控制变量、horizon 或
  后续 gate 的选择。

## 固定状态

- 决策日 t 只使用 t-1 的字段值，以及截至 t-1 的过去 252 个交易行有效观测。
  252 个观测必须全部有限；不足时状态 unknown。
- 最新值为高状态当且仅当严格大于该 trailing median；严格小于为 low；等于中位数或
  缺失为 unknown，不强行归类。
- 方向固定为 `high`，与因子目录声明和经济解释一致：份额变化高于自身近期中位数为
  相对流入/份额扩张状态。不得因 validation、recent 或 full 结果反向。
- 该字段是月度快照的日级向后携带值，因此 252 日窗口内会有大量重复值。重复行只表示
  状态持续，不得宣称为 252 个独立月度观测；252 是预注册的日级状态窗口，不是独立
  样本数。结果必须另报窗口内最大连续未变 run、不同值的持久区间和状态切换数，作为
  陈旧度与伪独立风险披露，但不得据此在事后改写状态。
- `etf_share_chg_3m`、份额绝对水平和其他 ETF 不进入本轮；不搜索月度窗口、分位阈值、
  正负号或不同 ETF 池。

## 控制变量

固定使用 T-1 的以下扩展字段，且与状态使用同一条日级主轴：

| 控制 | 字段 | 理由 |
| --- | --- | --- |
| ERP | `equity_risk_premium` | 控制权益相对债券估值环境 |
| 成交额 HHI | `turnover_hhi_z` | 控制市场成交集中度 |
| HS300 换手率 | `hs300_turnover_z` | 控制市场换手/活跃度水平 |

控制变量不得替换、增加、按结果筛选或与标签同日使用。任一控制缺失时该行不进入控制
回归，保持 complete-case，不填零。条件摘要和非控制 HAC 仍按状态与标签的可用交集
计算，同时单独披露控制缺失数。

设计检查观察到：ETF 字段在 full 的 1093 个交易日、train 的 649 个交易日和
validation 的 186 个交易日均非空；三个控制在 train/validation 完整，但在 full
末尾有 14 个交易日缺失。recent 的 258 个交易日中 ETF 与 ERP 完整，两个成交额控制各有
14 个日期缺失。该项只是数据覆盖预检，不是条件收益结果。

## 统计口径

- 条件摘要：分别报告 high/low 样本数、标签均值、high−low 累计标签差及其按 horizon
  折算的日均差。少于每组 30 个可用标签时该项 fail-closed 为 `null`。
- 重叠标签：在完整有序状态序列上拟合 `label/h ~ const + high + T-1 controls` 的 OLS，
  使用 Bartlett Newey-West，lag 固定为 `h-1`。必须保留状态转移协方差，不能用分组
  SE 伪称 HAC。
- 无条件 HAC 额外报告 `label/h ~ const + high`，用于和条件摘要对账。
- 连续块置换：保持完整有序行网格和 horizon 大小的连续状态块，缺失标签仍留在原块；
  两个 horizon 的块长分别等于 20/60，seed=20261211，1000 次，双尾。无效置换必须
  fail-closed，不得把失败抽样算作支持。
- 控制回归至少需要 60 个 complete-case 观测。布尔、null、NaN、Inf、整数溢出或派生
  非有限值均拒绝，不得静默转成 0。
- 单一候选只预声明两个 horizon；不做 BH 宣称、不扩展阈值网格。HAC 和置换 p 值只作
  描述性不确定度，不是单独准入或因果证明。

## Train-only 处置

train 只有在 20 与 60 日两个 horizon 同时满足以下条件时，才允许结论 `watch_only`：

1. high−low 条件累计差严格为正；
2. 控制回归的 high 日系数严格为正；
3. 无条件 HAC、块置换和控制回归均可计算。

任一可计算统计存在但整体条件不成立，结论为 `rejected`；所有关键统计都不可计算时为
`inconclusive`。不因 p 值、单月收益、单一回撤、bootstrap、集中度或 recent 表现单独
否决或晋升。

若 train 支持，也只允许把 ETF 份额状态保留为 watch candidate，并另写设计、另做预注册
后最多检验一个固定 `state_gate_0p5` 组合诊断；不得在本 runner 内动态仓位、搜索阈值或
继续同一轴后缀。若 train 不支持，保留负知识，不自动反向、不重复横截面 IC、不尝试
`etf_share_chg_3m` 或阈值后缀。

## 标准验证与发布

- 本轮无新组合路径、无 gate、无参数搜索，因此 `metrics.standard_validation` 必须
  显式给出 `gbm=not_applicable` 与 `parameter_mc=not_applicable` 原因；不得伪造
  GBM/MC 通过。若后续执行 state gate，标准验证按其研究类型重新判定。
- 在计算任何真实条件统计前，先冻结 runner、统计 helper、设计、计划、数据树、目录和
  源证据哈希，生成不可覆盖预注册与 sidecar。预注册冻结后任一绑定字节变化都必须新开
  amendment，不得改写本设计或 R666 原资产。
- 结果只能新增 JSON/Markdown 与 sidecar，并写入 append-only ResearchLedger。
  envelope 必须包含 `formal_evidence=null`、`source_result_hashes`、
  `known_limits`、`negative_knowledge` 和 active/order/paper/production 全部关闭的
  `output_policy`。
- 只使用截至 2026-11-05 的本地历史数据；不联网、不采集、不同步、不新增定时任务。

## 已知限制

- 固定当前 283 只 HS300 成分池存在幸存者偏差，`historical_pit_claim=false`。
- 510300 份额快照没有发布 vintage；快照日加一日生效是冻结的工程约定，不等于已证明
  当时可得。T-1 对齐不能复原供应商修订或公告延迟。
- 45 天 backward carry 允许陈旧快照继续形成状态；必须披露末次更新年龄和连续未变
  run。陈旧度不能被条件收益结果反向调参。
- 510300 只是单一大盘 ETF 代理，份额变化可能受申赎、基金行为或披露口径影响，不等同
  全市场资金流、北向资金或可交易资金流 alpha。
- 日级重复月度值带来序列相关和伪独立风险；HAC/连续块置换只缓解披露问题，不证明
  独立样本、因果或前向 OOS。
- 两个成交额控制在 recent 末尾缺失 14 个交易日，complete-case 回归会缩短 recent
  样本；不得回填或为了结果扩大控制数据来源。
- 只读 replay 复用既有 K7 曲线，不重新生成正式回测；任何 gate 的成交、成本、T+1、
  涨跌停和 2x/3x 成本表现都尚未被本轮检验。

## 验收重点

- 合成序列验证 T-1、252 样本边界、中位数 tie、缺失不补零、月度重复值持续性和前缀
  不变性。
- 验证 20/60 标签严格为 `t+1..t+h`、不含 t、完整 h 个有限值，且 `label_end` 不越窗。
- 验证控制变量只取 t-1、complete-case 不填零、布尔/非有限/溢出 fail-closed。
- 验证完整状态序列 OLS-HAC 包含转移协方差，块置换长度分别等于 horizon 且 seed 可复现。
- 验证只读 replay 的 manifest、曲线 SHA、stats、成交数与 R659A 已发布证据精确一致。
- 验证 train-only 处置不会读取 validation/recent/full 做回选；`new_formal_runs=0` 且
  active、订单、纸面目标和生产启用全部关闭。
- 运行 R666 定向 pytest、Ruff、三项研究审计、合同测试和 `git diff --check`；若任何源、
  数据、目录或 helper 哈希变化，发布失败并保留不可变 attempt。
