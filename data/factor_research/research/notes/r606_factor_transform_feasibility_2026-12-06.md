# R606 现有因子变换/组合形式查重与可行性预研

> 性质：只读预研笔记。未创建 runner、未发布 ledger、未写任何数据文件（本 notes 除外）、未执行同步、未计算 IC/收益。
> 日期：2026-12-06；cwd=/Users/ww/Project/hs300；Python 3.12.13；Polars 1.44.1；Pandas 3.0.3。
> 结论上限：R606 即使通过统计筛查，也只能进入下一轮正式加一或组合确认；`active_version=null`，不生成订单、纸面目标或生产启用。

## 0. 结论摘要

- **R578 13 个因子的直接 Δfactor、20/40/60 残差波动期限斜率/曲率、`vol_of_vol_20d-60d` 差、`cs_spread_60d` 变化率，历史上都没有作为独立候选被逐字测过。** 对 `scripts/research_*.py` 260 个文件和 `data/factor_research/research/*.json` 699 个文件做结构化查重，`design.candidates`、`candidate_specs.factor_id`、`candidates.factor_id`、`factor_ids`、`members/components` 中均未找到这些变换的候选 ID；出现的只是原始因子、窗口替换或目录别名。
- **“组合/交互”这个大维度并非处女地。** R224/R227/R233 是财务因子的固定等权加性复合；R253 是 `min(rank_pct(...))` 最弱一环；R547 是 rank-z 固定权重复合；R578 是 13 因子 rank percentile 等权加宏观 gating。真正带乘法交互的前例是 R560B、R561、R563、R566，但全部 `rejected`。因此可以研究 R578 因子的新交互，但不能声称“因子交互”从未被探索。
- **用户给的两个交互示例数据可行性不佳。**
  - `dividend_yield × idio_vol_20d_low` 的 rank-product 覆盖 79.45%，但与 `dividend_yield` 的 55 个月平均截面 Spearman 达 **+0.8260**，不够“低相关”。
  - `holder_top10_share_chg_qoq × fund_holding_ratio` 的联合覆盖只有 **25.60%**；`fund_holding_ratio_low` 在干净价格面板上的原始覆盖仅 28.79%，低于 75% 门槛，按 fail-closed 不进入 R606。
- **rank 平方和截面 z-score 不产生新的 rank IC 信息。** `idio_vol_20d_low` 的 rank 平方与其原始因子的 Spearman 为 **1.000000**；1%/99% winsorized z-score 为 **0.999998**。它们可以作为复合权重的间距变换，但不能作为 R606 的新单因子候选。piecewise top-20% 虽有 0.6992 的 Spearman，但 80% 样本被压成同一个零值，横截面信息损失过大。
- **Top 3 推荐：**
  1. `r606_cs_spread_60d_logdrop_20d`：Corwin-Schultz 价差 20 日对数下降，覆盖 **83.14%**，与 R578 13 因子最大 `|mean ρ|` **0.1635**（`cs_spread_60d`，有符号 -0.1635）。
  2. `r606_idio_vol_20d_low_chg_20d`：20 日残差波动率反向因子的 20 日变化，覆盖 **83.14%**，最大 `|mean ρ|` **0.3701**（`idio_vol_20d_low`，+0.3701）。
  3. `r606_idio_vol_curve_stability_20_40_60`：20/40/60 日残差波动期限结构的负绝对曲率，覆盖 **83.22%**，最大 `|mean ρ|` **0.4605**（`vol_of_vol_60d_low`，+0.4605）。
- **R606 建议只测这 3 个候选，5 日主口径，BH family m=3，q≤0.20；与前一轮 R581 完全相同的 stable7 80/20 增量口径。** 不得在同一轮追加窗口、权重、阈值或符号搜索。

## 1. 研究边界与统一口径

### 1.1 本报告做了什么

- 完整阅读 `CONTRIBUTING.md` 与 `docs/secondary-development.md`，遵守研究合同、数据口径和只读边界。
- 对 `scripts/research_*.py`（260 个）与 `data/factor_research/research/*.json`（699 个）做原文 `rg` 与结构化 JSON 遍历；对 R22-R99 等只存在历史台账中的轮次，补查 `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/LEDGER.md`。
- 用 `alt_hs300_v5_2026_12_06` 构建 2022-05-05 至 2026-11-05 的 R604 口径 panel；另对 `alt_hs300_v4_2026_12_04` 做同字段逐值对照。
- 只计算变换后因子的覆盖率、有效日期、横截面宽度和 55 个月末的截面 Spearman 相关；**没有读取或计算这些候选的 5/20/60 日前向收益、IC、分组收益、置换 p 值或组合收益**。
- 没有修改 R578、R581、R604 或任何已发布结果；没有生成 JSON/sidecar/PNG；没有写入 ext_data 或 Parquet。

### 1.2 panel 定义

- 成员：`data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` 的逐日 HS300 成员。
- 样本：2022-05-05 至 2026-11-05，共 **1,093 个交易日 × 300 只 = 327,900 个成员-日**。
- 干净价格约束：与 `data/kline_daily_enriched` 的左连接中有 `close` 的成员-日为 **272,893**，对应 422 个 ever-member；没有干净价格的成员-日保留在分母中但候选置空。
- 覆盖率 = 最终候选非空且有限的行数 / 327,900。有效日期 = 当日至少 30 个非空候选的交易日数。
- 滚动变换先在 459 只 ever-member 的日夜线 ext panel 上计算，再与 r526 成员连接，避免成员缺口切断 20 日窗口。

### 1.3 相关口径

- 月度截面：每个月最后一个有数据的交易日，共 **55 个月末**。
- 每个候选 × 每个原始因子，在该日取两者非空交集的横截面 Spearman 相关，再对 55 个月取有符号均值。
- 主报告量是 `max |mean ρ|`，并标注对应原始因子与有符号均值；这是查重，不是 IC 或收益证据。
- 原始 13 因子按 R578 口径使用：`dividend_yield`、`fund_holding_ratio_low`、`holder_top10_share_chg_qoq`、`holder_top10_share_chg_yoy`、`lhb_event_count_20d_low`、`lhb_inst_net_buy_ratio_20d`、`short_ratio_low`、`idio_vol_20d_low`、`idio_vol_40d_low`、`idio_vol_60d_low`、`vol_of_vol_20d_low`、`vol_of_vol_60d_low`、`cs_spread_60d`。

### 1.4 v4/v5 数据校验

- v4/v5 均为 2,162 个分区、2018-01-02 至 2026-12-02、每分区 459 行、112 列（`symbol` + 111 fields）。
- 对上述 13 个原始字段取 2018-01-02 至 2026-11-05，共 983,637 个 symbol-day：逐值比较 **0 个非零差异、0 个 null mismatch**。
- v5 相对 v4 的差异集中在 R600 修复的宏观 scan 字段；本报告的股票级变换只使用上述 13 个字段，因此 v4/v5 对候选值等价。R606 应显式使用 v5，不得依赖 loader 的 v3 默认值。

## 2. 历史研究查重

### 2.1 a) 因子动量/变化率

**结论：未覆盖直接 Δfactor。**

- 未找到 `idio_vol_20d_low - lag20(idio_vol_20d_low)`、`cs_spread_60d` 的 20 日变化率，或 `vol_of_vol_20d_low - vol_of_vol_60d_low` 作为独立候选的脚本/JSON 定义。
- R575 对 `cs_spread_60d`、`idio_vol_20d_low`、`idio_vol_60d_low`、`vol_of_vol_20d_low` 做过原始水平值增量筛查，全部 `reject`；R581 的 19 个“未被任何已发布研究字面引用”的原始因子最终也为 0 个 finalist。二者都没有构造 Δfactor。
- R413 只做 `idio_vol_40d_low → idio_vol_20d_low` 的窗口替换，明确写着 “This tests one replacement only; it is not a new factor formula.” 其结果 train annual delta -1.67pp、test +0.37pp，gate 失败。
- `holder_top10_share_chg_qoq/yoy` 是原始股东持股比例的源级变化，不是对 13 个因子再做时间差；`m1_m2_scissors_chg_1m` 是宏观 conditioner 的月度差分，也不属于本类。

### 2.2 b) 因子交互/组合

**结论：加性复合、最弱一环、rank-z 复合和乘法 rank-product 都有前例；用户点名的两个精确交互对没有直接测过。**

- **固定等权加性复合**：
  - R224：`SG&A 水平 + 毛利率稳定性`，双因子交集覆盖 98.45%，组件相关仅 0.056；结论是“接近通过，但最近 12 个月仍亏损”，未采纳。
  - R227：`SG&A 水平 + 毛利率同比改善`，双因子覆盖 98.45%；发现集 -26.99% vs 对照 -19.84%，G1/G2 失败；全样本虽 +4.16%，仍不通过。
  - R233：四因子等权复合，四组件覆盖 98.45%，最大两两相关 0.1974；但发现集 -24.26%，且 G9 低于 R221，结论是“四因子不如三因子”。
- **最弱一环/非线性 min-rank**：
  - R253：`management_ocf_gm_min_rank = min(rank_pct(management_expense_ratio_4q_low), rank_pct(ocf_margin_4q), rank_pct(gross_margin_yoy_improvement_q))`。它改善双段 IC 和多项收益门槛，但最近一年、4x/5x 成本、净收益集中度失败，最终 `all_pass=false`。
- **rank-z 固定权重复合**：
  - R547 的 `cf_r547_*` 7 个财务复合因子使用 “daily cross-sectional rank z-score per member; sign encodes direction; mean-available composite”。7/7 全部 `rejected`，无 finalist。
- **真正的乘法交互**：
  - R560B：预期漂移 × 现金质量，`expectation_rank_pct × quality_rank_pct`，20/60 日全部 reject。
  - R561：股息 × 现金安全，`dividend_rank_pct × cash_safety_rank_pct`，包括 interaction 与 joint gate，全部 reject。
  - R563：资金确认 × 回购 × 低基金拥挤，interaction 候选涉及 `lhb_inst_net_buy_ratio_20d`、`lhb_event_count_20d_low`、`fund_holding_ratio_low`，60/20 日 interaction 均 reject。
  - R566：隔夜/日内收益分解 × 量价确认，interaction 仍 reject。
- **R578 本身**是 13 因子 rank percentile 的等权/宏观 gating 组合，不是乘法交互；macro vote 与 factor 的关系是状态门控，不是因子×因子。
- 用户点名的 `dividend_yield × idio_vol_20d_low` 与 `holder_top10_share_chg_qoq × fund_holding_ratio` 在脚本和 JSON 中没有逐字候选。

### 2.3 c) 因子非线性

**结论：非线性组合有前例，但单因子的 rank 平方/piecewise 未测，且多数形式在当前 rank-IC 口径下不产生独立信息。**

- R253 的 `min_rank` 是“最弱一环”非线性聚合，不是单因子 transform；结论如 §2.2。
- R547/R452 在复合内部使用 rank z-score，不是把 13 个 R578 因子的原始量纲改成独立 z-score 候选。
- 未找到 `idio_vol_20d_low` 的 rank 平方、top-20% ramp、或把 R578 单因子截面 z-score 作为独立候选的已发布定义。
- 但数学上，rank 平方与原 rank 的 Spearman 恒为 1；1%/99% winsorized z-score 仍与其原始因子为 0.999998。按项目 5 日 rank-IC 管线，它们不能提供新的单因子排序信息。piecewise top-20% 的秩相关降至 0.6992，但 80% 横截面被赋值为零，属于人为稀疏化，经济先验弱于直接连续变换。

### 2.4 d) 期限结构

**结论：单窗口替换与单腿 admission 有前例；20/40/60 斜率/曲率和 `vol_of_vol_20d-60d` 差未覆盖。**

- R413 只比较 `idio_vol_40d_low` 与 `idio_vol_20d_low` 的替换，未计算 20/40/60 的 slope/curvature。
- R440 单独研究 `vol_of_vol_20d_low` 的增量价值；5/20/60 日 q 分别为 0.7295/0.6868/0.6868，passing horizons 为空，`admitted=false`。
- R494 用 `vol_of_vol_60d_low` 做波动稳定腿替换，gate 失败，`rejected`。
- R578 同时保留 `idio_vol_20d/40d/60d_low` 和 `vol_of_vol_20d/60d_low` 作为独立加性腿；没有把它们压成期限斜率或曲率。保留多个高风险相关腿不等于已经测过期限结构。
- R575 对 `idio_vol_20d_low`、`idio_vol_60d_low`、`vol_of_vol_20d_low` 的原始水平值均 reject；这为“同样的水平腿不一定能通过”提供了负知识，但不否定新的 slope/curvature 形式。

### 2.5 用户指定轮次的直接回答

| 轮次 | 它实际测了什么 | 是否覆盖本任务变换 | 结论 |
| --- | --- | --- | --- |
| R213 | 60 日趋势效率，独立价量因子，后接质量/现金评分 | 否；不是 13 因子变换 | 2018-2020 强 (+82.33% vs +1.61%)，但 2021-2024 -65.45%、全样本 -28.31%，G3/G4/G5/G7/G8 失败，方向关闭 |
| R214 | 60 日风险调整动量 | 否；不是 Δfactor，也不是期限结构 | 验证期 -71.07%、全样本 -40.78%，近期尾部失败，方向关闭 |
| R217 | `up_beta - down_beta` 的条件 beta 不对称 | 否；属于价格风险因子水平形式 | 覆盖 92.31%，与风险调整动量相关仅 -0.038，但未转化为可交易收益 |
| R224/R227/R233 | 财务因子的固定等权加性复合 | 只覆盖“组合”，不覆盖乘法交互或 13 因子变换 | 三者均 rejected；R233 四因子弱于 R232 三因子 |
| R253 | `min(rank_pct(...))` 最弱一环 | 覆盖“min-rank 非线性组合”一般形式，不覆盖单因子 rank 平方/piecewise | IC 和多项收益改善，但近期、成本、集中度失败，rejected |
| R547 | 7 个财务 rank-z 固定权重复合 | 覆盖 rank-z 复合，不覆盖 13 因子单因子 transform | 0/7 finalist，全部 rejected |
| R560B/S561/S563/S566 | 乘法 rank-product 交互 | 覆盖“交互”构造范式，但不覆盖用户点名对 | 全部 rejected |

## 3. 变换候选数据可行性与相关

### 3.1 记号

- `x20 = idio_vol_20d_low`
- `x40 = idio_vol_40d_low`
- `x60 = idio_vol_60d_low`
- `v20 = vol_of_vol_20d_low`
- `v60 = vol_of_vol_60d_low`
- `cs = cs_spread_60d`
- `lag_k(z)` 为按 `symbol` 时间升序的 `k` 个交易日滞后；所有公式只使用 `t` 及以前的数据。

### 3.2 候选表

| 类别 | 预研候选 ID | 公式 | 方向先验 | 覆盖 | 有效日期 | 最大绝对均相关 | 最大相关因子 | 有符号均值 | 判定 |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- |
| a | `r606_idio_vol_20d_low_chg_20d` | `x20 - lag20(x20)` | 高：残差波动下降 | 83.14% | 1093 | 0.3701 | `idio_vol_20d_low` | +0.3701 | 候选 |
| a | `r606_idio_vol_20d_low_logdrop_20d` | `log(-lag20(x20)) - log(-x20)` | 高：波动对数下降 | 83.14% | 1093 | 0.3961 | `idio_vol_20d_low` | +0.3961 | 同源备选，落后 |
| a | `r606_cs_spread_60d_logdrop_20d` | `log1p(lag20(cs)) - log1p(cs)` | 高：价差收窄、交易成本下降 | 83.14% | 1093 | 0.1635 | `cs_spread_60d` | -0.1635 | Top 1 |
| a | `r606_vol_of_vol_slope_20_60` | `v20 - v60` | 高：近期波动稳定性优于长期基线 | 83.22% | 1093 | 0.6135 | `vol_of_vol_60d_low` | -0.6135 | 相关偏高，不选 |
| b | `r606_dividend_x_idiovol_rankprod` | `rank_pct(dividend_yield) × rank_pct(x20)` | 高：质量×低波 | 79.45% | 1093 | 0.8260 | `dividend_yield` | +0.8260 | 相关过高，不选 |
| b | `r606_holder_x_fundholding_rankprod` | `rank_pct(holder_top10_share_chg_qoq) × rank_pct(fund_holding_ratio_low)` | 高：筹码集中×机构持仓/低拥挤 | 25.60% | 1093 | 0.7016 | `holder_top10_share_chg_qoq` | +0.7016 | 覆盖率失败 |
| c | `r606_idiovol_rank_squared` | `rank_pct(x20)^2` | 高：单调放大高尾 | 83.22% | 1093 | 1.0000 | `idio_vol_20d_low` | +1.0000 | rank-IC 同构，不选 |
| c | `r606_idiovol_top20_ramp` | `clip((rank_pct(x20)-0.8)/0.2, 0, 1)` | 高：只奖励极端低波 | 83.22% | 1093 | 0.6992 | `idio_vol_20d_low` | +0.6992 | 80% 零值，稳健性差 |
| c | `r606_idiovol_zscore_winsor` | `(winsor(x20,1%,99%) - mean) / std` | 高：标准化低波 | 83.22% | 1093 | 0.999998 | `idio_vol_20d_low` | +0.999998 | rank-IC 同构，不选 |
| c | `r606_dividend_zscore_winsor` | `(winsor(dividend_yield,1%,99%) - mean) / std` | 高：标准化股息率 | 79.45% | 1093 | 0.999999 | `dividend_yield` | +0.999999 | rank-IC 同构，不选 |
| d | `r606_idiovol_slope_20_60` | `x20 - x60` | 高：近期残差风险低于长期基线 | 83.22% | 1093 | 0.3708 | `idio_vol_20d_low` | +0.3708 | 与 Δfactor 重叠，不选 |
| d | `r606_idiovol_slope_norm_20_60` | `(x20-x60)/(abs(x20)+abs(x60)+1e-12)` | 高：尺度无关的期限斜率 | 83.22% | 1093 | 0.4629 | `idio_vol_20d_low` | +0.4629 | 备选 |
| d | `r606_idiovol_curvature_signed` | `x20 - 2*x40 + x60` | 方向先验不足；高值经济含义不唯一 | 83.22% | 1093 | 0.2093 | `idio_vol_20d_low` | +0.2093 | 禁止用 IC 选符号 |
| d | `r606_idio_vol_curve_stability_20_40_60` | `-abs(x20 - 2*x40 + x60)` | 高：期限结构更平坦、无中期风险鼓包/塌陷 | 83.22% | 1093 | 0.4605 | `vol_of_vol_60d_low` | +0.4605 | Top 3 |
| d | `r606_vol_of_vol_slope_norm_20_60` | `(v20-v60)/(abs(v20)+abs(v60)+1e-12)` | 高：近期稳定性斜率 | 83.22% | 1093 | 0.5413 | `vol_of_vol_20d_low` | +0.5413 | 备选 |

补充说明：

- `fund_holding_ratio_low` 原始覆盖只有 94,393 / 327,900 = **28.79%**（干净价格约束后）；即使 `holder_top10_share_chg_qoq` 覆盖 75.79%，交集只有 25.60%。这是数据缺口的硬失败，不是相关性问题。
- 纯中心化 `z_dividend × z_idiovol` 的覆盖为 79.45%，与其最强原始因子的 `|mean ρ|` 仅 0.1808；但正乘积同时奖励“高股息×低波”和“低股息×高波”，方向不单调。对 rank-product 再做逐日 OLS 残差化，虽然把父因子相关压到约 0.107，却引入截面回归自由度且仍不能消除上述符号歧义，因此不列入 R606。
- 有符号曲率 `x20-2x40+x60` 的最大相关很低（0.2093），但观察到低相关本身不能决定符号。R606 只允许基于经济先验冻结方向；故使用“负绝对曲率=期限结构更平”的可解释形式，而不使用“先算相关再定方向”的事后选择。

### 3.3 Top 3 之间的月度截面相关

下表为 55 个月末的截面 Spearman 均值，括号内为月度绝对相关均值：

| 候选对 | 有符号均值 | 月度绝对均值 |
| --- | ---: | ---: |
| `cs_spread_logdrop × idio_vol_chg` | +0.0838 | 0.1172 |
| `cs_spread_logdrop × idio_vol_curve_stability` | -0.0021 | 0.0931 |
| `idio_vol_chg × idio_vol_curve_stability` | -0.1605 | 0.3090 |

三个候选的经济驱动分别来自微观交易成本、残差风险动量、跨期限风险形状，相关性结构支持作为同一小 family 同时测。

## 4. Top 3 推荐

### 4.1 第一名：Corwin-Schultz 价差 20 日收窄

- 研究 ID：`r606_cs_spread_60d_logdrop_20d`
- 公式：`log1p(cs_spread_60d[t-20]) - log1p(cs_spread_60d[t])`
- 方向：高值更好。高值表示高低价估计的有效买卖价差收窄，流动性改善/交易摩擦下降。
- 可行性：覆盖 83.14%、有效日期 1,093、中位横截面 248；与 13 原始因子最大 `|mean ρ|` 仅 0.1635。
- 排第一的理由：经济语义直接、与 R578 因子几乎正交、没有历史直接公式；R580-LA 已确认 `cs_spread_60d` 的 `shift(-1)` 在暴露前已用 `shift(1)` 归位，滚动窗口为 trailing，本轮再取 `lag20` 不引入未来信息。
- 风险：Corwin-Schultz 是高低价代理，不等于真实盘口价差；低频、停牌和涨跌停可能造成估计噪声。R575 已否定其原始水平值，这要求 R606 明确检验“变化率”而非水平值是否仍有增量。

### 4.2 第二名：20 日残差波动下降

- 研究 ID：`r606_idio_vol_20d_low_chg_20d`
- 公式：`idio_vol_20d_low[t] - idio_vol_20d_low[t-20]`
- 方向：高值更好。`idio_vol_20d_low = -annualized residual_vol_20d`，因此正差分表示过去 20 个交易日残差波动下降。
- 可行性：覆盖 83.14%、有效日期 1,093；与 13 原始因子最大 `|mean ρ|` 0.3701（自身 20 日水平），仍显著低于 0.70 的经验冗余线。
- 排第二的理由：直接利用低波动异常的时间改善，不改变 R578 原始低波因子的方向；比 `idio_vol_20d_low` 的 logdrop 版本相关更低，且差分单位是年化波动率，经济解释清楚。
- 风险：差分可能奖励“过去 20 日波动上升后回到均值”的短期均值回复，而非长期风险改善；必须由 20/60 日确认性披露判断持续性，不能在 5 日主筛中更换窗口。

### 4.3 第三名：残差波动期限结构稳定度

- 研究 ID：`r606_idio_vol_curve_stability_20_40_60`
- 公式：`-abs(idio_vol_20d_low - 2*idio_vol_40d_low + idio_vol_60d_low)`
- 方向：高值更好。三个 `_low` 字段都是负的年化残差波动；二阶差分刻画期限曲线的曲率。绝对值越接近 0，表示 20/40/60 日风险期限结构越平坦，没有中期波动鼓包或塌陷。
- 可行性：覆盖 83.22%、有效日期 1,093、中位横截面 248；与 13 原始因子最大 `|mean ρ|` 0.4605（`vol_of_vol_60d_low`），仍低于 0.70。
- 排第三的理由：R413 只比较过 20 日与 40 日窗口替换，R578 只是并列三腿；曲率平直度是新的期限结构形状，且与“下降/水平”候选的月度相关为 -0.1605。
- 风险：二阶差分对端点噪声敏感；绝对值损失了曲率方向，只保留偏离幅度。R606 只检验“平直度”先验，不能事后把公式改成有符号曲率再选方向。

### 4.4 不进入 Top 3 的方向

- 交互主示例不选：`dividend_yield × idio_vol_20d_low` 的相关 0.8260 过高；`holder_top10_share_chg_qoq × fund_holding_ratio` 覆盖 25.60% 硬失败。
- rank 平方、z-score 不选：它们与原始排名同构，不能增加新的单因子 rank IC；只能作为复合器内部的间距选择。
- piecewise top-20% 不选：80% 零值造成强并列和边界不稳定，经济先验也不如连续差异。
- 有符号期限曲率不选：低相关不是定向依据；在未看 IC 前无法唯一决定符号。
- `vol_of_vol` 斜率不选：原始差与父因子相关 0.6135，归一化后 0.5413；虽然可过 0.85 硬门，但新颖性和独立性弱于 Top 3。

## 5. R606 筛查设计

### 5.1 定位

```text
research_id = R606
research_type = statistical_screen
trial_family = r606_factor_transform_5d
active_version = null
portfolio_claim = false
```

R606 只回答“3 个预注册变换是否在 R526 PIT HS300 panel 上具有独立或增量横截面信息”。不回答问题以外的窗口、权重、阈值或组合收益。

### 5.2 样本与主口径

- 样本：2022-05-05 至 2026-11-05。
- 训练：2022-05-05 至 2024-12-31。
- 验证：2025-01-01 至 2025-10-13。
- 近期：2025-10-14 至 2026-11-05，仅披露，不参与选择。
- 主 forward horizon：**5 个交易日**，`close.shift(-5)/close - 1`，信号日收盘后生成，T+5 对齐；不允许把 5 日收益用于构造因子。
- 最小横截面：30。没有干净价格或候选组件缺失时置空，不补 0、不回退到原始因子。

### 5.3 冻结候选与方向

| 候选 | 方向 | 组件缺失规则 |
| --- | --- | --- |
| `r606_cs_spread_60d_logdrop_20d` | high | `cs` 或 `lag20(cs)` 非有限、或任一为负时整项为空 |
| `r606_idio_vol_20d_low_chg_20d` | high | `x20` 或 `lag20(x20)` 非有限时整项为空 |
| `r606_idio_vol_curve_stability_20_40_60` | high | `x20/x40/x60` 任一非有限时整项为空 |

- 每日先按 422 个干净价格成员的当前横截面做平均秩百分位，再接 R578/R581 的方向。
- 不做 winsorization、不调 exponent、不增加第二组窗口；窗口 20/40/60 与公式在预注册时冻结。
- 不根据训练相关或收益修改方向。

### 5.4 R581 增量口径对接

R606 直接复用 R581 的 stable7 增量方法，而不是用 R578 13 因子评分做替代基线：

1. stable7 baseline：`amount_level`、`bollinger_width`、`dividend_yield_quantile`、`fund_holding_ratio_absolute`、`max_return`、`turnover_level`、`vol_of_vol` 的日截面 rank-percentile 复合。
2. 候选 percentile：当日横截面 rank percentile，按上表 high 方向处理。
3. 合成：`0.8 * stable7_pct + 0.2 * candidate_pct`。
4. 增量 IC：在训练窗计算 `IC(combined) - IC(base)` 的逐日差，Newey-West lag=5，单侧正向检验。
5. FDR：对候选的增量训练 p 值做 BH-FDR；R581 的 `MAX_FDR_Q=0.20`，R606 沿用。
6. 近期只做诊断，不用近期 IC 反选方向或公式。

### 5.5 Gate

| 检查 | 门槛 |
| --- | --- |
| coverage | ≥ 75% |
| valid dates | ≥ 500 |
| minimum cross-section | ≥ 30 |
| train IC | ≥ 0.005 |
| validation IC | > 0 |
| incremental train directional delta | > 0 |
| incremental NW p | ≤ 0.20 |
| BH q | ≤ 0.20 |
| stable7 correlation | ≤ 0.85 |
| recent policy | report only |

说明：覆盖与相关预研已显示 Top 3 大概率通过 coverage/valid dates；stable7 相关仍需 R606 冻结后实测，不能用本报告对 13 因子的相关代替。

### 5.6 BH family

```text
family_id = r606_factor_transform_5d
m = 3
hypotheses = {
  r606_cs_spread_60d_logdrop_20d,
  r606_idio_vol_20d_low_chg_20d,
  r606_idio_vol_curve_stability_20_40_60
}
p_source = incremental_train_newey_west_lag_5
q_method = benjamini_hochberg_within_above_family
q_threshold = 0.20
```

- BH family 固定为 3，不能因为某个候选未通过 coverage 就临时加入第 4 个后备候选并冒充同一 family。
- 20/60 日只作单项稳健披露，不进入 5 日选择的 BH family，也不能用“20 日更好”替换主口径。
- 若未来要做多 horizon 选择，必须新建预注册和独立 family；不能在本轮事后扩张。

### 5.7 决策规则

- 3 个候选任一通过全部冻结 gate：最多 `watch_only`，进入下一轮正式加一确认；不产生组合收益声明。
- 通过候选在正式确认前不得改公式、方向、窗口、权重、样本或 gate。
- 3 个候选全部失败：R606 记录负知识并关闭该 transform set；不再在 2022-2026 同一段上追加平方、分段、交互残差或窗口搜索。
- 即使 3 个全部通过，也不能直接替换 R578；必须另做与 R578 13 因子模型的 add-one 对比、成本压力、验证期和近端披露。

## 6. 复现与验证边界

- 历史查重入口：`rg` 搜索 `scripts/research_*.py`、`data/factor_research/research/*.json`；结构化遍历 `design/candidates`、`candidate_specs.factor_id`、`candidates.factor_id`、`factor_ids`、`members/components`。
- 数据入口：`data/ext_data/alt_hs300_v5_2026_12_06/timeseries/date=*/part.parquet`；对照入口：`data/ext_data/alt_hs300_v4_2026_12_04/timeseries/date=*/part.parquet`。
- 成员入口：`data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` 的 `query_date`。
- 价格完整性入口：`data/kline_daily_enriched/date=*/part.parquet` 的 `close`。
- 月度相关实现：每月的最后一个交易日，对 `date` 内候选与原始因子的非空交集先取平均秩，再算 Pearson（等价 Spearman），对 55 个月取有符号均值。
- 本报告没有运行回测、组合模拟、订单生成、数据同步、IC 计算或置换检验；因此所有结论仅为数据可行性和下一轮预注册设计。
- 边界：HS300 r526 成员和行业 vintage 是项目重建输入，不是 provider 原生 PIT 快照；剩余幸存者偏差与当前行业回填风险由后续正式研究继承。v5 仍有 R600 已记录的 2 个 AH 字段阻塞和若干 stale 宏观字段，但本报告 Top 3 只用股票级价格/波动字段，不使用这些宏观字段。

## 7. 一句话结论

**R606 应把“现有因子变换”收缩为三个可审计的新形式：价差收窄、残差波动下降、残差波动期限结构平直度；交互与非线性 rank 变体因覆盖、相关性或 rank 同构性不进入本轮。**
