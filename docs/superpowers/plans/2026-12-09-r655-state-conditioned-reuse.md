# R655 状态化旧因子再利用：盘点与最小历史实验 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 只做一次最小、可复现的 train-only 状态化历史实验：在 R653A 选中的 K7/w1.5/p10/cap3 底座上，最多保留 **2 个与 EP/cash_quality 不同的信息轴**，验证流动性折价与 Merton 违约距离是否只在预先固定的 T-1 状态下提供增量。

**Architecture:** 复用 R650A/R649C/R652A 的评分、残差、三折、NW20、gate、风险收益与发布框架；只新增 3 个状态变体，base 复用 R653A 已发布 9 outer + 3 fold runs。状态阈值预先固定为 0.50/0.0，运行时只做 T-1 shift，不使用未来信息。

**Tech Stack:** Python 3.12、Polars、NumPy、项目 ResearchPreregistration / ResearchResultEnvelope / publish_research_artifacts / StrategyBacktestService.run_with_evidence().

**Spec:** `docs/research-standard.md` §1.1；R632B、R634A、R652A、R653A 冻结结果。

---

## 0. 结论先行

**证据支持一次最小状态化实验，但不支持扩大状态网格。**

- R652A 已对 8 个旧因子做过真实 153-run 组合诊断；其中 `uf_low_amount_20`、`uf_merton_dd` 是仅有的两个“方向明确、残差后仍有正 full、validation 未完全失效、与 EP/cash_quality 不同”的候选轴。
- `uf_low_amount` / `log_amount` 已被 R652A 证明同轴（B/I 全数字完全相同），R655 不再把 low_amount 作为独立 alpha。
- `cf_short_term_risk_reversal` 的 R652A full 12.62%、validation -2.72%、full excess Sharpe 0.852，明显弱于 Merton；保留为 reserve，不进入主网格。
- `uf_cash_quality` 已经由 R652A 测试，R655 不再重复；`uf_quality_value_defensive` 的反向 K/L 也已测试，不重跑早期反向方向。
- 因此 R655 只保留 **2 个信息轴、3 个新变体 + 1 个 base 复用**，不做大网格。

## 1. 盘点结果

### 1.1 证据层级

| 层级 | 数量/内容 | 解释 |
|---|---|---|
| R652A 真实组合诊断 | 8 个唯一旧因子、12 个变体 | 有真实 run、成本轴、三折/处置；不是只有 IC |
| R650A EP 专项 | EP raw、EP residual、dividend reinforced | EP residual 对 dividend 正交；dividend 不作为加法 |
| R632B 统计筛查 | 33 因子：18 weak、13 reject、2 candidate | 有 rank IC/覆盖/核心相关；不等于组合有效 |
| R634A 正交筛查 | 60 因子：47 weak、6 redundant、1 orthogonal_incremental、6 not_computable | 有增量 IC/正交性；不等于组合有效 |
| catalog | 258 因子：118 research_evidence、140 catalog_only | catalog 未完全吸收 R632B/R652A 证据；`catalog_only` 不等于未测 |

### 1.1a 输入哈希（盘点只读）

```text
R632B result   2c1ac95c4b1ae6fa097a7b869763d676b7f3aabcf14c0f7bf8fe2df5f3d4e66a
R634A result   c24c2d2e989fed1bd63ebc6ad55085f5bf216eaa6a7bfbf5eb93aa82b90d9056
R652A result   1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65
R653A result   51ea389d536f38e255c972aa43f94caa55def73f601111d3aceccea7e2f82155
catalog       3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc
latest        aa910594cbbc98cc1d3328610e7011e4d0f573020f5dda328fd611690a5c9e0f
```

### 1.2 已有真实组合测试的旧因子

R652A 实际 portfolio-tested 的 8 个唯一因子：

```text
uf_low_amount_20
uf_low_amount
cf_liquidity_structure
uf_cash_quality
uf_merton_dd
cf_short_term_risk_reversal
log_amount
uf_quality_value_defensive
```

其中：

- `uf_low_amount` 与 `log_amount` 方向调整后同轴，B/I 全数字相同；
- `uf_cash_quality` 已由 R652A 的 D/E/F 三档测试，D 为唯一 `retain_balanced`；
- `uf_quality_value_defensive` 已由 R652A 的 K/L 反向测试，validation 约 -7.3%，不重跑；
- `cf_liquidity_structure` 与 `uf_low_amount_20` 同属流动性轴，R655 只选一个主代表。

### 1.3 只是统计筛查、没有组合测试的因子

R632B 的 31 个 weak/reject 与 R634A 的 53 个 weak/redundant 中，绝大多数只有 IC/正交性筛查，没有组合 run。它们不能因为 `weak`/`reject` 被删除；R655 只把其中两个轴推进到组合诊断，其余保留 `screen_only`。

### 1.4 覆盖限制

R634A `not_computable` 6 个：

```text
ext_alt_hs300_fund_holding_ratio_chg_qoq_low   coverage=0.371
ext_alt_hs300_insider_buy_20d                  coverage=0.039
ext_alt_hs300_insider_net_buy_20d              coverage=0.039
ext_alt_hs300_insider_sell_20d_low             coverage=0.039
ext_alt_hs300_pledge_ratio_low                 coverage=0.239
inventory_growth_minus_cogs_growth             coverage=0.634
```

R632B `cf_industry_fund_reduction` coverage=`0.356`，也属于覆盖限制。它们保留 `coverage_limited`，不进入 R655。

### 1.5 重复/冗余轴

- `uf_low_amount` 与 `log_amount`：R652A 已证明同轴；只保留 `uf_low_amount_20` 作为流动性主代表。
- `uf_low_turnover` / `uf_low_vol` / `uf_low_vol_60` / `cf_tail_risk_low`：与核心低波/流动性高度相关（0.63-0.94）；不作为独立新轴。
- `dividend_yield`：R650A 已证明 EP residual 与 dividend 高度相关；R655 只用 dividend 做 EP residual 的回归自变量，不做加法。
- `uf_cash_quality`：已由 R652A 覆盖，R655 不重复。
- `uf_quality_value_defensive`：已由 R652A 反向 K/L 覆盖，R655 不重跑。

## 2. 选择的 2 个信息轴

### 2.1 轴 1：流动性折价 / 低成交额 20 日

- 因子：`uf_low_amount_20`，direction=`high`（R632B frozen）
- R632B：train IC `+0.058239`，validation `-0.018316`，full `+0.039141`，coverage `1.0`，max core corr `0.415`
- R652A A：full 2x 超额 `+16.50%`，train `+29.86%`，validation `+0.63%`，recent `+1.69%`，full excess Sharpe `1.076`，full MDD `-20.14%`
- 选择理由：比 `cf_liquidity_structure` 的 full/Sharpe 更高、核心相关更低；R652A validation 仍为正，适合作为状态化主轴。
- `cf_liquidity_structure` 保留为 liquidity proxy reserve，不与 low_amount 同轮作为独立 alpha。

### 2.2 轴 2：Merton 结构化违约距离

- 因子：`uf_merton_dd`，direction=`high`（R632B frozen）
- R632B：train IC `+0.026061`，validation `-0.022451`，full `+0.019745`，coverage `0.999`，max core corr `0.558`
- R652A G：full `+17.05%`，train `+30.28%`，validation `-0.41%`，recent `+11.17%`，full excess Sharpe `1.075`，full MDD `-22.03%`；14 gate 通过
- 选择理由：full/recent 和 gate 表现明显优于 short-term risk reversal；核心相关虽 0.558，但 R652A 已做核心残差。
- `cf_short_term_risk_reversal` 保留为 reserve；R652A H full `+12.62%`、validation `-2.72%`、Sharpe `0.852`，证据不足以进入主网格。

## 3. 固定底座与状态定义

### 3.1 固定底座

R655 使用 **R653A 选中的 `r653a_k7_w1p5_p10_cap3`**：

```text
K=7
w_ep=1.5
contraction_w=0
fallback_w=0
top_rank=10
max_positions=10
industry_cap=3
max_hold_days=60
stop_loss=-0.12
equal sizing, open_t+1, no leverage
```

R653A 选中点：三折 mean excess `30.95%`、sum excess `92.86%`、min excess Sharpe `1.5117`、mean MDD `-9.58%`、worst fold MDD `-13.39%`。base outer 与 R649C/R652A 一致。

### 3.2 T-1 可观测状态（预固定阈值，不拟合）

**Liquidity state：**

```text
macro_id = market_breadth_above_ma20
state_value(t) = macro_value(t-1)       # T-1 shift
threshold = 0.50                        # 预固定经济阈值，不估计
liquidity_on(t) = state_value(t) <= 0.50
```

- `market_breadth_above_ma20` 是 T-1 可观测的市场宽度状态；
- 固定阈值覆盖：train 368/649，validation 80/186，recent 173/259；
- missing state -> `liquidity_on=0`，不做 forward fill。

**Merton state：**

```text
macro_id = qvix_z_252
state_value(t) = macro_value(t-1)
threshold = 0.0                         # 预固定长期均值阈值，不估计
merton_on(t) = state_value(t) > 0.0
```

- `qvix_z_252` 是 T-1 可观测的波动/风险状态；
- 固定阈值覆盖：train 265/649，validation 50/186，recent 130/259；
- missing state -> `merton_on=0`。

**状态独立性诊断（只读盘点，不是回测，按固定阈值）：**

| 窗口 | liquidity on | Merton on | both on | both off |
|---|---:|---:|---:|---:|
| train | 368/649 | 265/649 | 134/649 | 150/649 |
| validation | 80/186 | 50/186 | 28/186 | 84/186 |
| recent | 173/259 | 130/259 | 93/259 | 49/259 |

两状态在 validation/recent 均非空，且不是同一状态；若正式实现后发现 train 重叠超过 75%，LM 组合只作 `state_redundant`/冗余披露，不作为 train 选择硬门禁；但不得把它当作独立第三轴。

### 3.3 状态因子与权重

两个因子都使用 R652A `_residualize_rank_against_core`：

```text
r_liq = daily rank percentile(uf_low_amount_20, high)
        -> OLS(r_liq ~ 1 + core_score/100)
        -> residual -> daily rank percentile

r_merton = daily rank percentile(uf_merton_dd, high)
           -> OLS(r_merton ~ 1 + core_score/100)
           -> residual -> daily rank percentile
```

只使用 core_score 残差，不使用 EP/dividend 作回归自变量；不改变 R632B 的 direction high，不做反向。

状态项只在状态 on 且 rank 非空时进入：

```text
state_liq = liquidity_on * 0.10 * r_liq
state_merton = merton_on * 0.10 * r_merton
```

状态 off / null 时权重为 0；base 的 EP gate 与 13 核心 composite 不变。fallback 时状态项仍按自己的 state 开关，不强制进入 fallback。

## 4. 最小变体网格（4 个变体）

| Slot | 变体 | 内容 |
|---|---|---|
| B | `base_ref` | R653A 选中 K7/w1.5/p10/cap3，无状态因子 |
| L | `liq_breadth_low` | base + `uf_low_amount_20` residual，状态 `liquidity_on`，w=0.10 |
| M | `merton_qvix_high` | base + `uf_merton_dd` residual，状态 `merton_on`，w=0.10 |
| LM | `liq_merton_combo` | base + 两个状态项，各 w=0.10 |

不使用：

- `uf_cash_quality`（已由 R652A 测试）
- `uf_quality_value_defensive` 反向（已由 R652A K/L 测试）
- `uf_low_amount` / `log_amount` 作为独立 alpha
- `cf_liquidity_structure` 作为第二个流动性 alpha
- `cf_short_term_risk_reversal` 作为主网格
- 任何连续状态阈值搜索、K/w/p/cap 重搜、行业中性化或状态组合大网格

## 5. Run 预算

- 4 个变体 × 9 outer = 36 outer runs
- 4 个变体 × 3 train folds = 12 fold runs
- base 的 9 outer + 3 fold 复用 R653A 已发布结果，需逐位校验；新跑为 3 个变体 × 12 = 36 runs
- 总证据 = 48 runs；实际新增 = 36 runs

若 base 复用校验失败，R655 直接换 `R655A`，不得在 R655 中重新挑 base 或扩大网格。

## 6. Train 三折选择与 validation 只披露

### 6.1 选择

只使用 F1/F2/F3 的 2x runs：

1. 计算 4 变体三折年化超额 `f1,f2,f3`；
2. 三折收益 Pareto 前沿；
3. 前沿内最大化 `min_excess_sharpe`；
4. 平局看三折总超额降序；
5. 再平局看冻结网格顺序。

不根据 validation/recent/full 选择状态或变体。

### 6.2 validation 披露

- validation 2x 年化超额；
- validation 3x 年化超额；
- 与 base 的差；
- 与 static13 的差；
- 14 gate 表；
- 月度/bootstrap/time_concentrated。

validation 不参与选参；若选中变体 validation 低于 base 1pp 或低于 -2pp，只标 `validation_not_confirmed`/`watch_stateful`，不回选。

### 6.3 BH 与 gate

- BH family = 4 个变体；
- 三折 pooled NW20，排除跨折协方差；
- 14 gate 全部 4 变体都报告；gate 只作历史对照，不是唯一淘汰标准。

## 7. 应保留的负知识与替代路径

若 R655 的 L/M/LM 在 train 三折或 validation 上不能超过 base：

1. 不继续扩大状态网格；
2. 把 low_amount20 与 Merton 标记为 `state_tested_not_promoted`；
3. short-term risk reversal 继续 `reserve`；
4. 后续更有信息量的替代研究建议：
   - **R656 状态归因**：只读 R652A/R655 曲线，分析 low_amount20/Merton 在哪些既有宏观状态下贡献/拖累，不再新增组合变体；
   - **R657 覆盖审计**：只读盘点本地 6 个 not_computable 和低覆盖另类因子；无本地历史快照则保留 `coverage_limited`，禁止联网补数或前向采集；
   - **R653B 风险预算**：仅基于本地已冻结 R653A 曲线与证据做收益风险归因，不重复扩大 execution grid。

若状态轴连 train 三折都不稳定，应直接给出负面结论，不再做新组合。

## 8. 实施任务

### Task 1: 冻结 4 变体和状态条件

**Files:**
- Create: `scripts/research_r655_state_conditioned_reuse.py`
- Test: `backend/tests/test_research_r655_design.py`

**Interfaces:**
- `_variant_grid() -> tuple[dict[str, Any], ...]`
- `_constants() -> dict[str, Any]`
- `_state_specs() -> dict[str, Any]`

- [ ] 写失败测试锁定 4 变体、2 个状态、无 low_amount/log_amount 独立变体。
- [ ] 断言 base 是 `r653a_k7_w1p5_p10_cap3`。
- [ ] 断言 `expected_outer_runs=36`、`expected_fold_runs=12`、`expected_new_runs=36`。
- [ ] 运行 `cd backend && uv run --frozen pytest tests/test_research_r655_design.py -q`。

### Task 2: 实现 T-1 状态与残差 score

**Files:**
- Modify: `scripts/research_r655_state_conditioned_reuse.py`
- Test: `backend/tests/test_research_r655_scoring.py`

- [ ] 参考 `r576.state_frame` 的 T-1 shift 结构，但实现 R655 `_fixed_state_frame`：`market_breadth_above_ma20` 固定阈值 `0.50`，`qvix_z_252` 固定阈值 `0.0`。
- [ ] 验证 `_state_value` 是 macro 的 shift(1)，且阈值不是由 train/validation/full 拟合。
- [ ] 复用 R652A `_residualize_rank_against_core` 对 `uf_low_amount_20`、`uf_merton_dd` 做残差。
- [ ] 生成 4 个 score 字段（统一 R655 前缀）：
  - `r655_base_ref_score`
  - `r655_liq_breadth_low_score`
  - `r655_merton_qvix_high_score`
  - `r655_liq_merton_combo_score`
- [ ] 测试状态 off 时 score 与 base 完全一致；状态 missing 时权重为 0。

### Task 3: prepared / freeze / preflight

**Files:**
- Modify: `scripts/research_r655_state_conditioned_reuse.py`
- Test: `backend/tests/test_research_r655_preflight.py`

- [ ] 7 窗口 prepared：full/train/validation/recent/f1/f2/f3。
- [ ] 冻结固定 state thresholds、state coverage、state overlap、residual diagnostics。
- [ ] base 复用 R653A：逐位校验 9 outer + 3 fold；score digest 必须匹配。
- [ ] 预注册绑定 R632B/R634A/R652A/R653A 结果 hash、catalog hash、kline/v3/industry/73-pair、prepared matrix 4 score fields、runtime code。
- [ ] 运行 design-check / freeze / preflight，三者为 exit 0。

### Task 4: 4 变体 fold + outer 与选择

**Files:**
- Modify: `scripts/research_r655_state_conditioned_reuse.py`
- Test: `backend/tests/test_research_r655_selection.py`

- [ ] 复用 base 3 fold + 9 outer（严格逐位）。
- [ ] 新跑 L/M/LM 的 F1/F2/F3 2x 和 9 outer。
- [ ] 三折 Pareto + max-min excess Sharpe + total excess + grid order 选最终变体。
- [ ] 报告 state on/off 的日数、组合权重、状态切换后的实际暴露。
- [ ] validation 只报告，不参与选择。

### Task 5: 风险收益、14 gate、处置、发布

**Files:**
- Modify: `scripts/research_r655_state_conditioned_reuse.py`
- Test: `backend/tests/test_research_r655_evaluation.py`

- [ ] 复用 R652A `_risk_reward_analysis`：full/train/validation/recent、2x/3x/5x、Sharpe/excess Sharpe/Sortino/Calmar/MDD/PF/win rate/TE/capture。
- [ ] 复用 `_evaluate_all_gates`，4 变体全部 14 gate 表。
- [ ] 4 变体全部 disposition：
  - `retain_state_candidate`
  - `retain_balanced`
  - `watch_stateful`
  - `state_tested_not_promoted`
  - `reserve`
  - `reference_control`
- [ ] 发布 result JSON/MD + sidecar + parameter PNG + amendment（`diagnostic_custom_simulation`）。
- [ ] 不 commit、不改已发布结果。

## 9. 验收清单

- [ ] R655 只有 4 变体、2 个状态，无大网格。
- [ ] base 来自 R653A 选中 K7/w1.5/p10/cap3，且 9 outer +3 fold 逐位一致。
- [ ] 状态只使用 T-1；阈值是预固定的 0.50/0.0，不拟合、不按折改阈值。
- [ ] low_amount/log_amount 不并存；cash_quality 与 quality_value_defensive 不重跑。
- [ ] short-term risk reversal 只 reserve。
- [ ] 4 变体全部有 disposition。
- [ ] 48 evidence runs，其中 36 新 run；若 base 复用失败则 R655A。
- [ ] validation 只披露、不回选。
- [ ] active_version=null、无订单、无网络、无生产启用。

## 附录 A：R652A 真实组合测试盘点

| Slot | factor | dir | mode | w | full 2x excess | train 2x excess | validation 2x excess | recent 2x excess | full ES | full MDD | status |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| A | `uf_low_amount_20` | high | residual | 0.10 | +16.50% | +29.86% | +0.63% | +1.69% | 1.076 | -20.14% | watch_stateful |
| B | `uf_low_amount` | high | residual | 0.10 | +14.18% | +28.29% | -2.19% | +3.28% | 0.913 | -21.91% | watch_stateful |
| C | `cf_liquidity_structure` | high | residual | 0.10 | +15.51% | +27.60% | +0.23% | +4.45% | 1.001 | -19.30% | watch_stateful |
| D | `uf_cash_quality` | high | residual | 0.10 | +17.06% | +29.77% | -4.98% | +11.54% | 1.082 | -17.32% | retain_balanced |
| E | `uf_cash_quality` | high | residual | 0.25 | +21.89% | +33.45% | -4.90% | +9.58% | 1.351 | -13.21% | watch_stateful |
| F | `uf_cash_quality` | high | residual | 0.50 | +19.69% | +28.25% | -4.09% | +8.81% | 1.210 | -14.06% | watch_stateful |
| G | `uf_merton_dd` | high | residual | 0.10 | +17.05% | +30.28% | -0.41% | +11.17% | 1.075 | -22.03% | watch_stateful |
| H | `cf_short_term_risk_reversal` | high | residual | 0.10 | +12.62% | +23.39% | -2.72% | +8.75% | 0.852 | -17.40% | watch_stateful |
| I | `log_amount` | low | residual | 0.10 | +14.18% | +28.29% | -2.19% | +3.28% | 0.913 | -21.91% | watch_stateful |
| J | `log_amount` | low | residual | 0.25 | +9.65% | +21.09% | +2.24% | +6.11% | 0.631 | -22.09% | watch_stateful |
| K | `uf_quality_value_defensive` | low | raw | 0.25 | +16.31% | +22.66% | -7.40% | +5.52% | 1.055 | -12.10% | watch_stateful |
| L | `uf_quality_value_defensive` | low | residual | 0.25 | +12.84% | +20.81% | -7.31% | +5.57% | 0.861 | -15.22% | watch_stateful |


## 附录 B：R632B weak/reject 盘点

| factor | tier | train IC | val IC | full IC | coverage | max core corr | R655 status |
|---|---|---:|---:|---:|---:|---:|---|
| `cf_fundamental_growth_quality` | reject | +0.007117 | -0.009146 | +0.007181 | 0.775 | 0.209 | `screen_only` |
| `cf_fundamental_safety_cash` | weak | +0.009438 | -0.011445 | +0.004761 | 0.775 | 0.103 | `screen_only` |
| `cf_industry_cash_quality` | weak | +0.013987 | +0.009827 | +0.011995 | 0.938 | 0.248 | `screen_only` |
| `cf_industry_fund_reduction` | reject | +0.013162 | +0.003005 | +0.010273 | 0.356 | 0.136 | `coverage_limited` |
| `cf_industry_lowrisk_quality` | weak | +0.008359 | -0.009748 | +0.004215 | 0.999 | 0.134 | `screen_only` |
| `cf_liquidity_structure` | weak | +0.053221 | -0.014971 | +0.039284 | 1.000 | 0.474 | `liquidity_proxy_reserve` |
| `cf_medium_term_trend` | weak | +0.022432 | +0.004655 | +0.012371 | 1.000 | 0.184 | `screen_only` |
| `cf_price_position` | reject | +0.004708 | +0.015702 | +0.002081 | 0.997 | 0.181 | `screen_only` |
| `cf_reversal_sentiment` | reject | +0.006663 | +0.007268 | +0.007822 | 1.000 | 0.163 | `screen_only` |
| `cf_short_term_risk_reversal` | weak | +0.026731 | -0.004655 | +0.016764 | 1.000 | 0.308 | `reserve_state_axis` |
| `cf_tail_risk_low` | weak | +0.042967 | -0.025809 | +0.029907 | 1.000 | 0.819 | `duplicate_low_vol_axis` |
| `cf_trend_confirmation` | reject | +0.010989 | +0.011845 | +0.007650 | 1.000 | 0.099 | `screen_only` |
| `cf_weak_reversal_blend` | reject | +0.002317 | +0.025329 | +0.005691 | 1.000 | 0.025 | `screen_only` |
| `uf_cash_quality` | weak | +0.027838 | -0.017823 | +0.020050 | 0.938 | 0.198 | `portfolio_tested:D,E,F` |
| `uf_close_position_reversal` | reject | +0.002048 | +0.020251 | +0.004094 | 1.000 | 0.030 | `screen_only` |
| `uf_core_earnings_quality` | weak | +0.006035 | +0.023376 | +0.009914 | 0.934 | 0.034 | `screen_only` |
| `uf_factor_agreement` | weak | +0.016647 | -0.024310 | +0.017042 | 1.000 | 0.247 | `screen_only` |
| `uf_industry_relative_strength_change_5d` | reject | +0.004433 | +0.015259 | +0.006147 | 1.000 | 0.024 | `screen_only` |
| `uf_intraday_reversal` | reject | +0.003742 | +0.021563 | +0.005986 | 1.000 | 0.019 | `screen_only` |
| `uf_intraday_risk_share` | weak | +0.009963 | -0.006784 | +0.009852 | 1.000 | 0.187 | `screen_only` |
| `uf_low_amount` | weak | +0.053212 | -0.005228 | +0.039519 | 1.000 | 0.388 | `duplicate_low_amount_axis` |
| `uf_low_amount_20` | weak | +0.058239 | -0.018316 | +0.039141 | 1.000 | 0.415 | `selected_liquidity_axis` |
| `uf_low_turnover` | weak | +0.052560 | -0.038693 | +0.037404 | 1.000 | 0.628 | `duplicate_low_vol_axis` |
| `uf_low_vol` | weak | +0.054406 | -0.032762 | +0.037787 | 1.000 | 0.922 | `duplicate_low_vol_axis` |
| `uf_low_vol_60` | weak | +0.059977 | -0.032800 | +0.041978 | 1.000 | 0.942 | `duplicate_low_vol_axis` |
| `uf_merton_dd` | weak | +0.026061 | -0.022451 | +0.019745 | 0.999 | 0.558 | `selected_merton_axis` |
| `uf_quality_value_defensive` | reject | -0.013844 | +0.005100 | -0.008049 | 0.999 | 0.304 | `portfolio_tested:K,L` |
| `uf_rev_10d` | reject | +0.010732 | +0.004085 | +0.006638 | 1.000 | 0.078 | `screen_only` |
| `uf_rev_5d` | reject | -0.001365 | +0.017609 | +0.001784 | 1.000 | 0.032 | `screen_only` |
| `uf_small_mv` | reject | +0.005908 | +0.043043 | +0.010711 | 1.000 | 0.254 | `screen_only` |
| `uf_solvency_buffer` | weak | +0.014826 | -0.019078 | +0.009643 | 0.999 | 0.286 | `screen_only` |


## 附录 C：R634A weak/redundant/not_computable 盘点

| factor | tier | train inc IC | val inc IC | full inc IC | q | coverage | max core corr | R655 status |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `amount_mean_20d` | weak | +0.033875 | -0.014524 | +0.016467 | +0.074220 | 1.000 | 0.363 | `screen_only` |
| `amount_ratio_5d` | weak | +0.000393 | -0.020265 | -0.007225 | +0.752784 | 1.000 | 0.053 | `screen_only` |
| `amplitude` | redundant | +0.006357 | +0.012676 | +0.006130 | +0.474729 | 1.000 | 0.616 | `redundant_no_new_axis` |
| `annual_vol_20d` | redundant | -0.000366 | -0.029763 | -0.009703 | +0.759217 | 1.000 | 0.912 | `redundant_no_new_axis` |
| `atr_pct` | redundant | +0.001212 | -0.004154 | -0.008295 | +0.752784 | 1.000 | 0.897 | `redundant_no_new_axis` |
| `boll_position` | weak | +0.010677 | +0.007447 | +0.007470 | +0.499452 | 1.000 | 0.072 | `screen_only` |
| `boll_width` | redundant | -0.011789 | -0.021211 | -0.017875 | +0.946145 | 1.000 | 0.681 | `redundant_no_new_axis` |
| `change_pct` | weak | +0.006963 | +0.018537 | +0.007601 | +0.474729 | 1.000 | 0.040 | `screen_only` |
| `close_position` | weak | +0.007011 | +0.015642 | +0.007346 | +0.437756 | 1.000 | 0.039 | `screen_only` |
| `distance_from_low_60d` | weak | +0.009915 | +0.012027 | +0.003914 | +0.499452 | 1.000 | 0.471 | `screen_only` |
| `distance_to_high_240d` | weak | -0.001682 | -0.023191 | +0.000666 | +0.759217 | 0.997 | 0.264 | `screen_only` |
| `downside_vol_20d` | redundant | -0.014488 | -0.032045 | -0.020096 | +0.946145 | 1.000 | 0.751 | `redundant_no_new_axis` |
| `ema10_bias` | weak | +0.013023 | +0.021805 | +0.012770 | +0.474729 | 1.000 | 0.058 | `screen_only` |
| `ema20_bias` | weak | +0.020360 | +0.017457 | +0.016049 | +0.387380 | 1.000 | 0.093 | `screen_only` |
| `ext_alt_hs300_analyst_rating_change_20d` | weak | +0.009081 | -0.010765 | +0.005434 | +0.286036 | 0.995 | 0.045 | `screen_only` |
| `ext_alt_hs300_analyst_rating_score_20d` | weak | +0.003993 | -0.006311 | -0.000479 | +0.508446 | 0.942 | 0.105 | `screen_only` |
| `ext_alt_hs300_beta_asymmetry_120d` | weak | -0.016352 | -0.047287 | -0.025476 | +0.946145 | 1.000 | 0.111 | `screen_only` |
| `ext_alt_hs300_block_premium_20d` | weak | +0.002116 | -0.007275 | -0.002299 | +0.646040 | 1.000 | 0.049 | `screen_only` |
| `ext_alt_hs300_block_trade_ratio_20d_low` | weak | +0.007751 | -0.008576 | +0.000100 | +0.474729 | 1.000 | 0.058 | `screen_only` |
| `ext_alt_hs300_cash_flow_stability_4q_low` | weak | +0.020643 | -0.001909 | +0.017616 | +0.286036 | 0.999 | 0.167 | `screen_only` |
| `ext_alt_hs300_dividend_growth_ttm` | weak | -0.001924 | +0.017857 | +0.002943 | +0.800583 | 0.885 | 0.228 | `screen_only` |
| `ext_alt_hs300_dividend_initiation_flag` | weak | +0.003386 | +0.005331 | +0.000827 | +0.509067 | 0.946 | 0.075 | `screen_only` |
| `ext_alt_hs300_dividend_ttm_cash` | weak | -0.013081 | -0.002503 | -0.005474 | +0.946145 | 0.946 | 0.559 | `screen_only` |
| `ext_alt_hs300_fund_count_chg_qoq_low` | weak | -0.022082 | +0.025592 | -0.009206 | +0.976325 | 1.000 | 0.132 | `screen_only` |
| `ext_alt_hs300_fund_count_low` | redundant | +0.019301 | -0.013038 | +0.004305 | +0.387380 | 1.000 | 0.705 | `redundant_no_new_axis` |
| `ext_alt_hs300_fund_holding_ratio_chg_qoq_low` | not_computable | -0.005208 | +0.031302 | +0.004439 | +0.863435 | 0.371 | 0.190 | `coverage_limited` |
| `ext_alt_hs300_fund_holding_value_chg_qoq_low` | weak | -0.003529 | +0.002991 | -0.003916 | +0.863435 | 1.000 | 0.170 | `screen_only` |
| `ext_alt_hs300_holder_top10_free_float_share` | weak | +0.007737 | -0.045023 | -0.004161 | +0.509067 | 1.000 | 0.384 | `screen_only` |
| `ext_alt_hs300_hs300_stock_rel_industry_top3_flag` | weak | -0.000561 | -0.000341 | -0.001864 | +0.759217 | 1.000 | 0.162 | `screen_only` |
| `ext_alt_hs300_industry_breadth_20d` | weak | -0.008166 | +0.001231 | -0.000829 | +0.888928 | 1.000 | 0.031 | `screen_only` |
| `ext_alt_hs300_industry_mom_20d` | weak | -0.026627 | -0.002332 | -0.012059 | +0.976325 | 1.000 | 0.089 | `screen_only` |
| `ext_alt_hs300_industry_rps_20d` | weak | -0.026627 | -0.002332 | -0.012059 | +0.976325 | 1.000 | 0.089 | `screen_only` |
| `ext_alt_hs300_insider_buy_20d` | not_computable | — | — | — | — | 0.039 | 0.000 | `coverage_limited` |
| `ext_alt_hs300_insider_net_buy_20d` | not_computable | — | — | — | — | 0.039 | 0.000 | `coverage_limited` |
| `ext_alt_hs300_insider_sell_20d_low` | not_computable | — | — | — | — | 0.039 | 0.000 | `coverage_limited` |
| `ext_alt_hs300_lhb_net_buy_ratio_20d` | weak | -0.003015 | -0.004065 | -0.005148 | +0.863435 | 1.000 | 0.374 | `screen_only` |
| `ext_alt_hs300_margin_chg_1m_low` | weak | +0.014499 | -0.001026 | +0.009858 | +0.278304 | 0.986 | 0.098 | `screen_only` |
| `ext_alt_hs300_market_down_beta_60d_low` | weak | +0.003527 | -0.023048 | -0.006068 | +0.659910 | 1.000 | 0.309 | `screen_only` |
| `ext_alt_hs300_ocf_margin_4q` | weak | +0.009342 | -0.002526 | +0.010410 | +0.437756 | 1.000 | 0.172 | `screen_only` |
| `ext_alt_hs300_pledge_ratio_low` | not_computable | +0.004238 | +0.018048 | +0.007527 | +0.580439 | 0.239 | 0.207 | `coverage_limited` |
| `ext_alt_hs300_price_delay_60d` | weak | +0.021308 | -0.021714 | +0.009665 | +0.330168 | 1.000 | 0.086 | `screen_only` |
| `ext_alt_hs300_repurchase_event_60d` | weak | -0.000608 | +0.006321 | +0.000461 | +0.759217 | 1.000 | 0.065 | `screen_only` |
| `ext_alt_hs300_risk_adjusted_momentum_60d` | weak | -0.009574 | -0.023357 | -0.003582 | +0.863540 | 1.000 | 0.201 | `screen_only` |
| `ext_alt_hs300_stock_rel_industry_20d` | weak | -0.007823 | -0.020261 | -0.011082 | +0.888928 | 1.000 | 0.102 | `screen_only` |
| `ext_alt_hs300_trend_efficiency_60d` | weak | -0.009542 | -0.025167 | -0.003894 | +0.863540 | 1.000 | 0.186 | `screen_only` |
| `gap_return` | weak | -0.000236 | +0.001571 | +0.001103 | +0.759217 | 1.000 | 0.103 | `screen_only` |
| `intraday_ret_20d` | weak | +0.016868 | +0.011752 | +0.011862 | +0.437756 | 1.000 | 0.237 | `screen_only` |
| `intraday_return` | weak | +0.005919 | +0.018898 | +0.007635 | +0.474729 | 1.000 | 0.024 | `screen_only` |
| `inventory_growth_minus_cogs_growth` | not_computable | +0.014466 | +0.005905 | +0.014369 | +0.369827 | 0.634 | 0.098 | `coverage_limited` |
| `inventory_turnover_ttm` | weak | +0.013005 | -0.005628 | +0.008252 | +0.387380 | 0.814 | 0.277 | `screen_only` |
| `kdj_d` | weak | +0.012023 | -0.010472 | +0.005958 | +0.474729 | 1.000 | 0.063 | `screen_only` |
| `kdj_j` | weak | +0.000706 | -0.017756 | -0.003836 | +0.752784 | 1.000 | 0.037 | `screen_only` |
| `kdj_k` | weak | -0.007630 | -0.000918 | -0.005756 | +0.863540 | 1.000 | 0.057 | `screen_only` |
| `kdj_kd_diff` | weak | +0.009274 | -0.028282 | -0.000714 | +0.474729 | 1.000 | 0.034 | `screen_only` |
| `limit_up_count_20d` | weak | +0.003165 | +0.023308 | +0.006994 | +0.613561 | 1.000 | 0.538 | `screen_only` |
| `log_float_mv` | weak | +0.025494 | +0.036135 | +0.021720 | +0.330168 | 1.000 | 0.309 | `screen_only` |
| `ma10_bias` | weak | +0.009456 | +0.025048 | +0.011423 | +0.499452 | 1.000 | 0.047 | `screen_only` |
| `ma20_bias` | weak | +0.019180 | +0.013662 | +0.014702 | +0.387380 | 1.000 | 0.076 | `screen_only` |
| `macd_dea_pct` | weak | +0.024708 | +0.007859 | +0.012568 | +0.387380 | 1.000 | 0.194 | `screen_only` |
