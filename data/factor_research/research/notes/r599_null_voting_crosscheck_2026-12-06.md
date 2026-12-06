# R599 — R578 null-as-zero 投票语义独立交叉验证

> 只读交叉验证；不修改代码，不发布研究，不产生 runner/ledger。
> 验证时间：2026-12-06；代码基线：`scripts/research_r578_macro_gated_portfolio.py`。

## 0. 结论

假设 **成立（核心机制）**，但需要加两个限定：

1. `build_score_panel` 的 pair vote 确实将 `null` state 通过 `vote.fill_null(0.0)` 计为 **0 票**，而分母固定为 `len(factor_pairs)`；停更 macro 会机械性拉低 `_support`，使部分 factor 在 `_support >= 0.5` 处被错误停用。
2. **fallback 不是本污染段的主要机制**：`MIN_ACTIVE_FACTORS=2` 的 fallback 只在 `_n_active < 2` 时触发；污染段 `2026-10-19..2026-11-05` 的 R578 `active_factor_count` 为 2（1 日）或 3（13 日），没有 fallback 日。fallback 在 clean 段有 2/244 日，且 null-aware 与 null-as-zero 的 fallback 计数相同。
3. `hsi_rel_hs300_20d` 的实际 null 日期比背景描述更多：v3 macro frame 中它在 `2026-10-15` 和 `2026-11-23..2026-12-02` 为 null，并非仅 `2026-12-02`。R578 panel 截止 `2026-11-05`，所以只有 `2026-10-15` 会进入 R578 的 `build_score_panel`；其余 null 日期属于 R591/R592 的 extended panel，不属于本次 R578 面板。

核心数值结论：
- 污染段 14 个 panel dates 中有 **12/14（85.7%）** 的日期，null-as-zero 与 null-aware 的 active factor set 不同；平均对称差 **2.75 个 factor**。
- 污染段 **3,453 / 4,200（82.2%）** 个 symbol-date 的 `score` 数值改变；若只统计可计算 score 的 4,186 行，比例为 **3,453 / 4,186（82.5%）**。
- `score` 均值几乎不变（50.1088 → 50.1141），但分布尾部变化明显：p05 `15.7908 → 18.4623`，p95 `77.8450 → 75.9587`，单行变化范围 `-77.919..+43.449`。
- R577A 的 **73 个 confirmed pairs** 中，涉及这 8 个 macro 的为 **33 个（45.2%）**；其中 7 个停更 macro 对应 **32 个**，`hsi_rel_hs300_20d` 对应 **1 个**。

## 1. 代码验证

### 1.1 投票聚合语义

`build_score_panel` 的 factor vote 逻辑在 `scripts/research_r578_macro_gated_portfolio.py`：

```text
lines 515-526:
    state = pl.col(f"_state_{pair[macro_id]}")
    active = state == 1 if pair.direction == high_state_better else state == 0
    vote = pl.when(active).then(1.0)
              .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
lines 527-529:
    support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes])
              / float(len(factor_pairs))
```

因此：
- `state is null` 的 vote 为 `None`，但 `fill_null(0.0)` 将其变为 **0.0**。
- 分母是 `len(factor_pairs)`，**不扣除 null vote**；null 被当作“非 active”，等价于反对票。
- 这与代码中同文件的 `support_fraction` helper 不一致：lines 199-215 明确 `if state is None: continue`，然后 `sum(votes) / len(votes)`，是 null-aware 的 support。`build_score_panel` 没有调用这个 helper，而是复制了一套 null-as-zero 表达式。

### 1.2 激活阈值与 fallback

```text
line 87:  MIN_ACTIVE_FACTORS = 2
lines 535-538:
    (pl.col(_support_{factor_id}) >= 0.5).cast(pl.Int8).alias(_active_{factor_id})
lines 542-548:
    fallback = pl.col(_n_active) < MIN_ACTIVE_FACTORS
    _weight_{factor_id} = 1 if fallback else _active_{factor_id}
line 576:
    active_factor_count = pl.col(_n_active)
```

关键语义：`_n_active` 是 **fallback 前**的 active factor 数；fallback 触发时所有 `_weight` 被强制为 1，但 `active_factor_count` 仍记录原始 `_n_active`，不会变成 13。因此：
- 正常 active 日：score 用 active factors 的 rank 加权（active 等权）。
- fallback 日：score 使用所有 13 个 factor，但 `active_factor_count` 仍可能为 0 或 1。
- 不能把 `active_factor_count == 13` 解释为 fallback；在 R578 面板中它表示原始 `_n_active=13`（本污染段没有这种日期）。

## 2. 宏观 null 日期核验

`R578._load_macro_frame`（lines 457-462）从 v3 extended timeseries 读取 macro；实测 `macro_frame` 日期范围为 `2018-01-02..2026-12-02`，共 2,163 行。

7 个停更 macro 的 macro value 首次 null 为 **2026-10-19**，并持续到 `2026-12-02`：

```text
ah_premium_chg_1m, ah_premium_z, hs300_turnover_z, margin_safety_z,
nh_nl_diff_20d, nh_nl_diff_z, shibor_tightness_z
```

`R576.state_frame` 使用 T-1 shift，因此这些 macro 的 `_state` 列首次 null 为 **2026-10-20**；2026-10-19 的 state 仍来自 2026-10-16 的 macro 值。报告因此分别标注：
- `macro_null_start = 2026-10-19`
- `state_null_start = 2026-10-20`

`hsi_rel_hs300_20d` 实际 null 日期：
- `2026-10-15`（macro value 为 null；state 首次 null 为 2026-10-16）
- `2026-11-23..2026-12-02`（macro value 为 null；R578 panel 截止 2026-11-05，不在本次 R578 `build_score_panel` 范围内）

因此背景中“hsi_rel 在 2026-12-02 null”是真实的，但不完整；R578 原始 panel 只受到 2026-10-15 这一个额外 null 的影响。

## 3. 数值验证方法与基座

使用 `backend/.venv/bin/python` 加载 `R578`，先调用 `R578.build_score_panel(ROOT)` 得到原始 panel；随后在内存中按源码 474-576 行重建 `_rank_*`、`_state_*`、votes、support、active/weight/score 中间列（不修改 R578 文件）。重建的 `score0` 与 R578 panel 对照：

```text
R578 panel rows: 338,017
finite score rows: 338,003 (14 non-finite rows in both series)
max |score0 - R578 score| on finite rows: 0.0
```

这确认重建逻辑没有引入语义漂移。

定义：
- `score0`: R578 当前语义，null vote fill 0，分母固定 `len(factor_pairs)`。
- `scoreA`: null-aware 语义，null vote 不参与分子也不参与分母；无任何非 null vote 时 support=None。
- `active_set0`, `active_setA`: support >=0.5 的 factor 集合。
- fallback: `n_active < 2`，权重全部置 1；`active_factor_count` 仍记录原始 n_active。

## 4. Support 与 active_factor_count 对比

### 4.1 clean 段 vs pollution 段

定义：
- clean `2025-10-14..2026-10-16`（244 panel dates；注意 2026-10-15 有 `hsi_rel_hs300_20d` 的额外 null，但未跨过 active threshold）
- pollution `2026-10-19..2026-11-05`（14 panel dates；7 个 macro 从 10-19 null，state 从 10-20 null）

| factor | clean score0 support mean/min | clean scoreA support mean/min | pollution score0 support mean/min | pollution scoreA support mean/min | pollution mean delta (A-0) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_cs_spread_60d` | 0.7152 / 0.3750 | 0.7152 / 0.3750 | 0.4911 / 0.2500 | 0.9107 / 0.5000 | +0.4196 |
| `ext_alt_hs300_dividend_yield` | 0.1934 / 0.0000 | 0.1934 / 0.0000 | 0.1571 / 0.0000 | 0.3929 / 0.0000 | +0.2357 |
| `ext_alt_hs300_fund_holding_ratio_low` | 0.1458 / 0.0000 | 0.1458 / 0.0000 | 0.1122 / 0.0000 | 0.1888 / 0.0000 | +0.0765 |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | 0.5061 / 0.0000 | 0.5061 / 0.0000 | 0.8929 / 0.5000 | 0.8929 / 0.5000 | 0.0000 |
| `ext_alt_hs300_holder_top10_share_chg_yoy` | 0.5031 / 0.0000 | 0.5038 / 0.0000 | 0.4464 / 0.2500 | 0.5893 / 0.2500 | +0.1429 |
| `ext_alt_hs300_idio_vol_20d_low` | 0.4022 / 0.0000 | 0.4022 / 0.0000 | 0.1633 / 0.0000 | 0.2286 / 0.0000 | +0.0653 |
| `ext_alt_hs300_idio_vol_40d_low` | 0.3173 / 0.0000 | 0.3173 / 0.0000 | 0.1633 / 0.0000 | 0.2286 / 0.0000 | +0.0653 |
| `ext_alt_hs300_idio_vol_60d_low` | 0.2807 / 0.0000 | 0.2807 / 0.0000 | 0.0595 / 0.0000 | 0.0893 / 0.0000 | +0.0298 |
| `ext_alt_hs300_lhb_event_count_20d_low` | 0.4276 / 0.0000 | 0.4276 / 0.0000 | 0.0238 / 0.0000 | 0.3333 / 0.3333 | +0.3095 |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 0.4109 / 0.0000 | 0.4109 / 0.0000 | 0.3571 / 0.2500 | 0.3571 / 0.2500 | 0.0000 |
| `ext_alt_hs300_short_ratio_low` | 0.2184 / 0.0000 | 0.2184 / 0.0000 | 0.2551 / 0.1429 | 0.5816 / 0.1429 | +0.3265 |
| `ext_alt_hs300_vol_of_vol_20d_low` | 0.2106 / 0.0000 | 0.2106 / 0.0000 | 0.0446 / 0.0000 | 0.0893 / 0.0000 | +0.0446 |
| `ext_alt_hs300_vol_of_vol_60d_low` | 0.3475 / 0.0000 | 0.3475 / 0.0000 | 0.0429 / 0.0000 | 0.1571 / 0.0000 | +0.1143 |

clean 段 score0 与 scoreA 的 active set 完全相同（0/244 日期不同），score 差异 0/69,510 symbol-date。clean 段唯一可见的 support 差异是 `holder_top10_share_chg_yoy` 的 `0.5031 -> 0.5038`，来自 2026-10-15 的 `hsi_rel_hs300_20d` null；没有跨过 0.5 阈值。

### 4.2 active_factor_count / fallback

污染段 14 个日期（2026-10-19..2026-11-05）：

```text
null-as-zero (R578): n_active = 2 on 1 date, 3 on 13 dates
                     fallback = 0/14 dates
null-aware:          n_active = 3 on 2 dates, 5 on 9 dates, 6 on 2 dates, 11 on 1 date
                     fallback = 0/14 dates
active-set 不同:      12/14 dates (85.7%); mean symmetric difference 2.75 factors
10-19 和 10-20 的 active sets 相同；差异从 10-21 之后出现
```

clean 段（244 dates）：

```text
null-as-zero active_factor_count distribution (date counts):
  1: 2, 2: 28, 3: 99, 4: 41, 5: 8, 6: 22, 7: 27, 8: 17
null-aware distribution: 完全相同
fallback: 2/244 dates in both semantics
active-set 不同: 0/244 dates; score 差异: 0/69,510 symbol-date
```

因此：null-as-zero 在污染段造成的是 **support 下移与 active set 组成错误**，不是新的 fallback；污染段 `_n_active` 仍为 2 或 3，fallback 没有触发。

### 4.3 score 分布差异

污染段（4,200 个 symbol-date；两种语义均有 4,186 个 finite score）：

| 指标 | R578 null-as-zero score0 | null-aware scoreA | 差异 |
| --- | ---: | ---: | ---: |
| mean | 50.108760 | 50.114091 | +0.005331 |
| median | 51.850547 | 51.810001 | -0.040546 |
| p05 | 15.790838 | 18.462274 | +2.671436 |
| p95 | 77.844975 | 75.958701 | -1.886274 |
| score 改变 symbol-date | — | — | 3,453 / 4,186 = 82.5% |
| 单行 delta 范围 | — | — | -77.919 .. +43.449 |

以全部 4,200 个 pollution symbol-date 为分母时，score 改变比例为 **3,453 / 4,200 = 82.2%**；4,200 中有 14 行在两种语义下都为 non-finite，不影响结论。

## 5. 73 个 R577A pair 中受影响的范围

从 `r577a_pair_level_gate_amendment_result.json` 的 `metrics.confirmed_finalists` 统计：

```text
73 个 confirmed pairs 中，macro_id 属于 8 个关注 macro 的为 33 个（45.21%）。
8 个 macro 的 pair 数:
  ah_premium_chg_1m       10
  ah_premium_z             7
  hs300_turnover_z         3
  margin_safety_z          2
  nh_nl_diff_20d           2
  nh_nl_diff_z             2
  shibor_tightness_z       6
  hsi_rel_hs300_20d        1
```

其中前 7 个自 2026-10-19 起 null 的 macro 共对应 **32/73 pairs**；`hsi_rel_hs300_20d` 再加 **1/73**，合计 **33/73 = 45.21%**。

注意：R578 原始 `build_score_panel` 的 panel 截止 2026-11-05，`hsi_rel_hs300_20d` 的 2026-11-23..12-02 null 不会进入本 panel；它只影响 R591/R592 extended panel 的后续扩展，不要把 12-02 null 计入 R578 的原始污染统计。

## 6. 结论判定

**假设判定：核心成立，但表述需修正。**

- 成立：`vote.fill_null(0.0)` + 固定 `len(factor_pairs)` 分母确实使 null state 成为 0 票；污染段 `_support` 大幅下降，active set 12/14 日期改变，score 82.2% symbol-date 改变。
- 不成立/不准确：污染段没有 fallback 触发；fallback 仅在 clean 段 2/244 日出现，且两种语义相同。`active_factor_count==13` 不是 fallback 标志；fallback 日原始 `_n_active` 是 0/1。
- 背景需补充：`hsi_rel_hs300_20d` 在 2026-10-15 也有 null（影响 clean 段一个极小 support 差异），并在 2026-11-23..12-02 再次 null；R578 panel 只覆盖前一处。

对 R599 主研究的意义：
- 如果 R599 要解释 R578 为什么在停更段改变选股/权重，应把 `null-as-zero` 的 **active set 组成变化**作为核心机制，而不是 fallback。
- 应单独报告 7 个停更 macro 的贡献（32 pairs）与 `hsi_rel_hs300_20d` 的 1 pair，不要把 12-02 的 hsi_rel null 混入 R578 panel。
- 修复方向应是将 support 改为 null-aware（分子和分母都只计非 null vote；无有效 vote 时返回 None），并保留 fallback `n_active<2` 的独立语义；不要改 `active_factor_count` 的含义。

## 7. 复现命令与限制

验证使用 `backend/.venv/bin/python`，以下操作均为只读；未修改 `scripts/research_r578_macro_gated_portfolio.py`，未发布 R599 结果。

```bash
cd /Users/ww/Project/hs300/backend
.venv/bin/python - <<PY
# 加载 R578，调用 build_score_panel(ROOT)，在内存中重建 _rank/_state/vote/support
# 并用 backend 的 Polars 计算 clean/pollution 段统计
PY
```

限制：本文验证的是 R578 原始 `build_score_panel` 的 score/active semantics；`R578.build_score_panel` 面板截止 2026-11-05，不覆盖 2026-11-23..12-02 的 extended panel。R591/R592 的 extended portfolio 结果不能直接混入本报告的 R578 panel 统计。
