# 另类 HS300 因子字段前视审计（R580-LA）

> 状态：只读审计已完成并发布为不可变证据。
> 研究 ID：`R580-LA`；台账序号：**214**；结论：`data_gap`。
> 上游：`R580-SF2`（`r580_stale_field_rebuild_feasibility_2026-12-04_v2_result.json`，SHA-256 `2835a80f68f1505ccdea121daa594bd5e46cfa14bc2628e4a30a6131e6d08015`）。
> 本文档不抓取外部数据、不写入 K 线分区、不修改任何冻结产物、不晋升任何版本。

## 1. 摘要

对 `data/ext_data/alt_hs300_v3_2026_12_02/timeseries` 的 **109** 个因子字段逐字段审计「字段在日期 t 暴露时，是否携带了发布日期晚于 t 的信息」。

| 项 | 结果 |
| --- | --- |
| 审计字段 | 109（config 与 parquet 因子列一致，`symbol` 为实体键不计入） |
| 确认缺陷 | **1**：`m1_m2_scissors_chg_1m` |
| 已验证安全 | **108** |
| 本层无法判定 | **0** |
| 已发布晋级结论被污染 | **否** |

**一句话结论：`m1_m2_scissors_chg_1m` 在 2150/2150 个已解析行上等于「下月差分」，携带 1 个月前视；但该字段从未进入任何 finalists / admitted / promoted 结论，受污染的只是非晋级统计。**

严重性：中高。缺陷本身是确定性的 1 个月前视（不是噪声），但它落在了一个从未通过门禁的 conditioner 上，因此历史已发布晋级结论不需要撤回。

## 2. 方法

### 2.1 静态链路追踪

1. 逐语句扫描 `scripts/build_alt_factor_data.py`（3338 行），把每个 `shift` / `diff` / `rolling_*` 与同一链式表达式里的 `sort` 比对先后顺序。
2. 对 `_frame` 家族与所有事件/财务函数，核对：(a) 输入是否按时间升序；(b) `join_asof` 是否 `strategy="backward"`；(c) 有效日期是否 ≥ 公告/截止日 + 1 天。
3. 对 `r194/r196/r197/r198/r199/r201/r203` 这些**预计算 scan**，读取已被 `0d83fd6c` 从工作树裁剪的构建脚本（`git show 0d83fd6c^:scripts/backtest_r19X_*_scan.py`），确认 z-score 为 `cum_sum / cum_cnt` 展开式（trailing）。

### 2.2 实证数值对照

不只依赖读代码。对每个可疑字段构造**真实后向 / 前向对照**：

- 月度字段：用 `month_date` 升序重算 `shift(1)`（后向）与 `shift(-1)`（前向），再按 `effective_date` 做 `join_asof` 回填到日频，与 `ext_data` 存储值逐行比较。
- 日频字段：用源 parquet 升序重算 `shift(n)`，与存储值逐行比较。
- 预计算 z：用 `cum_sum / n` 展开均值与 `sqrt(sum(x²)/n - mean²)` 展开标准差重算。

### 2.3 影响面追踪

对缺陷字段执行 `grep` 全库消费者扫描，并逐个读取对应 `r*_result.json`，判断是否进入 `finalists` / `admitted` / `promoted` / `pass_gate=True`。

### 2.4 边界

本审计证明的是**本地管道的时序方向**，不证明上游 provider 对每一行打过真实发布时点。

## 3. 已确认缺陷清单

### 3.1 `m1_m2_scissors_chg_1m`

| 项 | 内容 |
| --- | --- |
| 字段 | `m1_m2_scissors_chg_1m`（M1-M2 剪刀差月度变化） |
| 源码 | `scripts/build_alt_factor_data.py:1047-1067`（同型缺陷亦见 `scripts/_r265_build_alt_factor_data_r131.py:937-955`） |
| 根因 | `.shift(1)` 在 `.sort("effective_date")` **之前**执行，而原始 `data/research/macro/money_supply.parquet` 的 `月份` 行序为**降序** |
| 结果 | 存储值 = 下月减当月（forward），而不是当月减上月（backward） |
| 实证 | `resolved_rows=2150`；等于后向差分 **98/2150 = 0.045581395348837206**；等于前向差分 **2150/2150 = 1.0** |
| 铁证 | `2026-10-16` 存储 `-1.3`；真实后向 `-0.6`；真实前向 `-1.3` |
| 范围 | v1 / v2 / v3 三个 ext 数据集在同一日期存储同一值 → 缺陷覆盖 2018-01-02 → 2026-11-13 |
| 严重性 | 中高（确定性 1 个月前视；但未进入任何晋级结论） |

根因代码：

```python
.with_columns([
    (pl.col("_m1") - pl.col("m2_yoy")).alias("m1_m2_scissors"),
    (pl.col("month_date") + pl.duration(days=45)).alias("effective_date"),
])
.with_columns(
    (pl.col("m1_m2_scissors") - pl.col("m1_m2_scissors").shift(1))   # ← 先 shift
    .alias("m1_m2_scissors_chg_1m")
)
.sort("effective_date")                                             # ← 后 sort
```

原始行序实测：`['2026年10月份', '2026年09月份', '2026年08月份']`（降序）。

### 3.2 对照：为什么 level 字段安全

| 字段 | backward 命中 | forward 命中 | 判定 |
| --- | ---: | ---: | --- |
| `m1_m2_scissors` | 2163/2163 | 171/2150 | 安全 |
| `m2_yoy` | 2163/2163 | 374/2150 | 安全 |

`m1_m2_scissors` 与 `m2_yoy` 不含 `shift`，`join_asof(strategy="backward")` 只取 `effective_date ≤ date` 的最近月度值，因此是正确的 PIT。

## 4. 已验证安全字段清单

按字段类别（互斥分类，合计 109）：

| 类别 | 数量 | 验证依据 |
| --- | ---: | --- |
| `change_or_diff`（`_chg/_diff/qoq/yoy/_mom/_ret`） | 31 | 30 个为降序源上先 sort 后 shift，或事件/财务截止日 + 1 天；1 个为 §3 缺陷 |
| `zscore`（`_z` / `_z_252`） | 8 | 展开式 trailing（`cum_sum/cum_cnt`）或 trailing `rolling_mean/rolling_std` |
| `rolling_days`（`_Nd`） | 32 | 按 `["symbol","date"]` 或 `date` 升序后的 trailing `rolling_*` / `shift(N)` |
| `negated_low`（`_low`） | 14 | 水平量取负或 4 季稳定性；无时间前移 |
| `level_or_flag`（水平量/标记） | 24 | 同日截面 rank / 同日 asof / 布尔派生 |

### 4.1 抽样实证（代表性字段）

| 字段 | 参照 | 命中 |
| --- | --- | ---: |
| `shibor_3m_chg_20d` | 升序 `shibor_3m.shift(20)` | 2150/2150 |
| `etf_share_chg_1m` | 升序 `510300 份额.shift(1)`（月频，暴露日 = 快照 + 1 天） | 1412/1412 |

### 4.2 逐类要点

**A. 事件类（insider / holder_net_buy / lhb / block_trade / forecast / express / repurchase）**：`_decayed_event_score` 使用 `bisect_right(date_values, announce.toordinal())`，公告日**之后**的下一个交易日才开始计分，窗口内线性衰减。`holder_net_buy_*` 与 `equity_supply_ratio_180d_low` 使用 `bisect_left(event_dates, day)`，严格排除当日事件。均为保守安全。

**B. 财务 4Q 类（cash_flow_stability / ocf_margin / net_financing / sga_ratio / gross_margin / management_expense）**：`period_end` 升序后 `shift(1..3)` 取上一季度，`rolling_sum(4)` 为 trailing，`effective_date = statutory_deadline(period_end) + 1 day`（再用 `rolling_max(4)` 取最晚披露截止日）。不使用实际公告日，也不使用未来数据。

**C. 股东/基金/质押类**：`_holder_daily`（`announce_date + 1d`）、`_fund_holding_frame`（`quarter_date + 45d`）、`_pledge_daily`（`snapshot_date + 1d`）均为先按 `["symbol", 时间]` 升序再 `shift(1)`，`join_asof` backward。

**D. 市场/宏观类**：`pmi` 日期为月末（NBS 当月最后一日发布）；`cpi` / `ppi` 日期为每月 9 日（统计局发布日）；`shibor` / `northbound` 为升序后 `shift(20)`；`qvix_z_252` 为 trailing 252 日；`r194–r203` 预计算 z 为展开式。`_mainline_daily` 显式把当日主线信息推到 `date + 1d`。

**E. 行情衍生类**：`idio_vol_*` / `price_delay_60d` / `vol_of_vol_*` / `market_down_beta_*` / `beta_asymmetry_120d` / `trend_efficiency_60d` / `risk_adjusted_momentum_60d` / `industry_mom_*` 均先 `.sort(["symbol","date"])` 再 `shift`/`rolling_*`。`cs_spread_60d` 使用 `shift(-1)` 配对后用 `shift(1)` 归位，源码注释与实现一致。

> **窗口未满检查**：`hsi_mom_20d`、`bond_mom_20d`、`shibor_3m_chg_20d`、`northbound_net_buy_20d` 等在 ext 日历起点 `2018-01-02` 即非空，是因为对应源数据起始于 2013/2015/2014 年，窗口在 ext 起点之前已满，不是窗口不足导致的前视。

## 5. 未能判定字段清单

**本层无法判定的字段：0 个。**

两点边界（不是"未判定"，而是"上游未审计"）：

1. 上游 provider 是否对每行打上真实发布时点，本审计不证明。
2. `market_emotion_score` / `market_profit_score` / `market_trend_score` / `market_speculation_score` / `market_breadth_above_ma20` 来自 `data/regime_history/part.parquet`，由 `backend/app/services/regime_builder.py` 生成。该模块**无 shift/rolling**，按日截面计算，时间维度安全；但其宇宙口径问题（污染分区）属于分区隔离议题，不是前视。

## 6. 影响面追踪表

缺陷字段 `ext_alt_hs300_m1_m2_scissors_chg_1m` 的全部消费者：

| 产物 | 用法 | 是否进入晋级 |
| --- | --- | --- |
| `r575_untapped_incremental_screen` | 仅登记在 `design.deferred_market_level`（42 个），**未评估** | 否（`rejected`） |
| `r576_macro_conditional_ic` | 作为 conditioner；13 个 pair **全部 pass_gate=False**；`macro_q=0.8447`；`passing_pairs=[]` | 否（finalists=116 中该 macro **0** 条） |
| `r577_macro_conditional_confirmation` | 出现在 metrics | 否（`rejected`） |
| `r577a_pair_level_gate_amendment` | metrics 中**不含**该字段 | 是，但不依赖该字段 |
| `r578_macro_gated_portfolio` | 18 个门控宏观含 `m1_m2_scissors`（**level，安全**），**不含** `_chg_1m` | 是，但使用安全字段 |
| `r460_emotion_macro_t1_condition` | conditioner × 2 sleeve × 2 horizon；全部 gate=False | 否（`pass_rows=0`） |
| `alt_hs300_regime_5d_20d_2026-11-10_v2` | 实际评估，排名 **31/38** | 否（排名尾部） |
| `alt_hs300_rank_ic_5d_2026-11-10_v2` | 明确列入 `excluded_market_level_factors` | 否（排除） |
| `r518_macro_coverage` | 仅覆盖率 | 否 |
| `latest_alt_hs300_summary` | 仅覆盖率（`active_gate=None`） | 否 |
| `r579b_ext_field_decay_audit` | 停更审计 | 否（`data_gap`） |
| `r580_sf` / `r580_sf2` | 重建可行性；已记录 `forward_difference_defect` | 否（`data_gap`） |

**台账层面**：涉及 `m1_m2` 的 9 条记录中，`admitted_for_research` 只有 R576、R577A、R578 三条；其中 R576 的 116 个 finalists 里该 macro 为 0，R577A/R578 不依赖该字段。**没有任何晋级结论消费了缺陷值。**

**受污染但非晋级**：R460、R576、`alt_hs300_regime_5d_20d_2026-11-10_v2` 中的相关统计应作为负知识保留，不应被引用为正证据。

## 7. 修复方案设计（只设计，不实施）

1. **修正顺序**：把 `.sort("effective_date")` 前移到 `shift(1)` 之前，或先按 `month_date` 排序再计算差分。
2. **重建 ext_data v4**：保留 v1/v2/v3 字节不变；新数据集用新目录名（例如 `alt_hs300_v4_2026-12-XX`）。
3. **增加回归断言**：对每个差分字段断言「存储值 == 按时间升序的后向差分」，并覆盖**降序原始输入**这一用例；断言同时覆盖 `v3` 全历史（2150 个已解析行）。
4. **重算受影响统计**：R460、R576、`alt_hs300_regime_5d_20d` 需以新文件名发布 amendment，并在 `source_result_hashes` 中引用旧 SHA-256。
5. **不改历史 runner**：`r530/r547/r568/r579*` 等字节被台账绑定，一律不改，只做 amendment。

## 8. 已知限制

- 只读审计：未抓取外部数据、未写入 `ext_data` 分区、未重写任何冻结结果。
- 本审计验证本地构建管道的时序方向，不证明上游 provider 的真实发布时点。
- `r194/r196/r197/r198/r199/r201/r203` 的 scan 构建脚本已于 `0d83fd6c` 从工作树裁剪；本审计从 git 历史读取，未在活的 runner 上重跑。
- 缺陷存在于 v1/v2/v3 三个 ext 数据集，因此覆盖 2018-01-02 → 2026-11-13。
- 无晋级结论消费缺陷字段，但 R460 / R576 / regime 排名中的非晋级统计仍受污染。

## 9. 待用户审批清单

以下动作**当前均未执行**，需用户明确批准：

- [ ] 修改 `scripts/build_alt_factor_data.py`（修正 sort/shift 顺序）
- [ ] 重建 `data/ext_data/alt_hs300_v4_*` 并写入新分区
- [ ] 重算 R460 / R576 / `alt_hs300_regime_5d_20d` 的 amendment
- [ ] 将本审计结果纳入下一轮因子筛选的排除清单（`m1_m2_scissors_chg_1m` 在修复前不得作为因子或 conditioner）
