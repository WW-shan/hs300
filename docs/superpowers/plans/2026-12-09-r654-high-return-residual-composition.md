# R654 高收益底座下的 EP 残差混合与 cash_quality 小权重组合 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在预先固定的 K6/w1.5 高收益底座与 K7/w1.5 稳定性底座上，用最小变体网格比较 EP raw、EP residual、raw/residual 50/50 混合，以及 cash_quality residual 0.10 小权重组合；只允许 train 三折选参，validation 只确认。

**Architecture:** 复用 R650A 的 EP/dividend 残差化、R649C 的三折与边界感知 NW20/BH，以及 R652A 的 `score_expr`、folds prepared binding、风险收益表与处置框架。所有 score 字段在冻结前物化；不使用数据相关的 score 字段，不搜索连续权重，不把 dividend 或 low_amount 作为加法因子。

**Tech Stack:** Python 3.12、Polars、NumPy、项目 `ResearchPreregistration` / `ResearchResultEnvelope` / `publish_research_artifacts`、`StrategyBacktestService.run_with_evidence()`。

**Spec:** `docs/research-standard.md` §1.1（2026-12-09 起）；`CONTRIBUTING.md` §5.3/§5.4；R650A、R649C、R652A 已发布结果。

---

## 0. 任务边界

- 本文件只是 R654 实施计划；本任务不运行回测、不改任何已发布 JSON/Markdown/PNG、不 commit、不联网。
- 正式 runner 只新增 `scripts/research_r654_high_return_residual_composition.py` 及其对应的 `data/factor_research/research/r654_*` 产物。
- 若执行阶段在 prereg / preflight 失败，写 attempt 并换 `R654A`；不得原地改写冻结 prereg。
- 所有结论仍为 `diagnostic_simulation`，`active_version=null`，不生成订单、纸面目标或生产启用。

## 1. 现有证据与设计判断

### 1.1 R650A：EP residual 的信息与代价

R650A 的 EP 残差化定义：逐日 `direction-adjusted rank(EP)` 对
`direction-adjusted rank(dividend_yield)` 做带截距 OLS，残差再逐日 rank percentile。
该定义已经 preflight 验证：残差 raw 对 dividend rank 的最大绝对相关 `<= 1e-8`，
日内残差均值 `<= 1e-10`，不使用未来收益、不做 pooled OLS。

R650A 2x 结果：

| 变体 | full 年化超额 | full Sharpe | full MDD | validation 年化超额 | recent 年化超额 | 最大核心相关 |
|---|---:|---:|---:|---:|---:|---:|
| EP raw K6/w1.5 | +18.91% | 1.24 | -19.90% | +0.27% | +7.49% | 0.710 |
| EP residual K6/w1.5 | +10.24% | 0.76 | -19.14% | +0.27% | +2.18% | 0.185 |
| dividend reinforced | +17.25% | 1.17 | -16.62% | +0.27% | +8.47% | 核心内已有 |

结论：EP residual 确实显著降低了与 dividend/核心价值暴露的相关，但单独替换 EP raw
会牺牲大部分 full 收益；R650A 的自动机制分类是 `indistinguishable`，不是“residual 可直接替代 raw”。
R654 因此不把 residual 当作 raw 的替代品，而是把 **50/50 rank 混合**作为唯一中间桥。

### 1.2 R649C：K7/w1.5 稳定性底座

R649C 选中 K7/w1.5；full 2x 年化超额 `+16.86%`、Sharpe `1.14`、MDD `-17.75%`，
validation `+0.27%`、recent `+8.67%`。K7 比 R645 K6/w1.5 的 full 收益低约 `2.05pp`，
但 MDD 改善约 `2.15pp`。R652A 已证明 K7 底座可以被逐位复用：base 9 outer runs 与
R649C outer 9 runs 完全一致，base score digest 与 R649C 的 7 个窗口完全一致。

### 1.3 R652A：cash_quality residual 的比例与冗余

R652A 在 K7/w1.5 底座上测试了 `uf_cash_quality` high 残差的 0.10/0.25/0.50 三档。
结果：

- `w0.10`：full 年化超额 `+17.06%`，validation `-4.98%`，recent `+11.54%`；
- `w0.25`：full `+21.89%`，但三折 min excess Sharpe 仅 `1.2484`；
- `w0.50`：full `+19.69%`，三折 min excess Sharpe 仅 `0.5019`；
- `w0.10` 的三折 min excess Sharpe 为 `1.4297`，是三者最高；
- R652A 中 `uf_low_amount` high 与 `log_amount` low 的 10% 残差变体所有数字完全相同，
  说明二者方向调整后是同一 low-amount 轴；后续不应再作为两个独立候选。

R654 因此只保留 cash_quality residual `w0.10`，不重新搜索 0.25/0.50，也不新增
low_amount/log_amount 变体。

## 2. 冻结设计

### 2.1 两个底座

| 底座 id | 含义 | 固定参数 | 来源 |
|---|---|---|---|
| `b6` | K6/w1.5 高收益底座 | `K=6`, `w_ep=1.5`, `fallback_w=0` | R645 / R650A EP raw |
| `b7` | K7/w1.5 稳定性底座 | `K=7`, `w_ep=1.5`, `fallback_w=0` | R649C / R652A base |

- 两个底座都原样复用 R578 的 73-pair 核心门控。
- 不在 R654 中搜索 K、`w_ep`、`contraction_w` 或 fallback 参数。
- `b6` 是 primary high-return base；`b7` 是预先固定的 robustness base。
- 不根据 validation 在 b6/b7 之间选底座；两个都报告，primary 结论只使用 b6。

### 2.2 最小变体网格（8 个变体）

每个底座只跑相同的 4 个注入变体：

| Slot | 变体 id | EP 注入 | cash_quality | 说明 |
|---|---|---|---|---|
| A | `ep_raw` | raw rank，总权重 1.5 | 无 | EP 原始注入控制 |
| B | `ep_residual` | residual rank，总权重 1.5 | 无 | R650A 残差控制 |
| C | `ep_mix50` | `0.5*raw + 0.5*residual`，总权重 1.5 | 无 | 唯一中间桥 |
| D | `ep_mix50_cq_w0p10` | 同 C | residual rank，权重 0.10 | 小权重组合 |

完整变体 id：

```text
b6__ep_raw
b6__ep_residual
b6__ep_mix50
b6__ep_mix50_cq_w0p10
b7__ep_raw
b7__ep_residual
b7__ep_mix50
b7__ep_mix50_cq_w0p10
```

明确不进入网格：

- `dividend_yield_reinforced`：股息率已是 13 核心之一；R650A 显示其 validation 与 EP raw
  的日收益相关为 `1.0`，只作为重复暴露负知识，不作为加法变体。
- `uf_low_amount` / `log_amount`：R652A 已证明两者方向调整后同轴且全部数字相同；
  R654 不新增 low_amount 变体，只在报告中引用 R652A 的 B/I 同轴结果。
- cash_quality 0.25/0.50：R652A 已测试且三折稳定性下降，R654 不再搜索。
- 连续 mix 权重：只允许 `{1.0/0.0, 0.5/0.5, 0.0/1.0}` 三个冻结点。

### 2.3 评分公式

对每个变体，先在逐日横截面上物化：

```text
r_ep_raw       = direction-adjusted rank percentile(uf_ep_roe_pb, high)
r_ep_residual  = residual_rank_percentile(
                     OLS(r_ep_raw ~ 1 + r_dividend)
                 )
r_ep_mix50     = 0.5 * r_ep_raw + 0.5 * r_ep_residual
r_cq_residual  = residual_rank_percentile(
                     OLS(rank(uf_cash_quality, high) ~ 1 + core_score/100)
                 )
```

其中：

- EP residual 必须复用 R650A 的 `r_ep_raw ~ 1 + r_dividend` 定义；不能改成对 core_score 残差化。
- cash_quality residual 复用 R652A 的 `rank(candidate) ~ 1 + core_score/100` 定义。
- 两个残差都在每日横截面单独拟合，最小有效横截面 `30`（R650A/R652A 的冻结值）。

组合分数：

```text
w_ep = 0                 if fallback
     = 1.5               if n_active >= K
     = 0                 otherwise

num = sum(active core ranks)
den = count(active core non-null)
if ep_rank non-null:
    num += w_ep * ep_rank
    den += w_ep
if cq_residual non-null:
    num += 0.10 * cq_residual
    den += 0.10

score = 100 * num / den   if den > 0
      = NaN               otherwise
```

对 A/B/C/D 的 `ep_rank`：

```text
A: ep_rank = r_ep_raw
B: ep_rank = r_ep_residual
C: ep_rank = r_ep_mix50
D: ep_rank = r_ep_mix50
```

cash_quality 只在 D 中加入，且 `w=0.10`；cash_quality 是核心之外的非负暴露预算，
不是负权重、杠杆或做空。

### 2.4 Null / fallback 语义

- 核心 rank null：从 numerator 和 denominator 同时跳过。
- EP rank null：EP 项跳过；若 `w_ep=0`（收缩/fallback），不改变分数。
- `ep_mix50` 只有在 `r_ep_raw` 与 `r_ep_residual` 同时非空时才非空；
  不做单边 renormalization，避免状态相关的混合权重。
- cash_quality residual null：cash 项跳过。
- 所有项都为空时 score 为 `NaN`，不得填 0。
- fallback 期：
  - EP 权重为 0；
  - A/B/C 的 fallback 分数必须严格等于纯 13-core 等权；
  - D 的 fallback 分数是纯 13-core 加 cash_quality residual，不作为 base 结构校验的替代。
- EP residual 的 raw residual 对 dividend rank 的逐日最大绝对相关必须 `<=1e-8`；
  cash_quality residual 的 raw residual 对 core_score 的最大绝对相关必须 `<=1e-8`；
  residual 日内均值绝对值最大值必须 `<=1e-10`。

### 2.5 为什么不是更大的网格

- `K` 只保留 6/7 两个预先固定的底座，不做 K×w 搜索。
- `w_ep` 固定为 1.5；R645/R649C 已确定该高收益边界。
- cash_quality 本轮只保留 `0.10` 以隔离组合假设；R652A 的 0.25/0.50 三折稳定性较弱，但仍保留为后续可重启候选，不作永久淘汰。
- EP mix 只保留 50/50 一个桥点；不拟合连续权重，避免在训练内制造高维选择。
- 不加入 dividend additive、low_amount/log_amount、industry-neutral 或状态门控；
  这些属于后续独立研究，不与本轮组合问题混在一起。

## 3. Train 三折选择与 validation 确认

### 3.1 折与窗口

复用 R649C 的固定折：

| Fold | 起止 |
|---|---|
| F1 | 2022-05-05 至 2022-12-31 |
| F2 | 2023-01-01 至 2023-12-31 |
| F3 | 2024-01-01 至 2024-12-31 |

outer 窗口固定为：

- full：2022-05-05 至 2026-11-05
- train：2022-05-05 至 2024-12-31
- validation：2025-01-01 至 2025-10-13
- recent：2025-10-14 至 2026-11-05

### 3.2 选择规则

每个底座独立选择最终变体；选择只使用 F1/F2/F3 的 2x run：

1. 对 4 个变体计算三折年化超额 `f1,f2,f3`。
2. 求三折收益 Pareto 前沿（最大化 f1/f2/f3）。
3. 在 Pareto 前沿内最大化 `min_excess_sharpe`。
4. 平局：三折总超额降序。
5. 再平局：冻结网格顺序。

同时报告 EP-only 三个点（A/B/C）的 `mix_pareto` 和 `mix_selection`：

- 这只是诊断，不额外产生 score 字段；
- 若 raw 或 residual 在所有三折占优，50/50 桥本轮不入选，但仍保留完整处置记录；
- D 仍作为预先固定的 cash-quality 对照披露，不能因为 raw/residual 胜出而临时改成
  raw+cash 或 residual+cash。

### 3.3 validation 确认

validation 不参与选择，只做 confirm / fail：

- primary b6 selected：validation 2x 年化超额 `>= -0.02`；
- primary b6 selected：validation 2x 年化超额不得比其对应 EP-only base（A）低超过 `1pp`；
- 14 gate 逐条报告，`validation_excess_noise_floor` 失败不能被隐藏；
- 若 validation 不确认，结论为 `diagnostic_only` / `validation_not_confirmed`，
  保持 `watch_stateful` 或 `retain_balanced` 的处置，不回选参数；
- b7 只作 secondary robustness，同样不根据 validation 在 b6/b7 之间切换。

### 3.4 BH-FDR

- family 为 8 个变体；
- 使用三折 pooled 日超额、Newey-West lag 20；
- 跨折协方差对全部排除，只保留折内 lag 对；
- BH q 只作统计支持，不参与 selection 或 gate。

## 4. Run matrix 与预算

每个变体 9 个 outer run：

- full：2x/3x/5x
- train：2x/3x
- validation：2x/3x
- recent：2x/3x

预算：

```text
8 variants x 9 outer runs = 72 outer runs
8 variants x 3 train folds = 24 fold runs
total = 96 real runs
```

所有 run 必须经过 `R578._run_window -> StrategyBacktestService.run_with_evidence()`；
manifest 必须 `persistence=saved`、`lookahead=passed`、`execution_timing=passed`。
R654 仍是 `diagnostic_simulation`，formal evidence 只作执行证据。

## 5. 复用映射（不要平行重写）

| 需要的能力 | 直接复用 | 说明 |
|---|---|---|
| EP/dividend 残差 | R650A `_residualize_ep_against_dividend` | 原样复用，不改 OLS 公式 |
| 残差 rank | R650A `_residual_rank_percentile_expr` | direction high |
| 残差文档/哈希 | R650A `_residual_algorithm_document`、`residual_algorithm_code_sha256` | 绑定 prereg |
| 13 核心 rank / core_score | R650A/R652A `_core_rank_frame` | 不重写核心 |
| EP/cash 注入公式 | R652A `_score_expr`、`_ep_weight_expr` | 只传不同的 rank 与 weight |
| cash 对 core 残差 | R652A `_residualize_rank_against_core` | cash_quality 专用 |
| prepared 面板扩展 | R650A `_load_fixed_panel_and_prepared` 的模式 | 扩展为 7 窗口 |
| 分数 binding | R650A/R652A `_score_binding_for_prepared` | `array_digest` |
| 三折 prepared | R649C `_load_prepared_bindings` 的 fold 扩展 | 复用 fold prepare |
| 三折点聚合 | R649C `_aggregate_fold_point` | 保持统计口径 |
| Pareto | R649C `_pareto_frontier` | 不重写 |
| 边界感知 NW20 | R649C `_boundary_aware_newey_west` | BH family 8 |
| 标准参数 MC | R649C `_parameter_mc_diagnostic` | 直接调用 `select_standard_parameter` |
| 旧因子处置 | R652A `_candidate_dispositions` | 改为 8 变体/4 类 |
| 风险收益 | R652A `_risk_reward_analysis` | full/train/validation/recent 与成本轴 |
| 14 gate | R650A/R652A `_evaluate_all_gates` | 只作历史对照 |
| 发布 | R650A/R652A `_publish_with_retry`、`_append_classification_amendment` | `diagnostic_custom_simulation` sidecar |

### 5.1 不直接复用的部分

- 不直接复用 R650A 的 3 变体 `_conditional_panel` 的结构；需要把 `factor_key`
  扩展为 `ep_raw / ep_residual / ep_mix50 / cq_residual`。
- 不直接复用 R652A 的 12 变体 grid；只复用它的 helper 函数与处置/风险表。
- 不把 R652A 的 `_residualize_rank_against_core` 用于 EP residual；EP residual
  必须对 dividend，而不是 core_score。

## 6. 实施任务

### Task 1: 建立 R654 runner 的冻结常量与 8 变体网格

**Files:**
- Create: `scripts/research_r654_high_return_residual_composition.py`
- Test: `backend/tests/test_research_r654_design.py`

**Interfaces:**
- `RESEARCH_TYPE = "diagnostic_simulation"`
- `RESEARCH_PREREGISTRATION = "data/factor_research/research/r654_high_return_residual_composition_preregistration.json"`
- `_variant_grid() -> tuple[dict[str, Any], ...]`
- `_constants() -> dict[str, Any]`

- [ ] **Step 1: 写失败测试，锁定 8 变体和无 big-grid**

```python
from scripts.research_r654_high_return_residual_composition import _constants

def test_variant_grid_is_minimal_and_frozen():
    c = _constants()
    assert len(c["variants"]) == 8
    assert len(c["bases"]) == 2
    assert {row["slot"] for row in c["grid"]} == {"A", "B", "C", "D"}
    assert c["expected_outer_run_count"] == 72
    assert c["expected_fold_run_count"] == 24
    assert "dividend_yield_reinforced" not in c["variants"]
    assert not any("low_amount" in v for v in c["variants"])
    assert c["cash_quality_weight"] == 0.10
    assert c["bases"] == ("b6", "b7")
```

- [ ] **Step 2: 实现 8 变体 table**

```python
def _variant_grid():
    return tuple(
        {
            "variant": f"{base}__{name}",
            "base": base,
            "slot": slot,
            "ep_mode": ep_mode,
            "ep_mix_raw": raw_weight,
            "ep_mix_residual": residual_weight,
            "cash_quality_weight": cq_weight,
            "K": 6 if base == "b6" else 7,
            "w_ep": 1.5,
            "fallback_w": 0.0,
        }
        for base in ("b6", "b7")
        for slot, name, ep_mode, raw_weight, residual_weight, cq_weight in (
            ("A", "ep_raw", "raw", 1.0, 0.0, 0.0),
            ("B", "ep_residual", "residual", 0.0, 1.0, 0.0),
            ("C", "ep_mix50", "mix", 0.5, 0.5, 0.0),
            ("D", "ep_mix50_cq_w0p10", "mix", 0.5, 0.5, 0.10),
        )
    )
```

- [ ] **Step 3: 运行测试**

Run: `cd backend && uv run --frozen pytest tests/test_research_r654_design.py -q`
Expected: PASS.

### Task 2: 物化 EP raw / EP residual / EP mix / cash residual

**Files:**
- Modify: `scripts/research_r654_high_return_residual_composition.py`
- Test: `backend/tests/test_research_r654_scoring.py`

**Interfaces:**
- `_build_injection_panel(panel, candidate_panel, universe) -> tuple[pl.DataFrame, dict[str, Any]]`
- Output columns:
  - `_r654_rank_ep_raw`
  - `_r654_rank_ep_residual`
  - `_r654_rank_ep_mix50`
  - `_r654_rank_cq_residual`
  - `r654_{variant}_score` for all 8 variants

- [ ] **Step 1: 写失败测试，锁定残差/混合/空值语义**

```python
import polars as pl

def test_mix_is_exact_convex_combination():
    # 0.5*0.2 + 0.5*0.8 == 0.5
    assert abs((0.5 * 0.2 + 0.5 * 0.8) - 0.5) < 1e-12

def test_mix_null_when_one_component_null():
    frame = pl.DataFrame({
        "raw": [0.2, None],
        "residual": [0.8, 0.7],
    })
    out = frame.with_columns(
        pl.when(pl.col("raw").is_not_null() & pl.col("residual").is_not_null())
        .then(0.5 * pl.col("raw") + 0.5 * pl.col("residual"))
        .otherwise(None)
        .alias("mix")
    )
    assert out["mix"].to_list() == [0.5, None]
```

- [ ] **Step 2: 实现 EP raw 与 dividend rank**

```python
r_ep_raw = _directional_percentile_expr("uf_ep_roe_pb", "high").alias("_r654_rank_ep_raw")
r_dividend = pl.col("_r635_core_rank_ext_alt_hs300_dividend_yield")
```

- [ ] **Step 3: 直接复用 R650A 的 EP residual**

```python
rank_frame, ep_diag = _r650a()._residualize_ep_against_dividend(rank_frame)
```

要求：

- `ep_diag["checks"]["raw_residual_orthogonal_to_dividend"]` 全窗口 true；
- `ep_diag["checks"]["raw_residual_daily_mean_zero"]` 全窗口 true；
- EP residual 的 `max_abs` 与 dividend rank 相关必须 `<=1e-8`。

- [ ] **Step 4: 直接复用 R652A 的 cash_quality residual helper**

```python
rank_frame, cq_diag = _r652a()._residualize_rank_against_core(
    rank_frame,
    "_r654_rank_cash_quality_raw",
    "_r654_cash_quality_residual_raw",
    "_r654_rank_cq_residual",
)
```

要求：

- cash residual raw 对 core_score 的最大绝对相关 `<=1e-8`；
- cash residual 日内均值绝对值最大 `<=1e-10`；
- 不改变 R652A 的 `0.10` 权重结论。

- [ ] **Step 5: 生成 8 个 score 字段**

```python
ep_rank = (
    w_raw * pl.col("_r654_rank_ep_raw")
    + w_res * pl.col("_r654_rank_ep_residual")
)
ep_rank = (
    pl.when(pl.col("_r654_rank_ep_raw").is_not_null()
            & pl.col("_r654_rank_ep_residual").is_not_null())
    .then(ep_rank)
    .otherwise(None)
)
score = _r652a()._score_expr(
    numerator=core_numerator,
    denominator=core_denominator,
    ep_weight=ep_weight,
    ep_rank=ep_rank,
    candidate_weight=cq_weight,
    candidate_rank=pl.col("_r654_rank_cq_residual") if cq_weight else None,
)
```

- [ ] **Step 6: 运行 scoring tests**

Run: `cd backend && uv run --frozen pytest tests/test_research_r654_scoring.py -q`
Expected: PASS.

### Task 3: 7 窗口 prepared binding 与 preflight

**Files:**
- Modify: `scripts/research_r654_high_return_residual_composition.py`
- Test: `backend/tests/test_research_r654_preflight.py`

**Interfaces:**
- `_load_prepared_bindings(root) -> dict[str, Any]`
- `--design-check`
- `--freeze-preregistration`
- `--preflight`

- [ ] **Step 1: 复用 R652A `_load_prepared_bindings` 的 7 窗口结构**

窗口：

```text
full, train, validation, recent, f1, f2, f3
```

要求：

- 每个窗口 `symbols=283`；
- `prepared_matrix[window]` 含 `symbols/dates/rows/close_sha256`；
- 8 个 score 字段全部先物化并计算 `array_digest`；
- 7 个窗口的 score binding 在任何 return run 之前冻结；
- 记录 `base b6` 与 `base b7` 的 EP raw score digest。

- [ ] **Step 2: 结构校验**

必须通过：

```text
b6__ep_raw 9 outer runs == R645 conditional_state_ep_b_k6_w1p5 9 published runs
b7__ep_raw 9 outer runs == R649C selected_outer 9 runs
b6/b7 EP raw score digest == 对应 base score binding
```

R645 K6/w1.5 的 9 run 结构对照目标为：

```text
full_2x_excess = 0.18912153
validation_2x_excess = 0.00273556
recent_2x_excess = 0.07493326
```

R649C K7/w1.5 的 9 run 结构对照使用其 `selected_outer` 与 `selected_relative_metrics`。

- [ ] **Step 3: 编写 preflight 失败测试**

```python
def test_preflight_rejects_changed_runner_hash():
    # 临时拷贝 prereg，篡改 runner_sha256，assert RuntimeError
    ...
```

实际测试可以直接断言 `_verify_binding` 对篡改 prereg 的 `RuntimeError`，不用触碰正式产物。

- [ ] **Step 4: 运行 design-check / freeze / preflight**

Run:

```bash
backend/.venv/bin/python scripts/research_r654_high_return_residual_composition.py --design-check
backend/.venv/bin/python scripts/research_r654_high_return_residual_composition.py --freeze-preregistration
backend/.venv/bin/python scripts/research_r654_high_return_residual_composition.py --preflight
```

Expected: 三个 exit 0；preflight 必须报告：

- `base_b6_ep_raw_vs_r645 = true`
- `base_b7_ep_raw_vs_r649c = true`
- `ep_residual_orthogonal_to_dividend = true`
- `cash_residual_orthogonal_to_core = true`
- `score_binding_all_windows = true`

### Task 4: 24 个 fold runs + train-only 选择 + BH

**Files:**
- Modify: `scripts/research_r654_high_return_residual_composition.py`
- Test: `backend/tests/test_research_r654_selection.py`

**Interfaces:**
- `_run_fold_grid(...) -> dict[str, dict[str, Any]]`
- `_aggregate_fold_point(...) -> dict[str, Any]`
- `_select_per_base(points) -> dict[str, Any]`
- `_attach_bh_fdr(points, fold_daily_excess) -> dict[str, Any]`

- [ ] **Step 1: 运行 8 变体 × 3 折的 2x**

```text
b6__ep_raw             f1/f2/f3
b6__ep_residual        f1/f2/f3
b6__ep_mix50           f1/f2/f3
b6__ep_mix50_cq_w0p10  f1/f2/f3
b7__ep_raw             f1/f2/f3
b7__ep_residual        f1/f2/f3
b7__ep_mix50           f1/f2/f3
b7__ep_mix50_cq_w0p10  f1/f2/f3
```

共 24 run；每折必须是 `f1/f2/f3` 对应窗口，不能拿 train 全窗替代。

- [ ] **Step 2: 复用 R649C `_aggregate_fold_point` 的口径**

每个点必须报告：

- `fold_excess_hs300_annual`
- `fold_excess_sharpe`
- `fold_max_drawdown`
- `min_excess_sharpe`
- `mean_excess_sharpe`
- `mean_excess_hs300_annual`
- `total_excess_hs300`
- `worst_fold_max_drawdown`
- `all_three_fold_excess_annual_positive`
- `excess_annual_signs`

- [ ] **Step 3: 复用 R649C `_pareto_frontier` + R652A tie chain**

```python
frontier = _pareto_frontier(
    [to_f1f2f3(point) for point in points],
    ("f1", "f2", "f3"),
)
selected = max(
    [point for point in points if point["parameter"] in frontier],
    key=lambda point: (
        float(point["min_excess_sharpe"]),
        float(point["total_excess_hs300"]),
        -int(point["order"]),
    ),
)
```

每个 base 独立选择，不得跨 b6/b7 用 validation 选底座。

- [ ] **Step 4: BH-FDR**

```python
p_values = [
    _boundary_aware_newey_west(
        [fold_daily_excess[variant][fold_id] for fold_id in ("f1", "f2", "f3")],
        lag=20,
    )["p_value"]
    for variant in c["variants"]
]
q_values = stats_v2.bh_fdr_qvalues(p_values)
```

BH q 只进入报告，不进入 selection / gate。

- [ ] **Step 5: 运行 selection tests**

Run: `cd backend && uv run --frozen pytest tests/test_research_r654_selection.py -q`
Expected: PASS；如果某个 base 的 frontier 为空，必须 fail-closed，不得退回 full 单窗选择。

### Task 5: 72 个 outer runs、风险收益、14 gate 与处置

**Files:**
- Modify: `scripts/research_r654_high_return_residual_composition.py`
- Test: `backend/tests/test_research_r654_evaluation.py`

**Interfaces:**
- `_run_outer_grid(...) -> dict[str, dict[str, Any]]`
- `_risk_reward_analysis(runs, hs300) -> dict[str, Any]`
- `_evaluate_all_gates(runs, relative, hs300, equal_weight) -> dict[str, Any]`
- `_dispositions(...) -> list[dict[str, Any]]`

- [ ] **Step 1: 运行 8 变体 × 9 outer =72 run**

full/train/validation/recent 的成本轴：

```text
full       2x/3x/5x
train      2x/3x
validation 2x/3x
recent     2x/3x
```

- [ ] **Step 2: 复用 R652A `_risk_reward_analysis`**

报告：

- full/train/validation/recent 年化绝对/超额
- Sharpe / excess Sharpe / Sortino / Calmar
- MDD / tracking error
- 平均盈亏比 / profit factor / 胜率
- downside/upside capture
- full 2x/3x/5x 成本梯度

- [ ] **Step 3: 14 gate 全部 8 变体**

复用 `_evaluate_all_gates`，但 gate 只作历史对照：

- 不因 gate 失败自动删因子；
- selected primary gate 失败时记录 `validation_excess_noise_floor` 或其它失败项；
- b6/b7 的 base raw 通过 gate 只说明底座历史表现，不证明组合变体通过。

- [ ] **Step 4: 处置必须覆盖全部 8 变体**

允许状态：

```text
reference_control
retain_high_return
retain_balanced
watch_stateful
reverse_followup
coverage_limited
duplicate_exposure
```

规则：

- `ep_raw`：reference control；如果 train 选中且 full/validation 仍代表底座，标 `reference_control`；
- `ep_residual`：即使 full 收益低，只要残差正交性显著提高，标 `retain_balanced` 或 `watch_stateful`；
- `ep_mix50`：若 train Pareto 选中，按 full/validation 标 `retain_high_return`/`retain_balanced`；
- `ep_mix50_cq_w0p10`：只有当 cash residual 与 EP raw/residual 的 train rank 相关不高于 0.85，才可被选为组合候选；否则标 `duplicate_exposure` 或 `watch_stateful`；
- 不删除任何变体；负结果进入 negative knowledge。

- [ ] **Step 5: 运行 evaluation tests**

Run: `cd backend && uv run --frozen pytest tests/test_research_r654_evaluation.py -q`
Expected: PASS；8 个 disposition 全部存在。

### Task 6: 标准验证、发布与 amendment

**Files:**
- Modify: `scripts/research_r654_high_return_residual_composition.py`
- Test: `backend/tests/test_research_r654_contract.py`

**Interfaces:**
- `_parameter_mc_diagnostic(points)`
- `_publish_with_retry(...)`
- `_append_classification_amendment(...)`

- [ ] **Step 1: parameter_mc 必须直接调用 `select_standard_parameter`**

不能只通过 R649C helper 间接调用；R652A 的 contract audit 已经出现过
`standard_parameter_mc_call_missing` 误报。R654 必须在 runner 顶层显式调用：

```python
from app.factor_research.standard_parameter_mc import select_standard_parameter

selection = select_standard_parameter(points, constraints)
```

- [ ] **Step 2: 生成标准验证回执**

```python
parameter_mc = {
    "status": "complete",
    "selection_policy": "train_select_validation_confirm",
    "recent_used_for_selection": False,
    "grid_size": len(points),
    "selected": generic_selected,
    "constraints": {...},
    "bootstrap": bootstrap,
    "artifacts": parameter_artifacts,
}
standard_validation = build_standard_validation_receipt(
    scientific_design()["standard_validation"]["gbm"],
    parameter_mc,
    artifacts=parameter_artifacts,
)
check_standard_validation_constraints(standard_validation, research_type=RESEARCH_TYPE)
```

- [ ] **Step 3: 发布**

```text
r654_high_return_residual_composition_preregistration.json
r654_high_return_residual_composition_result.json
r654_high_return_residual_composition_result.md
+ .sha256
+ parameter PNG + .sha256
```

`publish_research_artifacts` 之后追加 classification amendment：

```json
{
  "research_type": "diagnostic_custom_simulation",
  "runner": "scripts/research_r654_high_return_residual_composition.py",
  "disposition": "retain_for_research_followup"
}
```

### Task 7: 完整验证清单

**Files:**
- Read: `docs/research-standard.md`
- Read: `CONTRIBUTING.md`
- Test: `backend/tests/test_research_r654_*.py`

- [ ] **Step 1: 运行单测**

```bash
cd backend
uv run --frozen pytest tests/test_research_r654_design.py \
  tests/test_research_r654_scoring.py \
  tests/test_research_r654_preflight.py \
  tests/test_research_r654_selection.py \
  tests/test_research_r654_evaluation.py \
  tests/test_research_r654_contract.py -q
```

Expected: PASS.

- [ ] **Step 2: 运行 conformance / contract**

```bash
python3 scripts/audit_research_conformance.py
backend/.venv/bin/python scripts/audit_research_contract.py
cd backend
uv run --frozen pytest tests/test_research_conformance_contract.py \
  tests/test_research_hygiene.py tests/test_research_contract.py -q
cd ..
git diff --check
```

注意：

- `audit_research_research_assets.py` 由主代理统一跑，R654 子任务不自行改 asset ledger。
- 若 contract audit 报 `standard_parameter_mc_call_missing`，必须确认 runner 顶层有直接
  `select_standard_parameter` 调用；不能只依赖 R649C helper。
- 若 asset ledger 尚未覆盖 R654，报告为独立待办，不修改已发布结果。

- [ ] **Step 3: 发布后核对**

```bash
sha256sum -c data/factor_research/research/r654_*sha256
```

并核对：

- result JSON 的 `research_type=diagnostic_simulation`
- `active_version=null`
- `orders_generated=false`
- `paper_target_generated=false`
- `production_enabled=false`
- 8 个变体全部有 disposition
- 96 个 manifest 与 run_manifests 数量一致

## 7. 预期输出与判断标准

### 7.1 主表

必须输出：

- 8 变体 × full/train/validation/recent × 2x/3x（full 加 5x）
- 年化绝对/超额、Sharpe、excess Sharpe、Sortino、Calmar、MDD、PF、盈亏比、胜率、TE、
  downside/upside capture
- 每变体 14 gate 表
- b6/b7 各自三折点、Pareto、max-min 选择
- 8 点 pooled NW20 + BH q
- cash_quality 与 EP raw/residual/dividend 的相关矩阵
- `ep_residual` 对 dividend 的正交性检查
- `cash_quality residual` 对 core_score 的正交性检查
- b6/b7 EP raw 的结构对照

### 7.2 主要判定

1. **收益优先**：看 full 2x/3x/5x 年化超额、excess Sharpe/Sortino、Calmar、盈亏比和 MDD；
   不因单一 MDD 或月度诊断直接淘汰。
2. **组合增量**：`ep_mix50_cq_w0p10` 必须相对于同底座 `ep_mix50` 报告增量；
   若 cash_quality 只提高 full 但 validation 明显恶化，只能 `watch_stateful`。
3. **EP residual 价值**：即使 residual 单独 full 收益低于 raw，只要其正交性显著改善且
   mix50 在 train 三折稳定，保留 `retain_balanced`；不要求 residual 单独打赢 raw。
4. **重复轴**：
   - dividend 只作 residualization，不作加法；
   - low_amount/log_amount 不在 R654 网格；
   - cash_quality 与 EP 的 train rank 相关超过 0.85 时，`ep_mix50_cq_w0p10`
     不得作为独立 alpha 晋升，只能 `watch_stateful`/negative knowledge。
5. **validation 只确认**：validation 失败不回选 K、weight、mix 或变体；只写
   `validation_not_confirmed` 和后续状态化建议。

## 8. 推荐 runner 文件名

**推荐 runner：**

```text
scripts/research_r654_high_return_residual_composition.py
```

配套产物：

```text
data/factor_research/research/r654_high_return_residual_composition_preregistration.json
data/factor_research/research/r654_high_return_residual_composition_result.json
data/factor_research/research/r654_high_return_residual_composition_result.md
```

失败 attempt：

```text
data/factor_research/research/r654_attempt1_failure.json
```

如果 preflight / 结构校验失败，换：

```text
scripts/research_r654a_high_return_residual_composition.py
```

## 9. 需要保留的负知识与风险

- R650A 的 `EP residual` 单独 full 收益明显低于 EP raw；R654 不能把 mix50 当作已证明优于 raw。
- R650A 的 mechanism 分类是 `indistinguishable`；R654 不应宣称 residual 已确立增量信息。
- R652A 的 cash_quality `w0.25/w0.50` full 较高但三折稳定性差；R654 只允许 `w0.10`。
- R652A 的 `uf_low_amount` 与 `log_amount` 同轴；R654 不新增该轴，避免重复计数。
- R650A 的 dividend reinforced 与 EP raw validation 相关为 `1.0`；R654 不加入 dividend 加法变体。
- 固定当前成分池仍有选池前视/幸存者偏差；historical PIT claim 必须为 false。
- 没有前向 OOS；R654 只能产出 diagnostic/negative knowledge，不能 active 或生产启用。

## 10. 自审清单

- [ ] 8 个变体全部预注册，没有运行时临时新增变体。
- [ ] 所有 score 字段在 freeze 前物化；没有数据相关 score 字段。
- [ ] b6 EP raw 对 R645 9 runs 逐位一致。
- [ ] b7 EP raw 对 R649C 9 runs 逐位一致。
- [ ] EP residual 对 dividend 残差、cash residual 对 core_score 残差均有 preflight 正交性检查。
- [ ] dividend 和 low_amount 都没有作为加法因子。
- [ ] 选择只用 F1/F2/F3 2x；validation/recent/full 不参与 selection。
- [ ] validation 只做 confirm/fail，不回选。
- [ ] 8 个变体全部有 disposition，不仅报告 selected。
- [ ] 96 个 run 全部有 run_id、manifest_path、manifest_sha256。
- [ ] `active_version=null`、无订单、无纸面目标、无生产启用。
- [ ] 不 commit、不联网、不改已发布结果。
