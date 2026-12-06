# R595 — R589 财务 conditioner 独立 OOS 复测设计

> 只读预研；**不创建 runner，不发布 ledger，不产生 active version、订单或纸面目标**。
> 生成日期：2026-12-06。本文只给 R595 的预注册决策与设计依据。

## 0. 结论先行

推荐把 R595 定义为 **R589 的统计 OOS 复测**（`research_type=statistical_screen`），而不是组合回测：

- **主 OOS 窗口**：`2025-10-14..2026-11-05`（R589 recent window，258 个面板日期；扣除 5 日 forward return 的首尾后，59 个 finalist 实际有 **248–253** 个 paired dates）。
- **候选集**：固定 R589 的 **59/104** 个 finalist pair；不重新从 104 网格中选，不测试 45 个 rejected pair。
- **主检验**：对每对的日度 `ic_high - ic_low` 序列做 **contiguous-block sign-flip / paired-block permutation**；block size **5** 为主，**20/60** 只作敏感性，1000 permutations，固定 pair seed。
- **主要 gate**：`abs(ic_diff) >= 0.005`、`n_dates >= 100`、high/low 状态各 `>=30` symbols、`pair_q <= 0.20`；`pair_q` 的 BH 分母固定为 **59**。
- **方向**：R589 是 direction-agnostic；R595 主检验继续保持 direction-agnostic（双侧绝对 `ic_diff`），不要根据 OOS 结果翻转方向。符号一致性只作为诊断，不作为 gate。
- **扩展窗口**：可以额外做 `2025-10-14..2026-12-02` 的 277 日 extended diagnostic，但必须用 R588/R591/R592 同源的 `current_members.json` 非 PIT extension；且 2026-11-06 之后没有新的财务公告，19 个新增交易日只是 Q3/最新财务值的 carry-forward。**不建议把 19 日增量单独做 gate**；扩展只能作为 primary OOS 之后的诊断。

最近窗口的实际财务数据覆盖足够：R589 recent 的 73,710 个 symbol-date 行中，8 个 conditioner 的非空覆盖率为 **83.38%–100%**；8 个 conditioner 的每一个日期都有 ≥30 个有效符号。因此 R595 的数据前提在主窗口成立，不需要用 recent data gap 来降低门槛。

## 1. R589 源事实与 finalist 字段

- R589 result：`data/factor_research/research/r589_financial_conditioner_ic_prescreen_result.json`
- result SHA-256：`187a5397b635f4026f24e9ae723fe428ce188cca6ab84578247e0a11eb9b6fb9`
- prereg SHA-256：`135d04ffc790226f982442678a99392ec10549fcad637ad7ce8d7e1c5bad9599`
- runner SHA-256：`fc0abeaef0517426e66cea7ed96c04632f91a1bb25926a5342ee0c0400934b43`
- 104 个 conditioner × factor pair 中 **59 finalists / 45 rejected / 0 data-gap conditioners**；8 个 conditioner 全部 tested。
- selection window：`2022-05-05..2025-10-13`（train+validation）；R589 的 `2025-10-14..2026-11-05` recent 只是披露窗口，R589 未用 recent 做选择。
- R589 财务 PIT audit：125,403 行 inspected，mismatches=0；使用 `financial_pit_date` / `attach_fundamental_factors`，严格 T+1 attach。
- R589 finalists 的字段完整列表：

```text
conditional_coverage, conditioner_coverage, conditioner_id, conditioner_q,
coverage, coverage_gate, data_gap, factor_id, ic_diff, mean_ic_high,
mean_ic_low, n_dates, pair_q, pass_gate, pass_sample, perm_p, status,
valid_dates_gate
```

- R589 的 `ic_diff = mean_ic_high - mean_ic_low`；finalists 中 **18 个正、41 个负、0 个零**。这不是方向筛选：R589 的 hypothesis 和 gate 使用 `abs(ic_diff)`。

## 2. OOS 窗口定义与 PIT 财务覆盖

### 2.1 原始 metrics 的 `announce_date < date` 覆盖

直接读取 `data/financials/metrics/part.parquet`：

- metrics 行数：**125,403**；symbol 数：**5,578**。
- `period_end` 范围：`2021-03-31..2026-09-30`；`announce_date` 范围：`2021-04-29..2026-11-06`。
- 最新报告期：`2026-09-30`（5,569 symbols）；最新公告日绝大多数在 `2026-10-20..2026-10-31`，只有 1 行在 `2026-11-06`。
- R589 recent 窗口（`2025-10-14..2026-11-05`，258 个 panel dates）的 raw as-of 覆盖：
  - 每个日期有 `announce_date < date` 的 symbol 数：**min=268, median=281, max=300**；
  - **258/258 个日期 ≥30 symbols**；没有出现覆盖不足的日期。
- R589 extended 19 个交易日（`2026-11-06..2026-12-02`）的 raw as-of 覆盖：每个日期 **300/300**（但这只是已有公告的持续可见，不是新公告）。

### 2.2 实际 attach 后的 conditioner 覆盖

实际 R589 panel（`attach_fundamental_factors` 后）覆盖如下。`full valid_dates` 是 R589 全样本，`recent` 是 `2025-10-14..2026-11-05`（73,710 行 / 258 日期），`extended` 是 `2026-11-06..2026-12-02`（当前 300 symbols × 19 dates = 5,700 行）。

| conditioner | full valid dates | full non-null ratio | recent non-null rows | recent non-null ratio | recent min/median cross-section | recent dates ≥30 | extended 19d non-null ratio | extended min/median cross-section |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `gross_margin_latest` | 1334 | 0.776973 | 61,457 | 0.833767 | 223/233 | 258/258 | 0.843333 | 253/253 |
| `net_margin_latest` | 1334 | 0.952707 | 73,710 | 1.000000 | 268/281 | 258/258 | 1.000000 | 300/300 |
| `roe_latest` | 1334 | 0.952707 | 73,710 | 1.000000 | 268/281 | 258/258 | 1.000000 | 300/300 |
| `net_income_yoy_latest` | 1334 | 0.952707 | 73,710 | 1.000000 | 268/281 | 258/258 | 1.000000 | 300/300 |
| `revenue_yoy_latest` | 1334 | 0.952707 | 73,710 | 1.000000 | 268/281 | 258/258 | 1.000000 | 300/300 |
| `ocf_ni` | 1093 | 0.761045 | 68,555 | 0.930064 | 247/262 | 258/258 | 0.916667 | 275/275 |
| `ocf_debt` | 1093 | 0.807335 | 73,710 | 1.000000 | 268/281 | 258/258 | 1.000000 | 300/300 |
| `operating_margin_ttm` | 1093 | 0.806986 | 73,710 | 1.000000 | 268/281 | 258/258 | 1.000000 | 300/300 |

要点：

- recent 全部 8 个 conditioner 都有 **258/258 个日期**的 ≥30 个有效符号；最低 min cross-section 为 `gross_margin_latest=223`，最低的 extended 为 `gross_margin_latest=253`，仍远高于 30。
- `gross_margin_latest` recent 覆盖 83.38%、`ocf_ni` 93.01%，主要来自因子值缺失/派生依赖缺失，不是 PIT attach 窗口不足；不应把它们误判为 data gap。
- 59 个 finalist pair 在 recent 的实际 paired dates：**min=248, median=253, max=253**；所有 pair ≥248 日；finalist 的 high/low 子集最少为 **33/34 symbols**，全部 ≥30。主 OOS 的 `n_dates>=100` 与 `high/low>=30` 可以满足。
- extended 19 日虽然覆盖高，但 `metrics` 在 `2026-11-06` 之后没有新公告；2026-11-06..2026-12-02 使用的是截至 2026-11-06 的 PIT 值（主要是 2026-09-30 报告期），是 carry-forward，不是新的财务信息。

### 2.3 窗口选择建议

**主 OOS 窗口：`2025-10-14..2026-11-05`，不要扩展。**

理由：

1. 这是 R589 selection 结束后的第一个时间样本，满足 R589-specific OOS 的定义；R589 没有用 recent 选择。
2. R526 PIT membership 到 `2026-11-05` 结束，主窗口不需要 `current_members.json` extension。
3. 258 个 panel dates / 最终 248–253 个 pair dates 足够支持 `n_dates>=100` 和 block size 5/20/60。
4. 财务覆盖检查显示所有 conditioner 每个日期 ≥30 symbols；没有理由为了覆盖而扩展。
5. 该 recent window 已被 R578/R588/R592 等其他研究使用，所以它是 **R589-selection OOS**，不是全局 virgin OOS；必须在 R595 结果中披露这一点。

**可选扩展：`2025-10-14..2026-12-02`，仅诊断。**

- 新增 19 个交易日；必须把 `current_members.json`（as_of `2026-12-04`，300 symbols）接到 R526 PIT membership 的 `2026-11-06..2026-12-02`；`extension_is_pit=false`，是 lookahead-contaminated。
- 2026-11-06 之后无新财务公告；扩展窗口是财务值的 carry-forward，不是 fresh financial information。
- 19 日增量不能单独形成 OOS 检验（只有 19 个 dates，低于 `n_dates>=100`）；若做扩展，必须把 277 个 dates 一起测试，并把 19 日增量只作为 reporting diagnostic。
- 推荐把扩展作为 R595 的 `recent_extended_diagnostic`，不要和 primary gate 合并，也不要因为扩展结果不同而重新选择 primary window。

### 2.4 R588/R592 的 IC-level vs portfolio-level 证据边界

背景中的 R588 在 extended recent window 上得到 **0/73 IC pair confirmed**；R592 在官方 000300.SH 补齐后得到 portfolio-level 正结果（2x extended excess annual **11.045%**、excess Sharpe **1.214**；3x **10.222%** / **1.445**，诊断性结论 `diagnostic_only`）。这两个结果说明 **IC-level 失效不等于 portfolio-level 失效**，但它们是组合/benchmark 层面证据，不能反过来证明 R589 的 59 个 financial conditioner pair 在 IC 上仍有效。R595 必须独立计算 financial conditioner OOS IC，不能用 R592 的 portfolio 结果替代或救活 R589 pair。

## 3. Permutation 设计：为什么用 block，而不是 R589 的 sign-flip

R589 的 `_paired_permutation_test` 对每个 date 随机乘 ±1（交换该日的 high/low IC 标签）。这个 null 保留了同一日的 pairing，但**不保留日度 IC diff 的序列相关**；在 5 日 forward return 重叠的情况下，独立 sign-flip 会低估时间序列持续性，p 值偏乐观。

R595 应使用 **paired contiguous-block sign-flip**（可视为对 high/low 标签的 block permutation）：

```text
对每个 finalist pair:
  d_t = ic_high,t - ic_low,t           # 按日期排序的 paired daily IC diff
  将 d_t 按连续 block 分组，block size b
  每次 permutation 对每个 block 独立抽 sign s_block ∈ (-1, 1)
  d*_t = s_block * d_t
  p = (count(|mean(d*)| >= |mean(d)| - 1e-15) + 1) / (1000 + 1)
```

精确冻结建议：

```text
primary_block_size = 5
sensitivity_block_sizes = [20, 60]
permutations = 1000
seed = 595001
pair_seed = sha256("R595|" + conditioner + "|" + factor + "|" + str(block_size))[:8] + 595001
```

- block=5 对应 5 日 forward-return horizon；20/60 只做敏感性披露，**不参与 gate**。
- 不允许根据 p 值选择 block size，也不允许把 20/60 的最优结果当作主结果。
- **不要直接调用 R577 `block_permutation_test`**：R577 的输入是 date-level 的 `_high` 状态 mask，而 R589 的 conditioner 是 symbol-row level；不能把 symbol × date 面板传入 `R576.state_frame`。R595 应实现 pair-level `paired_block_signflip`，或把每日 high/low IC pair 先压缩成 `d_t` 再 block sign-flip。
- 若坚持使用 R577 风格 block 置换，只能作用于 **date-level paired IC labels**，不能 shuffle symbol-level conditioner 状态。

## 4. 候选集合、BH 分母与 gate

### 4.1 候选集合

**全部 59 个 R589 finalists，固定；不按 conditioner 重新分组选择。**

- 不能只取某些“看起来稳定”的 conditioner；那会在 OOS 上重新筛选。
- 不能把 45 个 R589 rejected pair 重新纳入；那会变成新的 104-pair discovery screen，不是 R589 复测。
- 按 conditioner 汇总只作为 reporting：每个 conditioner 的 pair 数为 3–10；不要在 OOS 用 conditioner 重新做入选门槛。

### 4.2 BH 分母

- `pair BH` 的分母固定为 **59**（`stats_v2.bh_fdr_qvalues` 对 59 个 primary block p 值）。
- 不使用 **104**（R589 全网格）、不使用 **8 × 13** 重新定义家族、不使用 59 以外的 pair。
- `conditioner_q` 只作诊断：可按 `conditioner_p = min(1, n_pairs_conditioner * min(pair_p within conditioner))`、BH over 8 conditioners 报告；**不作为 R595 主 gate**，因为 R589 已经用 conditioner BH 完成了第一次选择，重新把它当主 gate 会重复惩罚。
- 如果某 finalist 在 OOS 无法计算，不能悄悄缩小分母；应在预注册中规定 fail-closed（`data_gap`），或把该项按 p=1 保留在 59 中并明确报告。建议优先 fail-closed。

### 4.3 主 gate

```text
pair in exact 59 R589 finalists
AND conditioner and factor coverage passes
AND n_dates >= 100
AND min_high_symbols >= 30
AND min_low_symbols >= 30
AND abs(ic_diff) >= 0.005
AND pair_q <= 0.20          # BH over exactly 59
```

- 主 OOS 的 `n_dates` 建议门槛为 **>=240/258 panel dates**（59 finalists 实际为 248–253），并保留 `n_dates>=100` 的 pair-level 最低要求。若预注册只写 `n_dates>=100`，实际覆盖同样通过；但 240 是更严格的 OOS 完整性 gate。
- `ic_diff` 必须重新在 OOS 计算；不能沿用 R589 的 `ic_diff` 作为测试值。R589 的值只能作为方向/size reference。
- `pair_q` 必须重新计算；不能沿用 R589 的 `pair_q`。

## 5. Direction policy

R589 是 direction-agnostic：finalists 的 `ic_diff` 只是 high−low 的实测符号，selection gate 用 `abs(ic_diff) >= 0.005`，没有要求“必须正”或“必须负”。

R595 建议：

- **主 gate 继续保持 direction-agnostic**：`abs(ic_diff_oos) >= 0.005`，双侧 block sign-flip p 值。
- **不重新定义方向**：不要因为 OOS 的 `ic_diff` 为负就翻转符号，也不要只保留与 R589 同号的 pair 作为 primary；那会改变假设。
- 报告每对的 R589 sign 与 OOS sign；计算 `sign_consistency`（同号比例）作为诊断。若某对 OOS 符号反转，即使 abs 值通过，也要在结果中标记为 sign reversal，不得把它解释为同方向确认。
- 如果后续要做方向性组合或 factor sleeve，必须在 R595 结果之后另立方向性研究，不能把 R595 的 direction-agnostic candidate 直接当作方向性交易信号。

## 6. R589 finalists 完整列表（59 行）

### 6.1 按 conditioner 的符号统计

| conditioner | finalist 数 | ic_diff 正 | ic_diff 负 |
| --- | ---: | ---: | ---: |
| `gross_margin_latest` | 3 | 1 | 2 |
| `net_margin_latest` | 6 | 4 | 2 |
| `roe_latest` | 8 | 2 | 6 |
| `net_income_yoy_latest` | 9 | 1 | 8 |
| `revenue_yoy_latest` | 10 | 1 | 9 |
| `ocf_ni` | 6 | 3 | 3 |
| `ocf_debt` | 10 | 1 | 9 |
| `operating_margin_ttm` | 7 | 5 | 2 |

总计：**59**；正 **18**，负 **41**，零 **0**。

### 6.2 全部 finalist pair

> `ic_diff` 是 R589 selection window 的 `mean_ic_high - mean_ic_low`；`sign` 只描述 R589 的符号，不是 R595 的方向 gate。

| conditioner | factor | ic_diff | sign | mean_ic_high | mean_ic_low | n_dates | perm_p | pair_q | conditioner_q |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `gross_margin_latest` | `ext_alt_hs300_idio_vol_40d_low` | -0.012401 | 负 | +0.032204 | +0.044605 | 825 | 0.04895105 | 0.10389611 | 0.02077920 |
| `gross_margin_latest` | `ext_alt_hs300_idio_vol_60d_low` | -0.013822 | 负 | +0.028005 | +0.041827 | 825 | 0.02197802 | 0.05079365 | 0.02077920 |
| `gross_margin_latest` | `ext_alt_hs300_cs_spread_60d` | +0.021175 | 正 | -0.020270 | -0.041445 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `net_margin_latest` | `ext_alt_hs300_dividend_yield` | +0.021016 | 正 | +0.046757 | +0.025741 | 825 | 0.00399600 | 0.01259345 | 0.02968457 |
| `net_margin_latest` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.015073 | 负 | +0.000055 | +0.015128 | 744 | 0.01098901 | 0.02930403 | 0.02968457 |
| `net_margin_latest` | `ext_alt_hs300_idio_vol_20d_low` | +0.010333 | 正 | +0.054781 | +0.044448 | 825 | 0.09290709 | 0.16951469 | 0.02968457 |
| `net_margin_latest` | `ext_alt_hs300_idio_vol_40d_low` | +0.011075 | 正 | +0.058636 | +0.047560 | 825 | 0.09490509 | 0.17017464 | 0.02968457 |
| `net_margin_latest` | `ext_alt_hs300_idio_vol_60d_low` | +0.011965 | 正 | +0.054270 | +0.042305 | 825 | 0.07792208 | 0.15290370 | 0.02968457 |
| `net_margin_latest` | `ext_alt_hs300_cs_spread_60d` | -0.020897 | 负 | -0.057962 | -0.037065 | 825 | 0.00199800 | 0.00692640 | 0.02968457 |
| `roe_latest` | `ext_alt_hs300_holder_top10_share_chg_qoq` | +0.015553 | 正 | +0.012783 | -0.002770 | 825 | 0.00799201 | 0.02246403 | 0.02077920 |
| `roe_latest` | `ext_alt_hs300_short_ratio_low` | -0.021522 | 负 | +0.036218 | +0.057740 | 696 | 0.01398601 | 0.03547671 | 0.02077920 |
| `roe_latest` | `ext_alt_hs300_idio_vol_20d_low` | -0.033304 | 负 | +0.031694 | +0.064998 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `roe_latest` | `ext_alt_hs300_idio_vol_40d_low` | -0.032105 | 负 | +0.036920 | +0.069025 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `roe_latest` | `ext_alt_hs300_idio_vol_60d_low` | -0.024730 | 负 | +0.035768 | +0.060498 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `roe_latest` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.027969 | 负 | +0.015896 | +0.043865 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `roe_latest` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.016839 | 负 | +0.009762 | +0.026601 | 825 | 0.00499500 | 0.01484229 | 0.02077920 |
| `roe_latest` | `ext_alt_hs300_cs_spread_60d` | +0.016756 | 正 | -0.037815 | -0.054570 | 825 | 0.00699301 | 0.02020203 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.008804 | 负 | +0.006709 | +0.015514 | 825 | 0.08591409 | 0.16245573 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.012061 | 负 | +0.004803 | +0.016864 | 800 | 0.01698302 | 0.04107521 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_short_ratio_low` | -0.024180 | 负 | +0.035841 | +0.060022 | 825 | 0.00199800 | 0.00692640 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_idio_vol_20d_low` | -0.029337 | 负 | +0.034874 | +0.064211 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_idio_vol_40d_low` | -0.035518 | 负 | +0.035588 | +0.071106 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_idio_vol_60d_low` | -0.033751 | 负 | +0.031485 | +0.065236 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.024807 | 负 | +0.018323 | +0.043130 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.033342 | 负 | +0.001436 | +0.034778 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `net_income_yoy_latest` | `ext_alt_hs300_cs_spread_60d` | +0.018149 | 正 | -0.037184 | -0.055333 | 825 | 0.00499500 | 0.01484229 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_dividend_yield` | -0.022910 | 负 | +0.019990 | +0.042899 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_fund_holding_ratio_low` | -0.014775 | 负 | +0.035214 | +0.049989 | 810 | 0.07292707 | 0.14585414 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | -0.015065 | 负 | -0.004858 | +0.010206 | 751 | 0.01098901 | 0.02930403 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_short_ratio_low` | -0.014684 | 负 | +0.038011 | +0.052695 | 810 | 0.07992008 | 0.15392015 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_idio_vol_20d_low` | -0.039145 | 负 | +0.029667 | +0.068812 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_idio_vol_40d_low` | -0.039128 | 负 | +0.032904 | +0.072032 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_idio_vol_60d_low` | -0.035925 | 负 | +0.029893 | +0.065818 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.032946 | 负 | +0.013287 | +0.046233 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.031770 | 负 | +0.001660 | +0.033430 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `revenue_yoy_latest` | `ext_alt_hs300_cs_spread_60d` | +0.026762 | 正 | -0.032973 | -0.059735 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_ni` | `ext_alt_hs300_dividend_yield` | +0.017047 | 正 | +0.042649 | +0.025602 | 825 | 0.00199800 | 0.00692640 | 0.02968457 |
| `ocf_ni` | `ext_alt_hs300_fund_holding_ratio_low` | -0.020499 | 负 | +0.018244 | +0.038743 | 535 | 0.04595405 | 0.09956711 | 0.02968457 |
| `ocf_ni` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.013186 | 负 | +0.001258 | +0.014445 | 825 | 0.00299700 | 0.00974025 | 0.02968457 |
| `ocf_ni` | `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | +0.009977 | 正 | +0.004346 | -0.005632 | 777 | 0.06993007 | 0.14260250 | 0.02968457 |
| `ocf_ni` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.007961 | 正 | +0.032026 | +0.024065 | 825 | 0.10889111 | 0.19194365 | 0.02968457 |
| `ocf_ni` | `ext_alt_hs300_cs_spread_60d` | -0.016415 | 负 | -0.057349 | -0.040935 | 825 | 0.00299700 | 0.00974025 | 0.02968457 |
| `ocf_debt` | `ext_alt_hs300_dividend_yield` | -0.023570 | 负 | +0.025299 | +0.048869 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_holder_top10_share_chg_qoq` | -0.015097 | 负 | -0.004905 | +0.010192 | 825 | 0.00199800 | 0.00692640 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.024522 | 负 | -0.000198 | +0.024324 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_lhb_event_count_20d_low` | -0.021785 | 负 | +0.001224 | +0.023008 | 756 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_idio_vol_20d_low` | -0.046626 | 负 | +0.027072 | +0.073698 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_idio_vol_40d_low` | -0.051989 | 负 | +0.028534 | +0.080523 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_idio_vol_60d_low` | -0.050589 | 负 | +0.024554 | +0.075143 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_vol_of_vol_20d_low` | -0.035545 | 负 | +0.013642 | +0.049187 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_vol_of_vol_60d_low` | -0.028610 | 负 | +0.004471 | +0.033080 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `ocf_debt` | `ext_alt_hs300_cs_spread_60d` | +0.035070 | 正 | -0.030618 | -0.065688 | 825 | 0.00099900 | 0.00399600 | 0.02077920 |
| `operating_margin_ttm` | `ext_alt_hs300_dividend_yield` | +0.015179 | 正 | +0.044063 | +0.028884 | 825 | 0.02397602 | 0.05420665 | 0.15584413 |
| `operating_margin_ttm` | `ext_alt_hs300_holder_top10_share_chg_yoy` | -0.011231 | 负 | +0.006170 | +0.017401 | 825 | 0.05094905 | 0.10597402 | 0.15584413 |
| `operating_margin_ttm` | `ext_alt_hs300_idio_vol_20d_low` | +0.014701 | 正 | +0.057844 | +0.043144 | 825 | 0.02097902 | 0.04958677 | 0.15584413 |
| `operating_margin_ttm` | `ext_alt_hs300_idio_vol_40d_low` | +0.016065 | 正 | +0.062191 | +0.046127 | 825 | 0.01698302 | 0.04107521 | 0.15584413 |
| `operating_margin_ttm` | `ext_alt_hs300_idio_vol_60d_low` | +0.014182 | 正 | +0.056623 | +0.042441 | 825 | 0.02897103 | 0.06410611 | 0.15584413 |
| `operating_margin_ttm` | `ext_alt_hs300_vol_of_vol_20d_low` | +0.011415 | 正 | +0.036022 | +0.024607 | 825 | 0.09190809 | 0.16951469 | 0.15584413 |
| `operating_margin_ttm` | `ext_alt_hs300_cs_spread_60d` | -0.017717 | 负 | -0.057205 | -0.039488 | 825 | 0.01198801 | 0.03116883 | 0.15584413 |

## 7. R595 建议预注册决策

建议在真正的 runner/prereg 冻结前把以下字段写成静态常量：

```text
research_id = R595
research_type = statistical_screen
study_scope = research_only
source = r589_financial_conditioner_ic_prescreen_result.json
source_result_sha256 = 187a5397b635f4026f24e9ae723fe428ce188cca6ab84578247e0a11eb9b6fb9
source_preregistration_sha256 = 135d04ffc790226f982442678a99392ec10549fcad637ad7ce8d7e1c5bad9599
source_runner_sha256 = fc0abeaef0517426e66cea7ed96c04632f91a1bb25926a5342ee0c0400934b43
candidate_pairs = exact 59 R589 finalists
candidate_pair_count = 59
conditioner_count = 8
factor_count = 13
primary_oos = 2025-10-14..2026-11-05
extended_oos_diagnostic = 2025-10-14..2026-12-02
primary_block_size = 5
sensitivity_block_sizes = [20, 60]
permutations = 1000
seed = 595001
pair_seed = sha256("R595|conditioner|factor|block_size")[:8] + 595001
direction_policy = direction_agnostic_abs_ic_diff
pair_bh_m = 59
conditioner_bh = diagnostic_only
min_abs_ic_diff = 0.005
min_dates_per_pair = 100
min_state_symbols = 30
pair_fdr_q_max = 0.20
primary_oos_valid_dates_min = 240
membership_primary = r526 PIT through 2026-11-05
membership_extended = current_members.json as_of 2026-12-04, extension_is_pit=false
output = candidate/statistical only; no portfolio claim
```

建议绑定输入哈希（来自 R589 prereg 与当前文件）：

```text
financial_metrics   d458c82807fbd0957344021930ba065b478dae78d7bb17a6aea9e4cab4757886
financial_income    9bf784d2939de14c4f9da2e96ad3fbecd3c87ae85e8c7dfea056b636ee8164e2
financial_balance   9253a260bb045c37c0409617bdb3082624e7f21f253d35a147036e5eeac47283
financial_cash      f34a3365dd92713d91a007b784b9ac8cd266cc7e7d19b5ab1df75a82381e3b5b
r587c_result        ef277bc551b55ebffe2ff06f1f9932727598f0300c0303fac65b3c8dcd40c6e0
r587c_runner        dca991d8605a5afe05c146778a9b5935fe4dd8ba88fe2645d808ff9816b88a5a
r576_result         8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5
r576_prereg         4c44bbf63d17c33e2ba71507699f3ae7483fa774eccb03eb3da8fc70e78a3172
r576_runner         d18126e811312b1b94774228447e5349551b3f32ba5664e58bcd8616558d77bb
r581_runner         ac190cdf86a8a51b92b8c8c0803e00ee374531e63e7365143a6af9b8dc0c0eb0
membership          3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d
industry            4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f
current_members      aa1a6a988b5eecb5d2721084aba8381423fe7ffc9bdcf2d00c57532b28219075
```

## 8. 下一步：R595 应该测什么、怎么测

1. **先做 primary OOS，不做 extended。** 用 `2025-10-14..2026-11-05` 和 R526 PIT membership，固定 59 pair；这样是 R589 selection 后的第一个 OOS，避免 current_members 的 lookahead。
2. **按 R589 原 state rule 重算 conditioner 状态**：每个日期、每个 conditioner 做 symbol-row median split；high=`> median`，low=`<= median`，不做训练期阈值，不做 symbol-level 状态跨日平滑。
3. **财务 attach 使用 `load_fundamental_snapshot` + `attach_fundamental_factors`**；用 `_announce_*` 的严格 T+1 生效，不用 raw `announce_date` 直接 join；raw `announce_date < date` 只用于 coverage audit。
4. **生成 59 对日度 paired IC diff**；确认每对 `n_dates>=100`、high/low 每日 ≥30；所有 59 对当前 recent 估计 248–253 dates，可全部测试。
5. **运行 paired block sign-flip**：block=5 primary；20/60 diagnostic；1000 permutations；固定 seed；计算双侧 p。
6. **多重检验**：pair BH 只对 59；conditioner q 为 diagnostic；不要使用 104 或 8×13 作为主分母。
7. **方向**：保留 signed `ic_diff`，但主 gate 用 `abs(ic_diff)>=0.005`；报告 sign consistency，不把符号反转当方向性 fail；不翻转数据。
8. **结果标签**：所有 survivor 最多是 `candidate pair`/统计候选，不是 confirmed pair、不是 portfolio、不是 active。若要做组合层面结论，另立 R596 或 R595B，并明确 portfolio-level ≠ IC-level。
9. **如果确实需要 extended**：只作为 `recent_extended_diagnostic`，全 277 日一起跑；用 current_members extension；财务数据截至 2026-11-06 的 carry-forward 必须在结果中披露；19 日增量单独统计，不作 gate。
10. **真独立 OOS**：若要求真正未见过的财务信息，应等待 2026-11-06 之后的新公告（例如 FY2026/2027 新报告）再建新窗口；R595 的 recent 已被 R578/R588/R592 等使用过，只能称 R589-selection OOS，不能称全局 virgin OOS。

## 9. 判断与边界

- R589 的 59 finalists 是 selection-window 结果，R595 不能把 OOS 结果反过来修改 R589 的 finalist set。
- R589 的 `perm_p` 是 sign-flip；R595 的 block p 与它不可直接比较，不能把 p 的数值变化解释为数据漂移。
- R589 的 financial PIT audit 为 125,403 行、0 mismatch；R595 应复用同一 `load_fundamental_snapshot` 和 `attach_fundamental_factors` 语义。
- R589 的 `gross_margin_latest`/`ocf_ni` 覆盖较低，是值覆盖而不是 PIT 生效失败；若 R595 把这些 conditioner 的 pair 全部删掉，会重新选择 conditioner 集，违反固定 59 设计。
- current_members extension 是 non-PIT；不得用于 primary OOS 的 selection 或 coverage gate。
- 本文只读，不包含 R595 runner、result 或 ledger 记录。
