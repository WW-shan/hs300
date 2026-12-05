# 下一轮研究设计：幸存者偏差披露、窗口扩展与未测因子（2026-12-04）

> 性质：只读调查结果 + 预注册草案。本文不产生新收益结论，不启用任何策略/因子版本，不生成订单或纸面目标。
> 基线：`main` @ `44960e89`。
> 所有数字由主代理在本轮**独立实测**（`backend/.venv/bin/python` + polars 1.44.1）复现，不依赖子代理报告，也不依赖既有文档的转述。
> 与 `docs/superpowers/specs/2026-12-04-r578-forward-prerequisite-design.md`（下称「前向设计」）互补：那份回答「R578 能否前向运行」，本文回答「下一步该找什么新因子、怎么回测」。

---

## 0. 摘要：本轮最重要的发现

**R578 及其全部前身（R530/R547/R575…）的横截面已被系统性削掉已退市/被剔除的成分股，且既有文档从未量化这一损失。**

- 排除 6 个污染分区后，`data/kline_daily_enriched` 全历史（2157 个干净分区，2018-01-02…2026-12-02）**只出现过 301 个 symbol**：
  300 个恰好等于 `data/hs300/current_members.json`（`as_of=2026-12-03`, `source=csindex`）+ 1 个 `601059.SH`。
- R526 冻结 bundle 的成员名单覆盖 **460 个 symbol**，其中 **159 个在干净 K 线里完全没有价格数据**
  （另有 9 个连污染分区也没有，即彻底缺失）。
- R578 窗口（2022-05-05…2026-11-05，1093 个 session）实测有效横截面：
  `r526 当日 300 名单 ∩ K 线` = **min 208 / median 248 / max 300**；缺失 **min 0 / median 52 / max 92**；
  **637/1093 个 session 的有效横截面 < 250**；`have<200` 为 0，`have<30` 为 0。

前向设计只写了「回测整段按当前名单过滤，存在幸存者偏差」，**没有量化到研究面板本身的横截面损失**。
本轮把它量化到 `median 52/300`（约 17.3%），并证明这不是随机缺失，而是**按「是否仍在当前名单」条件性缺失**——
即典型的幸存者偏差。R578 的全样本超额 +12.23% 与验证期 -0.68% 都在这个被削过的横截面上算出，
**其证据强度必须相应下调**。

这是本轮最高优先级的新证据（P0-A），必须先披露，再谈新因子。

---

## 1. 项目研究全史（五阶段）

| 阶段 | 研究编号 | 性质 | 结局 |
| --- | --- | --- | --- |
| 探索期 | R001–R399 | 广泛试因子、资产、窗口 | 大量负知识；沉淀 `data/research/*` 缓存与外部数据 |
| 严格验证期 | R400–R527 | 参数 MC、bootstrap、FDR | 建立 P1–P4 参数族与 `research_evidence` 因子库 |
| PIT 重建期 | R524–R528 | 统一 PIT bundle | R526 冻结 bundle 成为唯一成员/行业/必需字段来源 |
| 合同化期 | R530–R574 | 研究合同、标准验证套件、台账 | `ResearchResultEnvelope` / `publish_research_artifacts` / `standard_validation` |
| 宏观门控期 | R575–R578 | 未用因子增量筛 + 宏观门控组合 | **唯一 `admitted_for_research` = R578（14/14 门禁）** |

R578 已知限制（既有文档已披露）：全样本超额 +12.23%、**验证期 -0.68%**、
GBM 合成路径 median excess 为负、R577A 的 73 pair 与 R578 同样本、非独立 OOS。

**本轮新增限制**：上述全部指标均在 median 248/300 的被削横截面上算出（§2）。

---

## 2. 幸存者偏差量化（本轮核心新证据）

### 2.1 K 线历史只覆盖「当前 HS300 名单」

实测（排除 §3 的 6 个污染分区后，2157 个分区）：

| 项 | 值 |
| --- | --- |
| 干净 K 线出现过的 distinct symbol | **301** |
| `current_members.json`（`as_of=2026-12-03`, `source=csindex`） | **300** |
| 干净 K 线 − 当前名单 | `['601059.SH']`（1 个） |
| 当前名单 − 干净 K 线 | 空 |
| `date=2026-12-02` 分区 symbol 集合 == 当前名单 | **True**（300 行 / 300 distinct） |

即：K 线库从未包含任何「已退市或已被剔除出 HS300」的股票的历史价格。

### 2.2 R526 名单 vs K 线覆盖

| 项 | 值 |
| --- | --- |
| R526 `daily_snapshots.parquet` | (424200, 4)，1414 sessions，每 session 恰好 300 |
| R526 distinct symbol | **460** |
| R526 symbol 不在当前名单 | **160** |
| R526 symbol 在干净 K 线中**完全无数据** | **159** |
| R526 symbol 连污染分区也无数据（彻底缺失） | **9** |

彻底缺失的 9 个：`000627.SZ 000671.SZ 000961.SZ 600068.SH 600297.SH 600705.SH 600837.SH 601198.SH 601989.SH`。

另有 150 个 symbol **仅出现在 5 个污染分区**（2026-10-16/19/20/21/22，见 §3），
说明这些股票的价格**只**在全市场快照日被抓到过一次——恰好反证了「K 线库平时只抓当前 300」。

### 2.3 R578 窗口的横截面损失

对 R578 窗口 1093 个 session，逐日计算 `r526 当日名单 ∩ K 线有收盘价的 symbol`：

| 指标 | min | median | max |
| --- | ---: | ---: | ---: |
| 有效横截面 `have` | **208** | **248** | **300** |
| 缺失 `want − have` | 0 | **52** | **92** |
| K 线当日行数 | 284 | 297 | 301 |

- `have < 200` 的 session：**0**
- `have < 250` 的 session：**637 / 1093（58.3%）**
- `have < 30` 的 session：**0**（因此 `MINIMUM_CROSS_SECTION=30` 这道门从未触发，掩盖了问题）

逐日示例：

| date | K 线行数 | r526 want | 交集 have | 缺失 |
| --- | ---: | ---: | ---: | ---: |
| 2022-05-05 | 286 | 300 | 209 | **91** |
| 2023-01-03 | 293 | 300 | 220 | 80 |
| 2024-06-03 | 297 | 300 | 239 | 61 |
| 2026-11-05 | 300 | 300 | 300 | 0 |

**形态**：缺失量随时间单调下降（91 → 80 → 61 → 0），即「越早的日期，被剔除的成分越多」。
这不是数据质量噪声，而是**幸存者偏差的标准形态**。

### 2.4 为什么这很重要

1. R578 的选股域事实上是「r526 日名单 ∩ 当前 HS300 名单」，而不是「r526 日名单」。
   被剔除的成分（多为经营恶化、股价下跌后被指数剔除）系统性缺席，
   因此**组合收益被系统性高估**（做多端避开了未来的输家）。
2. 现有文档把这一偏差写成「回测整段按当前名单过滤，存在幸存者偏差」，
   但把它当成**已知但未量化**的脚注；实际上它削掉了 median 17.3% 的横截面，
   且在 58.3% 的 session 超过 50/300。
3. R578 的 `MINIMUM_CROSS_SECTION=30` 从未触发（min have = 208），
   所以覆盖率类门禁**无法**发现这个问题。
4. 因此 R578 的 `admitted_for_research` 状态需要一份**带日期的 amendment** 披露本节数字，
   而不是继续当作无偏证据使用（历史结果字节不可原地改写，见 `docs/research-standard.md` §4）。

### 2.5 结论

- R578 的 +12.23% 全样本超额、-0.68% 验证期超额、excess Sharpe 0.853
  均应读作「**在被削掉 median 52/300 横截面的样本上**」的指标。
- 验证期超额为负与幸存者偏差**方向一致**（偏差在早期最大，验证期较晚、缺失较少，
  真实 alpha 反而更弱）。
- 任何后续研究若仍使用同一 K 线库，**必须**在预注册中显式声明本节数字，
  并把「缺失率」作为一等指标报告。

---

## 3. K 线分区污染（3 类，已复现）

2163 个分区的行数直方图：正常区间 228–301；异常值 `{1: 1, 5563: 1, 5566: 1, 5567: 2, 5570: 1}`。

| 分区 | 行数 | 性质 |
| --- | ---: | --- |
| `date=2026-10-15` | **1** | 非交易日（`kline_index_daily` 无该分区；r526 sessions 也不含 10-15）。仅 `002294.SZ`，open 30.02 / close 30.58 |
| `date=2026-10-16` | 5570 | 全市场快照（含 5263–5271 个非 HS300，如 `000002.SH`、`920000.BJ`…） |
| `date=2026-10-19` | 5563 | 同上 |
| `date=2026-10-20` | 5567 | 同上 |
| `date=2026-10-21` | 5566 | 同上 |
| `date=2026-10-22` | 5567 | 同上 |

补充实测：

- 污染同时存在于 `data/kline_daily` 与 `data/kline_daily_enriched`（两者行数直方图完全一致）。
- 这 5 天 HS300 的 300 个 symbol 仍全部命中（10-16 缺 `601059.SH`）。
- `kline_index_daily` 最后分区为 `2026-11-20`；`date=2026-10-16` 有 562 行。
- `601059.SH` 在干净 K 线中有 861 个日期（2023-02-01 起，2026-09-14 止），不在当前名单内。
- 10-08…10-16 期间 `601059.SH` 缺失、`002294.SZ` 多余（替代异常，待查）。

**影响**：任何不显式过滤这 6 个分区的横截面统计都会把 5000+ 非 HS300 股票混入；
`r530::_full_prices()` 与 `research_builtin_parameter_families._enriched_panel()`
都用 `glob("date=*/part.parquet")` 全量扫描，**因此 R530/P2/R578 全部已受污染分区的潜在影响**。
（R578 窗口内这 5 天恰好落在 2026-10-16…10-22，属 `RECENT` 段。）

---

## 4. ext 停更字段是 26 个（既有文档只写 7 个）

`data/ext_data/alt_hs300_v3_2026_12_02/timeseries`：2163 分区，每分区固定 **459 行**，110 列（含 `symbol`；
parquet 内**无 `date` 列**，需从目录名注入）。`date=2026-12-02` 全空字段 **26 个**，健康字段 **83 个**。

各字段「最后一次有非 null 值」的日期：

| 最后有效日 | 字段 |
| --- | --- |
| 2024-08-16 | `northbound_net_buy_20d`（永久退役） |
| 2026-10-16 | `ah_premium_chg_1m` `ah_premium_z` `hs300_turnover_chg_20d` `hs300_turnover_z` `if_net_short_chg_1m` `margin_safety_chg_20d` `margin_safety_z` `nh_nl_diff_20d` `nh_nl_diff_z` `shibor_tightness_z` `top30_amount_share_z` `turnover_hhi_z`（12 个） |
| 2026-11-13 | `m1_m2_scissors_chg_1m` |
| 2026-11-20 | `beta_asymmetry_120d` `hsi_rel_hs300_20d` `idio_vol_20d_low` `idio_vol_40d_low` `idio_vol_60d_low` `market_down_beta_60d_low` `market_skew_60d_low` `price_delay_60d`（8 个） |
| 2026-12-01 | `etf_share_chg_1m` `etf_share_chg_3m` `hs300_turnover_chg_20d_ext2017` `hs300_turnover_z_ext2017`（4 个） |

逐日全空字段数：`2026-11-05` **13** / `2026-11-06` **13** / `2026-11-13` **13** /
`2026-11-20` **16**（多出 `pledge_ratio_low` `pledge_ratio_chg_1m_low` `m1_m2_scissors_chg_1m`）/
`2026-12-01` **22** / `2026-12-02` **26**。

**对 R578 的直接影响**：R578 的 13 个 `FACTOR_DIRECTIONS` 因子列在 11-05 与 11-20 **都存在且 null 数完全一致**
（`dividend_yield` 180、`fund_holding_ratio_low` 269、`short_ratio_low` 274、
`idio_vol_*` / `vol_of_vol_*` / `cs_spread_60d` 各 160），
说明 R578 窗口内这些列**并非全空**，前向设计 §3B 关于「7 个停更字段」的结论需要与本节 26 个字段口径对齐。

**重建可行性分级**：

| 类别 | 字段 | 可行性 |
| --- | --- | --- |
| 本地可重建 | `shibor_tightness_z` | ✅ `data/research/macro/shibor.parquet`（…2026-11-13，2405 行） |
| 依赖成员名单 | `turnover_hhi_z` `top30_amount_share_z` `hs300_turnover_z` `hs300_turnover_chg_20d` `nh_nl_diff_20d` `nh_nl_diff_z` | ⚠️ 需 r387/r526 日名单 + K 线 |
| 需外部重采 | `ah_premium_*` `margin_safety_*` `if_net_short_chg_1m` `etf_share_chg_*` `beta_asymmetry_120d` `hsi_rel_hs300_20d` `market_down_beta_60d_low` `market_skew_60d_low` `price_delay_60d` `idio_vol_*_low` | ❌ 需 AkShare / 外部源（**用户决策**） |

注：`data/research/r194_ah`、`data/research/r178_margin_account` **不存在**，
因此 `ah_premium_*` 与 `margin_safety_*` 目前无本地替代。

---

## 5. 因子库「真正未测」的因子只有 7 个

`data/factor_research/catalog/library_manifest_2026-12-03_v2.json`：

- `records` = **258**；`library_state`：`catalog_only` **140** / `research_evidence` **118**
- `data_class`：`price` 123 / `financial` 57 / `flow` 38 / `macro` 20 / `industry` 10 / `sentiment` 10

140 个 `catalog_only` 中：**117 个 research 全 null**，23 个有部分 research（**全部**是 `ext_alt_hs300_*`）。

扫描全部 568 个 `data/factor_research/research/*.json`（约 106 MB）后，
**只有 7 个 `catalog_only` 因子从未被任何研究 JSON 引用**：

| factor_id | kind | warmup | scale_free | data_class | pit_status | direction | cross_section_type |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| `amplitude_trend_20_60` | virtual | 61 | True | price | not_applicable | none | unknown |
| `atr_14` | base | 1 | **False** | price | not_applicable | none | unknown |
| `mom_accel_20_60` | virtual | 1 | True | price | not_applicable | none | unknown |
| `rsi_14_delta_5d` | virtual | 6 | True | price | not_applicable | none | unknown |
| `vol_regime_5_60` | virtual | 61 | True | price | not_applicable | none | unknown |
| `vol_trend_5_10` | virtual | 1 | True | price | not_applicable | none | unknown |
| `vol_trend_5_60` | virtual | 60 | True | price | not_applicable | none | unknown |

### 5.1 这 7 个因子可算（已实测）

- 全部在 `backend/app/factors/registry.py` 有注册（L141 `_base("atr_14")`；
  L155 / L218 / L250 / L255 / L275 / L280 `_virtual(...)`）。
- 表达式分发在 `backend/app/strategy/scoring.py`（L266 `atr_pct`、L279 `vol_trend_5_10`、
  L332 `vol_trend_5_60`、L346 `mom_accel_20_60`、L348 `rsi_14_delta_5d`、
  L359 `vol_regime_5_60`、L364 `amplitude_trend_20_60`）。
- `backend/app/backtest/matrix.py`（L4074–L4086、L4235、L4302、L4378–L4424）与
  `backend/app/indicators/pipeline.py`（L180、L222、L332、L348、L498）另有引用。
- `atr_14` 在 `pipeline.py` L500 由 `_tr` 经 `ewm_mean(alpha=1/14, adjust=False)` 物化。

**实测计算路径**（本轮已跑通）：`kline_daily_enriched` 只有 15 列
（`symbol date open high low close volume amount raw_close raw_high raw_low turnover_rate
consecutive_limit_ups consecutive_limit_downs quote_ts`），
**不含** `amplitude` / `atr_14` / `momentum_20d` / `momentum_60d` / `rsi_14` / `vol_ma5` / `vol_ma10` / `prev_close`。
因此必须先 `compute_indicators(base, needed={...})`，再用 `scoring_value_expr(columns, name)` 取表达式。

依赖闭包（`scoring_dependencies` 实测）：

| factor | 依赖列 |
| --- | --- |
| `amplitude_trend_20_60` | `amplitude` |
| `atr_14` | `atr_14`（base，`pipeline.py` 物化） |
| `mom_accel_20_60` | `momentum_20d`, `momentum_60d` |
| `rsi_14_delta_5d` | `rsi_14` |
| `vol_regime_5_60` | `close` |
| `vol_trend_5_10` | `vol_ma5`, `vol_ma10` |
| `vol_trend_5_60` | `volume` |

在 2021-01-01…2026-11-05 的 438820 行（5574 symbols，含污染分区）上试算结果（**仅验证可算性，非 IC 证据**）：

| factor | nulls | non-null | min | max |
| --- | ---: | ---: | ---: | ---: |
| `amplitude_trend_20_60` | 44393 | 394427 | -0.620 | 1.267 |
| `atr_14` | 0 | 438820 | 0.0 | 124.98 |
| `mom_accel_20_60` | 44393 | 394427 | -4.242 | 0.915 |
| `rsi_14_delta_5d` | 27838 | 410982 | -88.73 | 100.0 |
| `vol_regime_5_60` | 44393 | 394427 | 0.0 | 3.424 |
| `vol_trend_5_10` | 29042 | 409778 | -0.640 | 0.959 |
| `vol_trend_5_60` | 44092 | 394728 | -0.813 | 8.121 |

注意 `atr_14` 的 `scale_free=False`（原值），横截面比较需先中性化或改用 `atr_pct`。
注意 `rsi_14_delta_5d` 触顶 100.0（`rsi_14` 饱和导致 delta 恒为 0 的边界），
需在预注册中声明 clip/winsorize 口径。

### 5.2 不是「未测」的因子（避免误判）

- `vol_trend_5_60` 出现在 `scripts/research_r560e/f_event_drift_confirmation.py`（L76 / L103 / L1034），
  但**仅作为 `SCORING_FACTORS` 的附件列**，其研究 JSON 中 **0 次**出现 → 无 IC 证据，仍属未测。
- 另有 48 个 `catalog_only` 因子在 `scripts/*.py` 中也未被引用（如 `momentum_20d`、`rsi_6`、`uf_*`、`cf_*`），
  但它们**在 research JSON 中有引用** → 已有证据，不是未测。
- 23 个有部分 research 的 `catalog_only` 因子全部是 `ext_alt_hs300_*`，已在 R575 覆盖。

---

## 6. r387 成员名单 = r526 严格超集（零污染窗口扩展）

| 项 | r387 | r526 |
| --- | --- | --- |
| 路径 | `data/research/r387_membership/daily_snapshots.parquet` | `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` |
| shape | (427500, 4) | (424200, 4) |
| 列 | `query_date update_date symbol name` | 同 |
| sessions | **1425** | 1414 |
| 每 session symbol 数 | 恰好 300 | 恰好 300 |
| `query_date` 范围 | 2020-12-31 → **2026-11-20** | 2020-12-31 → 2026-11-05 |
| distinct symbol | 460 | 460 |

**逐行一致性（实测）**：在 1414 个共同 session 内，
`(query_date, symbol)` 双向 anti-join 均为 **0 行**，`name` 差异 **0 行**。

**r387 多出的 11 个 session**：
`2026-11-06 11-09 11-10 11-11 11-12 11-13 11-16 11-17 11-18 11-19 11-20`，每 session 300 symbol。

**兼容性**：`scripts/research_r530_unified_factor_library_mc.py::load_pit_membership`
硬编码读 R526 路径并强制 `counts == [300]`。r387 满足该校验，
因此**可以**在不改校验逻辑的前提下替换数据源（但需作为**新研究版本**，不得改 R526/R578 冻结字节）。

R526 bundle 其余文件（**注意日期不一致**）：

| 文件 | shape | 日期范围 | symbols |
| --- | --- | --- | ---: |
| `alt_hs300_required_fields.parquet` | (983637, 8) | 2018-01-02 → 2026-11-05 | 459 |
| `five_leg_required_fields.parquet` | (983637, 6) | 2018-01-02 → 2026-11-05 | 459 |
| `industry_history.parquet` | (11981, 3) | `effective_date` 1990-01-01 → **2026-10-14** | 5575 |
| `daily_snapshots.parquet` | (424200, 4) | 2020-12-31 → 2026-11-05 | 460 |

**关键约束**：即使成员名单能推到 2026-11-20，`alt_hs300_required_fields` 与
`five_leg_required_fields` 仍止于 2026-11-05，`industry_history` 止于 2026-10-14。
因此「窗口扩展」只能扩**价格/因子**部分，不能扩 R578 依赖的必需字段部分。

---

## 7. R578 runner 参数（供新版本对齐）

`scripts/research_r578_macro_gated_portfolio.py`：

```
START = 2022-05-05   TRAIN_END = 2024-12-31
VALIDATION_START = 2025-01-01   VALIDATION_END = 2025-10-13
RECENT_START = 2025-10-14   END = 2026-11-05
MAX_POSITIONS = 10   MAX_HOLD_DAYS = 60   INDUSTRY_CAP = 3
STOP_LOSS = -0.12   MIN_ACTIVE_FACTORS = 2
COSTS = ("2x","3x","5x")   GBM_PATH_COUNT = 100
GBM_EVALUATION_DAYS = 504   TRIAL_FAMILY = "r578_macro_gated_portfolio_v5"   TRIAL_SEED = 578
FACTOR_DIRECTIONS = 13 个 ext_alt_hs300_* 因子（dividend_yield / fund_holding_ratio_low /
  holder_top10_share_chg_qoq / holder_top10_share_chg_yoy / lhb_event_count_20d_low /
  lhb_inst_net_buy_ratio_20d / short_ratio_low / idio_vol_20d_low / idio_vol_40d_low /
  idio_vol_60d_low / vol_of_vol_20d_low / vol_of_vol_60d_low / cs_spread_60d）
```

调用链：`build_score_panel()` → `_load_membership()` → r547 → r530 `load_pit_membership`；
`_load_price_panel()` → r547（读 `kline_daily_enriched`，`LOAD_START`/`END` 过滤）；
`_load_factor_frame()` → `load_existing_ext_factors`；`_load_macro_frame()` → `load_existing_market_factors`。

**R578 实测结果**（`data/factor_research/research/r578_macro_gated_portfolio_result.json`）：

| 指标 | 值 |
| --- | --- |
| `excess_hs300_annual`（全样本年化超额） | **0.12233467** |
| `excess_hs300_recent` | 0.10757776 |
| `excess_sharpe` | 0.85304684 |
| `validation_excess_hs300_annual` | **-0.00679441** |
| `stress_3x_excess_annual` | 0.11542502 |
| `control_relative_metrics/excess_hs300_annual` | 0.07932109 |
| `strategy_return`（全样本） | 0.6754 |
| `hs300_return`（全样本） | 0.02573456 |
| `equal_weight_hs300_return`（全样本） | 0.56250952 |
| `returns_observations` | 1093 |
| `status` | `qualified_for_excess_review` |
| 门禁 | 14/14 全部 True |

**这些数字全部在 §2 的被削横截面（median 248/300）上算出。**

---

## 8. 可复用 runner 模板

`scripts/research_r575_untapped_incremental_screen.py`（`research_type="statistical_screen"`）：

```
HORIZON = 5   MINIMUM_CROSS_SECTION = 30   MINIMUM_COVERAGE = 0.75
MINIMUM_VALID_DATES = 500   MINIMUM_TRAIN_IC = 0.005
MAX_INCREMENTAL_P = 0.20   MAX_FDR_Q = 0.20   MAX_STABLE7_CORRELATION = 0.85
START = 2022-05-05   TRAIN_END = 2024-12-31
VALIDATION = 2025-01-01…2025-10-13   RECENT_START = 2025-10-14   END = 2026-11-05
```

使用的项目组件：
`ResearchResultEnvelope` / `publish_research_artifacts` /
`build_standard_validation_receipt` / `check_standard_validation_constraints` /
`calculate_rank_ic` / `pairwise_cross_sectional_correlation` / `stats_v2`。

**注意**：R575 的 `CANDIDATES` 全是 `ext_alt_hs300_*`，走 `load_existing_ext_factors`。
§5 的 7 个纯价量因子**必须**走 `compute_indicators` + `scoring_value_expr` 路径（已实测可行）。

R530 的 `_full_prices()`（L250）读 `kline_daily_enriched`，`LOAD_START=2019-01-01`，
`glob("date=*/part.parquet")` 全量扫描（**会吃到 §3 的污染分区**）。

提交前必跑（`docs/research-standard.md` §6）：

```bash
python3 scripts/audit_research_conformance.py
python3 scripts/audit_research_research_assets.py
python3 scripts/audit_research_contract.py
cd backend && uv run --frozen pytest tests/test_research_conformance_contract.py \
  tests/test_research_hygiene.py tests/test_research_contract.py -q
cd .. && git diff --check
```

---

## 9. 下一步设计（按「能否产生新证据」排序）

### P0-A — 幸存者偏差披露（最高优先，纯文档 + 1 份 amendment）

**目标**：把 §2 的量化结果写成不可篡改的证据，并给 R578 打带日期的 amendment。

- 新增 `data/factor_research/research/r578_survivorship_bias_disclosure_<date>.json` + `.md` + `.sha256`
  （`research_type="attribution"` 或 `derived_analysis_only`，引用 R578 结果哈希）。
- 内容：§2.1–§2.4 全部数字、逐日 `have` 分布、9 个彻底缺失 symbol、159 个无干净 K 线 symbol。
- **不得**改写 `r578_macro_gated_portfolio_result.json` 的字节。
- **不得**据此宣称 R578 结论被推翻——只能披露偏差幅度，并说明其方向（高估做多端）。

**验收**：sidecar 校验通过；`audit_research_conformance.py` 无未分类 runner；
`research_type` 明确；引用 R578 结果 SHA-256。

### P0-B — K 线数据完整性修复（可并行）

**目标**：消除 §3 的 6 个污染分区对后续所有横截面统计的影响。

- `date=2026-10-15`：非交易日、仅 1 行 → 应删除（或标记为隔离分区）。
- `date=2026-10-16/19/20/21/22`：全市场 5563–5570 行 → 应过滤到 HS300 名单，
  或标记为全市场快照分区并在 loader 层排除。
- 同时覆盖 `data/kline_daily` 与 `data/kline_daily_enriched`（两者必须一致）。
- 排查 `601059.SH` / `002294.SZ` 的替代异常（10-08…10-16 期间）。
- **约束**：修复必须是**新增隔离/标记机制 + loader 层过滤**，不得静默重写历史分区字节；
  若需重写，必须走数据管线正式入口并留可追溯记录。

**验收**：修复后 2163 个分区的行数全部落在 228–301（或被显式标记为隔离）；
`date=2026-10-15` 不再出现在任何 loader 的默认扫描结果里；
新增测试断言「默认 loader 不返回 >400 行的分区」。

### P1 — 7 个未测纯价量因子的 `statistical_screen`

**目标**：为 §5 的 7 个因子产出**第一份** IC / 覆盖率 / 增量证据。

- 新 runner `scripts/research_r579_untested_price_factor_screen.py`（编号待定），
  `research_type="statistical_screen"`，参数对齐 §8 的 R575 模板。
- 因子加载：`kline_daily_enriched` → `compute_indicators(needed=依赖闭包)` →
  `scoring_value_expr(columns, name)`（已实测）。
- 预注册必须声明：
  - 窗口与 §7 一致（START 2022-05-05 / END 2026-11-05），**或**使用 r387 扩展窗口（见 P2）；
  - **显式披露 §2 的幸存者偏差数字**（横截面 median 248/300）；
  - `atr_14` 需中性化或改用 `atr_pct`（`scale_free=False`）；
  - `rsi_14_delta_5d` 的 100.0 饱和边界需 winsorize/clip 口径；
  - **必须**排除或过滤 §3 的 6 个污染分区。
- 判定门槛沿用 R575：`MINIMUM_TRAIN_IC=0.005` / `MAX_INCREMENTAL_P=0.20` /
  `MAX_FDR_Q=0.20` / `MAX_STABLE7_CORRELATION=0.85`。
- **不得**把结果写成组合收益结论（`statistical_screen` 语义）。

**验收**：`ResearchResultEnvelope` + `publish_research_artifacts` + `standard_validation` 齐备；
sidecar + 台账；7 个因子全部有 IC / 覆盖率 / 增量三项；未过门槛者留在负知识。

### P2 — r387 窗口扩展预检（新研究版本，不改冻结字节）

**目标**：评估把窗口 `END` 从 2026-11-05 推到 2026-11-20 的可行性。

- r387 在 1414 个共同 session 上与 r526 **逐行一致**（§6），多 11 个 session，每 session 300 → 满足
  `load_pit_membership` 的 `counts == [300]` 校验。
- **本轮新实测（2026-12-04）**：K 线本身**不是**瓶颈 ——
  `data/kline_daily_enriched` 在 2026-11-06 … 2026-11-20 的 **全部 11 个交易日**
  均存在，且每个分区均为 **300 行 / 300 distinct symbol**，与当前名单一致。
- **但**：`alt_hs300_required_fields` / `five_leg_required_fields` 止于 2026-11-05，
  `industry_history` 止于 2026-10-14 → R578 依赖的必需字段**无法**扩展。
- 因此 P2 的现实范围是：**仅价格/纯价量因子**的新窗口（+11 交易日），
  而不是 R578 宏观门控组合的窗口扩展。
  精确表述：**限制来自 R526 bundle 的必需字段表与行业历史表，而非行情数据**；
  纯价量因子（§5 的 7 个未测因子所在 data_class）在这 +11 交易日上是**数据齐备**的。
- 11 个交易日远低于任何独立 OOS 门槛，**不得**据此宣称前向验证成立。

**验收**：预注册草案明确「+11 交易日、纯价量因子、仍含幸存者偏差」三项限定；
不改 R526/R578 任何冻结字节。

### P3 — 停更字段重建（需用户决策）

- 本地可重建：`shibor_tightness_z`（`data/research/macro/shibor.parquet` 到 2026-11-13）。
- 依赖成员名单：`turnover_hhi_z` / `top30_amount_share_z` / `hs300_turnover_z` /
  `hs300_turnover_chg_20d` / `nh_nl_diff_20d` / `nh_nl_diff_z`。
- 需外部重采（**用户决策**）：`ah_premium_*` / `margin_safety_*` / `if_net_short_chg_1m` /
  `etf_share_chg_*` / `beta_asymmetry_120d` / `hsi_rel_hs300_20d` /
  `market_down_beta_60d_low` / `market_skew_60d_low` / `price_delay_60d` / `idio_vol_*_low`。
  注意 `data/research/r194_ah`、`data/research/r178_margin_account` **不存在**。

### P4 — R558 前向链路（大工程，需用户决策）

实时 enriched 需补 11 列、`research_only` / `position_policy` 承载链路需新增实现。
详见前向设计 §3A.8 / §3A.14 / §3A.17。本文不重复。

---

## 10. 明确不做

1. **不**在 2022-05-05…2026-11-05 的同样本上再换门禁、权重、窗口或子集重跑（同样本非独立 OOS）。
2. **不**把 140 个 `catalog_only` 当「未测因子」批量重跑——真正未测的只有 7 个（§5）。
3. **不**把 R577A 的 73 pair 当独立发现（与 R578 同样本）。
4. **不**降低 `load_pit_membership` 的「每 session 恰好 300 symbol」校验。
5. **不**改写任何已发布结果字节；类型/口径修正只能新增带日期的 amendment 并引用原哈希。
6. **不**用 `data/hs300/current_members.json` 冒充日度历史成员名单。
7. **不**把 r387 的 +11 交易日当作前向 OOS 证据。
8. **不**在 §3 污染分区未处理前，用未过滤的 loader 产出新的横截面统计。
9. **不**自动 commit / push / merge（`CONTRIBUTING.md` §13 需用户明确确认）。

---

## 11. 本轮实测脚本清单（可复现）

本轮所有数字均由以下一次性脚本在 `backend/.venv/bin/python` 下产出（未纳入仓库）：

| 脚本 | 验证内容 |
| --- | --- |
| `/tmp/reverify_all.py` | K 线全史 symbol 宇宙、分区行数直方图、污染分区定位 |
| `/tmp/reverify2.py` | 排除污染后 symbol 数 = 301 |
| `/tmp/reverify4.py` | r526/r387 shape、sessions、双向 anti-join、name 差异、r387 多出 session |
| `/tmp/reverify5.py` | R578 窗口逐日 `have`/`missing` 分布、159 个无干净 K 线 symbol |
| `/tmp/reverify6.py` | 9 个彻底缺失 symbol、150 个仅污染分区 symbol、`601059.SH` 日期范围 |
| `/tmp/reverify7.py` | ext 分区数/行数/列数、逐日全空字段 |
| `/tmp/reverify8.py` | 26 个停更字段的「最后有效日」 |
| `/tmp/reverify9.py` | 因子库 manifest 计数与分布 |
| `/tmp/reverify10.py` | 568 个 research JSON 全文扫描 → 7 个未测因子 |
| `/tmp/reverify11.py` | R526 bundle 其余文件 shape / 日期 / symbol 数 |
| `/tmp/test7.py` | 7 因子的 registry spec 与依赖闭包 |
| `/tmp/test7b.py` | 7 因子在 438820 行上的可算性与取值范围 |
| `/tmp/test_r578_panel.py` | R578 窗口逐日 `have`/`want` 独立复算 |

---

## 12. 与既有文档的关系

| 文档 | 关系 |
| --- | --- |
| `docs/superpowers/specs/2026-12-04-r578-forward-prerequisite-design.md` | 互补。那份回答「R578 能否前向运行」；本文回答「下一步找什么因子、怎么回测」。§2 的幸存者偏差量化是本文新增，**不**在那份文档中。 |
| `docs/research-history-and-next-steps.md` | §1 的五阶段与其一致；本文新增 §2–§6 的实测证据。 |
| `docs/research-standard.md` | 本文所有新研究必须遵守（五类研究、标准验证套件、sidecar、不可变规则、审计命令）。 |
| `docs/backtest-evidence.md` | P1 的新 runner 若产出 `statistical_screen`，不得冒充组合收益结论。 |
| `AGENTS.md` / `CONTRIBUTING.md` | 执行纪律：先理解调用链与数据契约；不并行重写框架；不以文档假设已实现能力。 |
