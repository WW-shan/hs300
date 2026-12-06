# R594 财务 PIT 新 conditioner 候选预研

> 性质：只读研究笔记；不创建 runner、不发布 ledger。
> 日期：2026-12-06。
> 数据：`data/financials/metrics/part.parquet`、`data/factor_research/research/r589_financial_conditioner_ic_prescreen_result.json`、`data/factor_research/research/r383_financial_operating_efficiency_2026-11-21.json`、R589 daily PIT panel。
> 环境：Python 3.12.13 / Polars 1.44.1。

## 0. 结论摘要

- `metrics` 表共有 **13 个数值字段**：`eps_basic`、`revenue`、`revenue_yoy`、`revenue_qoq`、`net_income`、`net_income_yoy`、`net_income_qoq`、`bps`、`roe`、`operating_cash_per_share`、`gross_margin`、`net_margin`、`debt_to_asset_ratio`，另有 `symbol`、`period_end`、`announce_date` 三个键/日期字段。
- R589 的 8 个 conditioner 中，直接来自 metrics 的是 5 个：`gross_margin_latest`、`net_margin_latest`、`roe_latest`、`revenue_yoy_latest`、`net_income_yoy_latest`。`ocf_ni`、`ocf_debt`、`operating_margin_ttm` 是依赖现金流、利润表和资产负债表的派生因子；它们不是 metrics 表这 13 列的简单直接映射。
- R383 的 17 个 `verified_factor_ids` 中，R589 实际覆盖 **7 个**（不是 8 个）：`gross_margin_latest`、`net_margin_latest`、`roe_latest`、`revenue_yoy_latest`、`net_income_yoy_latest`、`ocf_ni`、`ocf_debt`。`operating_margin_ttm` 是 R589 的 conditioner，但**不在** R383 的 17 个 verified 列表中。R383 未被 R589 使用的有 **10 个**，见 §3。
- 综合覆盖率、与 R589 已测 conditioner 的相关性、经济逻辑，Top 5 为：
  1. `revenue_qoq`（营收季环比动量）
  2. `net_income_qoq`（净利润季环比动量）
  3. `debt_ratio_chg_qoq`（资产负债率季环比变化）
  4. `core_earnings_ratio`（核心利润占比，R383 verified）
  5. `receivable_turnover_ttm`（应收账款周转率，R383 verified）
- 下一轮建议测试 **8 个 conditioner**：Top 5 + `ocfps_qoq`、`gross_margin_chg_qoq`、`inventory_turnover_ttm`。若需要更小、更干净的确认集，则先只测 Top 5。

---

## 1. `metrics` 表字段清单与 R589 覆盖

原始表：`125,403` 行、`5,578` 个 symbol；`period_end` 为 `2021-03-31..2026-09-30`，`announce_date` 为 `2021-04-29..2026-11-06`。下表“raw non-null”是原始 metrics 表的非空行数/符号数；“R589 panel”是 R589 使用的 338,017 行、1,414 个交易日、301 个 symbol 的日频 PIT panel 上的 as-of 覆盖。

| 字段 | raw non-null rows | raw symbols | raw first/last announce | R589 panel non-null rows / symbols / dates | R589 状态 |
|---|---:|---:|---|---:|---|
| `eps_basic` | 124,512 | 5,578 | 2021-04-29 / 2026-11-06 | 321,913 / 301 / 1,334 | 未直接使用；`ep_latest` 也不是 R589 conditioner。候选：`eps_qoq`、`eps_yoy` |
| `revenue` | 125,347 | 5,578 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | 未直接使用；规模量，建议用 qoq/yoy/ma，不用原值 |
| `revenue_yoy` | 122,589 | 5,578 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | **R589 已测**，对应 `revenue_yoy_latest` |
| `revenue_qoq` | 122,931 | 5,575 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | **未测**；直接候选 |
| `net_income` | 125,401 | 5,578 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | 未直接使用；为 TTM 派生输入，原值受规模影响 |
| `net_income_yoy` | 122,675 | 5,578 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | **R589 已测**，对应 `net_income_yoy_latest` |
| `net_income_qoq` | 123,027 | 5,577 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | **未测**；直接候选 |
| `bps` | 122,507 | 5,578 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | 未直接使用；`pb_latest` 为 R383 verified 但 R589 未用 |
| `roe` | 122,740 | 5,578 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | **R589 已测**，对应 `roe_latest` |
| `operating_cash_per_share` | 122,495 | 5,578 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | 未直接使用；`ocf_ni`/`ocf_debt` 使用现金流表的 `net_operating_cash_flow`，不是这个 per-share 字段 |
| `gross_margin` | 122,364 | 5,481 | 2021-04-29 / 2026-11-06 | 262,630 / 253 / 1,334 | **R589 已测**，对应 `gross_margin_latest`；金融类公司常缺失 |
| `net_margin` | 125,337 | 5,578 | 2021-04-29 / 2026-11-06 | 322,031 / 301 / 1,334 | **R589 已测**，对应 `net_margin_latest` |
| `debt_to_asset_ratio` | 116,435 | 5,227 | 2021-05-14 / 2026-11-06 | 322,031 / 301 / 1,334 | 未直接使用；R383 `debt_ratio_latest` verified，但 R589 未用 |

键/日期字段：`symbol`、`period_end`、`announce_date`。
说明：`R589 panel` 的 raw-as-of 覆盖率对多数字段约 95.3%，`gross_margin` 为 77.7%，`eps_basic` 为 95.2%；R589 的 `financial_conditioners` 中 gross margin 覆盖率 77.70%，其余约 76%–95.3%，与本表一致。

---

## 2. 未测字段的 conditioner 变换设计

### 2.1 直接未测字段（不做变换的候选）

| 字段 | 变换/用法 | 为什么有经济含义 | R589 panel coverage | max abs corr to R589 conditioners |
|---|---|---|---:|---:|
| `revenue_qoq` | 直接使用（可再做 4Q 均值） | 营收季环比反映订单/需求短期 momentum，和同比不同；对季节性行业需用历史同季校准 | 95.27% / 301 symbols / 1,334 dates / 2021-05-06..2026-11-05 | 0.207（`roe_latest`） |
| `net_income_qoq` | 直接使用（可再做 4Q 均值） | 净利润季环比反映盈利加速/减速，比净利同比更敏感 | 95.27% / 301 / 1,334 / 2021-05-06..2026-11-05 | 0.171（`roe_latest`） |
| `eps_basic` | 原值不适合直接做 conditioner；优先 `eps_qoq` / `eps_yoy` | EPS 季报为每股盈利，原值受股价与行业规模影响 | 95.24% / 301 / 1,334 | 0.768（原值，`roe_latest`） |
| `bps` | 优先 `bps_qoq` / `bps_yoy`，不建议直接用原值 | BPS 水平与股价相关；增长反映净资产累积 | 95.27% / 301 / 1,334 | 0.210（原值，`net_margin_latest`） |
| `operating_cash_per_share` | 优先 `ocfps_qoq` / `ocfps_yoy` / 稳定性 | 每股经营现金流反映现金创造；原值受股本/规模影响 | 95.27% / 301 / 1,334 | 0.441（原值，`ocf_ni`） |
| `debt_to_asset_ratio` | 优先 `debt_ratio_chg_qoq` / `debt_ratio_chg_yoy`，不建议只用原值 | 杠杆水平变化比静态杠杆更有状态含义；降杠杆通常是风险改善 | 95.27% / 301 / 1,334 | 0.696（原值，`ocf_debt`） |
| `revenue` | 不建议原值；使用 `revenue_qoq`、`revenue_qoq_ma4` 或 `revenue_yoy_accel_4q` | 营收绝对规模不具横截面可比性，规模本身不是 conditioner | 95.27% / 301 / 1,334 | 0.564（原值，`gross_margin_latest`） |
| `net_income` | 不建议原值；使用 `net_income_qoq`、`net_income_qoq_ma4` 或稳定性 | 净利润绝对规模不具横截面可比性 | 95.27% / 301 / 1,334 | 0.414（原值，`roe_latest`） |

### 2.2 具体变换候选与实测覆盖/相关性

方法：在 `metrics` 原始季度序列上按 symbol 排序；`qoq` 为同一字段相邻报告期变化，`yoy` 为相隔 4 个报告期变化；`stability_8q_low = -rolling_std(8)/max(abs(rolling_mean(8)), eps)`（高值=更稳定）。随后按 `_announce_metrics`+1 日 as-of 连接到 R589 日频 panel；`max abs corr` 是相对 8 个 R589 conditioners 的逐日横截面 Spearman 平均绝对值中的最大值。

| 源字段 | 候选 conditioner | 公式（季度序列） | 经济含义 | R589 panel coverage（rows / symbols / dates; first..last） | max abs corr（pair） |
|---|---|---|---|---|---:|
| `revenue_qoq` | `revenue_qoq` | 直接使用原始季环比 | 营收短期 momentum；比同比更快反映需求拐点 | 322,031 / 301 / 1,334; 2021-05-06..2026-11-05 | 0.207 (`roe_latest`) |
| `revenue_qoq` | `revenue_qoq_ma4` | `mean_4(revenue_qoq)` | 平滑单季噪声，保留营收趋势 | 272,893 / 301 / 1,093; 2022-05-05..2026-11-05 | 0.674 (`revenue_yoy_latest`) |
| `revenue_yoy` | `revenue_yoy_accel_4q` | `revenue_yoy_t - revenue_yoy_{t-4}` | 营收增速加速/减速，而非单纯增长 | 272,741 / 301 / 1,093; 2022-05-05..2026-11-05 | 0.531 (`revenue_yoy_latest`) |
| `revenue_yoy` | `revenue_growth_stability_8q_low` | `-std_8(revenue_yoy)` | 增长稳定性；高值=营收增长路径更稳 | 219,571 / 301 / 850; 2023-05-04..2026-11-05 | 0.486 (`revenue_yoy_latest`) |
| `net_income_qoq` | `net_income_qoq` | 直接使用原始季环比 | 盈利短期 momentum；对盈利拐点敏感 | 322,031 / 301 / 1,334; 2021-05-06..2026-11-05 | 0.171 (`roe_latest`) |
| `net_income_qoq` | `net_income_qoq_ma4` | `mean_4(net_income_qoq)` | 平滑单季利润噪声 | 272,893 / 301 / 1,093; 2022-05-05..2026-11-05 | 0.376 (`net_income_yoy_latest`) |
| `net_income_yoy` | `net_income_yoy_accel_4q` | `net_income_yoy_t - net_income_yoy_{t-4}` | 盈利增速二阶变化 | 272,741 / 301 / 1,093; 2022-05-05..2026-11-05 | 0.583 (`net_income_yoy_latest`) |
| `net_income_yoy` | `net_income_growth_stability_8q_low` | `-std_8(net_income_yoy)` | 盈利增长稳定性 | 219,571 / 301 / 850; 2023-05-04..2026-11-05 | 0.318 (`net_income_yoy_latest`) |
| `eps_basic` | `eps_qoq` | `eps_t / eps_{t-1} - 1`（累计口径需 `_quarterly_flow` 处理） | 每股盈利 momentum；相对 EPS 原值更 scale-free | 288,412 / 299 / 1,248; 2021-09-06..2026-11-05 | 0.337 (`net_income_yoy_latest`) |
| `eps_basic` | `eps_yoy` | `eps_t / eps_{t-4} - 1` | 年度 EPS 增长；与净利同比相近，需检查重复 | 258,767 / 299 / 1,093; 2022-05-05..2026-11-05 | 0.965 (`net_income_yoy_latest`) |
| `eps_basic` | `eps_stability_8q_low` | `-std_8(eps)/max(abs(mean_8(eps)), eps)` | 盈利质量稳定性 | 219,117 / 301 / 850; 2023-05-04..2026-11-05 | 0.403 (`roe_latest`) |
| `bps` | `bps_qoq` | `bps_t / bps_{t-1} - 1` | 净资产累积速度 | 304,677 / 301 / 1,248; 2021-09-06..2026-11-05 | 0.578 (`roe_latest`) |
| `bps` | `bps_yoy` | `bps_t / bps_{t-4} - 1` | 年度净资产增长 | 272,519 / 301 / 1,093; 2022-05-05..2026-11-05 | 0.487 (`roe_latest`) |
| `bps` | `bps_stability_8q_low` | `-std_8(bps)/max(abs(mean_8(bps)), eps)` | 净资产增长稳定性 | 218,623 / 300 / 850; 2023-05-04..2026-11-05 | 0.508 (`roe_latest`) |
| `roe` | `roe_chg_qoq` | `roe_t - roe_{t-1}`（百分点） | ROE 边际改善/恶化；比静态 ROE 更有状态性 | 304,737 / 301 / 1,248; 2021-09-06..2026-11-05 | 0.373 (`roe_latest`) |
| `roe` | `roe_chg_yoy` | `roe_t - roe_{t-4}`（百分点） | 年度 ROE 变化 | 272,654 / 301 / 1,093; 2022-05-05..2026-11-05 | 0.875 (`net_income_yoy_latest`) |
| `roe` | `roe_stability_8q_low` | `-std_8(roe)/max(abs(mean_8(roe)), eps)` | ROE 稳定性 | 219,123 / 301 / 850; 2023-05-04..2026-11-05 | 0.415 (`roe_latest`) |
| `operating_cash_per_share` | `ocfps_qoq` | `ocfps_t / ocfps_{t-1} - 1`（累计口径需 `_quarterly_flow`） | 现金创造短期加速/减速 | 242,383 / 299 / 1,248; 2021-09-06..2026-11-05 | 0.229 (`ocf_debt`) |
| `operating_cash_per_share` | `ocfps_yoy` | `ocfps_t / ocfps_{t-4} - 1` | 年度现金创造增长；覆盖较低且受累计口径影响 | 201,921 / 290 / 1,093; 2022-05-05..2026-11-05 | 0.310 (`ocf_ni`) |
| `operating_cash_per_share` | `ocfps_stability_8q_low` | `-std_8(ocfps)/max(abs(mean_8(ocfps)), eps)` | 经营现金流稳定性 | 218,623 / 300 / 850; 2023-05-04..2026-11-05 | 0.433 (`ocf_debt`) |
| `gross_margin` | `gross_margin_chg_qoq` | `gross_margin_t - gross_margin_{t-1}`（百分点） | 毛利率边际扩张/收缩 | 249,069 / 253 / 1,248; 2021-09-06..2026-11-05 | 0.234 (`net_income_yoy_latest`) |
| `gross_margin` | `gross_margin_chg_yoy` | `gross_margin_t - gross_margin_{t-4}`（百分点） | 年度毛利率趋势 | 223,959 / 253 / 1,093; 2022-05-05..2026-11-05 | 0.594 (`net_income_yoy_latest`) |
| `gross_margin` | `gross_margin_stability_8q_low` | `-std_8(gross_margin)/max(abs(mean_8(gross_margin)), eps)` | 毛利率稳定性；覆盖较低（金融类缺失） | 181,272 / 253 / 850; 2023-05-04..2026-11-05 | 0.530 (`gross_margin_latest`) |
| `net_margin` | `net_margin_chg_qoq` | `net_margin_t - net_margin_{t-1}`（百分点） | 净利率边际扩张/收缩 | 304,737 / 301 / 1,248; 2021-09-06..2026-11-05 | 0.237 (`net_income_yoy_latest`) |
| `net_margin` | `net_margin_chg_yoy` | `net_margin_t - net_margin_{t-4}`（百分点） | 年度净利率趋势 | 272,893 / 301 / 1,093; 2022-05-05..2026-11-05 | 0.755 (`net_income_yoy_latest`) |
| `net_margin` | `net_margin_stability_8q_low` | `-std_8(net_margin)/max(abs(mean_8(net_margin)), eps)` | 净利率稳定性 | 219,662 / 301 / 850; 2023-05-04..2026-11-05 | 0.504 (`net_margin_latest`) |
| `debt_to_asset_ratio` | `debt_ratio_chg_qoq` | `debt_ratio_t - debt_ratio_{t-1}`（百分点） | 杠杆季环比变化；降杠杆/加杠杆状态 | 304,737 / 301 / 1,248; 2021-09-06..2026-11-05 | 0.180 (`gross_margin_latest`) |
| `debt_to_asset_ratio` | `debt_ratio_chg_yoy` | `debt_ratio_t - debt_ratio_{t-4}`（百分点） | 年度杠杆趋势 | 272,638 / 301 / 1,093; 2022-05-05..2026-11-05 | 0.207 (`ocf_debt`) |
| `debt_to_asset_ratio` | `debt_ratio_stability_8q_low` | `-std_8(debt_ratio)/max(abs(mean_8(debt_ratio)), eps)` | 杠杆稳定性；过度稳定也可能意味着不调整资本结构 | 218,958 / 300 / 850; 2023-05-04..2026-11-05 | 0.562 (`ocf_debt`) |

**口径提醒：** `revenue`、`net_income`、`operating_cash_per_share` 等原始字段可能是 YTD 累计值；真正的 qoq 应使用项目的 `_quarterly_flow`（连续季度差分）或直接使用表内已提供的 `revenue_qoq`/`net_income_qoq`。上表中的 `eps_qoq`、`ocfps_qoq` 是基于报告期错位的估算，正式 runner 必须复用 `_quarterly_flow`，不能直接照搬简单 `shift(1)`。

> `revenue`/`net_income` 原始流量字段的正式变换应为：先用 `_quarterly_flow` 得到单季流量，再做 qoq、4Q 均值或 8Q 稳定性；本表的 `revenue_qoq`/`net_income_qoq` 直接字段已经由数据源提供，优先直接使用。

---

## 3. R383 verified 17 个因子与 R589 的交叉检查

R383 `verified_factor_ids`（按 JSON 原顺序）：

`accrual`, `core_earnings_ratio`, `debt_ratio_latest`, `ext_alt_hs300_dividend_growth_ttm`, `ext_alt_hs300_dividend_initiation_flag`, `ext_alt_hs300_dividend_ttm_cash`, `ext_alt_hs300_dividend_yield`, `gross_margin_latest`, `inventory_turnover_ttm`, `net_income_yoy_latest`, `net_margin_latest`, `ocf_debt`, `ocf_ni`, `pb_latest`, `receivable_turnover_ttm`, `revenue_yoy_latest`, `roe_latest`。

- R589 使用：`gross_margin_latest`、`net_margin_latest`、`roe_latest`、`revenue_yoy_latest`、`net_income_yoy_latest`、`ocf_ni`、`ocf_debt`，共 **7** 个。
- R589 的 `operating_margin_ttm` **不在 R383 verified 17 中**，所以不能把 R383 的 17 个和 R589 的 8 个当成一一对应。
- R383 verified 但 R589 未用作 conditioner 的 **10 个**，覆盖/相关性/优先级如下：

| R383 verified factor | 来源/实现 | R589 panel coverage | max abs corr to R589 conditioners | 优先级 |
|---|---|---:|---:|---|
| `accrual` | 派生：TTM 净利润 − TTM 经营现金流，除总资产；低值/负值更佳 | 80.73% / 301 / 1,093; 2022-05-05..2026-11-05 | 0.829 (`ocf_ni`) | 低：与 `ocf_ni` 高度重叠 |
| `core_earnings_ratio` | 派生：TTM 营业利润 / TTM 利润总额；高值=利润更依赖主营 | 75.98% / 299 / 1,093; 2022-05-05..2026-11-05 | 0.109 (`ocf_ni`) | **高**：低相关、R383 verified |
| `debt_ratio_latest` | 直接使用 `debt_to_asset_ratio` | 95.39% / 301 / 1,349; 2021-04-12..2026-11-05 | 0.693 (`ocf_debt`) | 低/中：静态杠杆与 `ocf_debt` 重叠，应改变化率 |
| `ext_alt_hs300_dividend_growth_ttm` | ext_data 股息增长 | 89.50% / 290 / 1,414; 2020-12-31..2026-11-05 | 0.349 (`roe_latest`) | 中：覆盖好、经济含义独立，但非 metrics 表 |
| `ext_alt_hs300_dividend_initiation_flag` | 首次分红标记（0/1） | 95.70% / 294 / 1,414; 2020-12-31..2026-11-05 | 0.069 (`operating_margin_ttm`) | 中/低：非零仅约 6.3%，median split 会低状态覆盖不足 |
| `ext_alt_hs300_dividend_ttm_cash` | TTM 每股现金分红 | 95.70% / 294 / 1,414; 2020-12-31..2026-11-05 | 0.534 (`roe_latest`) | 低：和股息率/ROE 家族重叠 |
| `ext_alt_hs300_dividend_yield` | 股息率 | 95.70% / 294 / 1,414; 2020-12-31..2026-11-05 | 0.290 (`revenue_yoy_latest`) | 中/低：R576 target factor 已使用 `dividend_yield`，作 conditioner 有自指/重复风险 |
| `inventory_turnover_ttm` | 派生：TTM 营业成本 / 平均存货 | 64.69% / 248 / 1,093; 2022-05-05..2026-11-05 | 0.399 (`ocf_ni`) | 中：经济独立，但 R584/R586 已把它作为 standalone sleeve 拒绝 |
| `pb_latest` | `close / bps`（价格相关） | 95.27% / 301 / 1,334; 2021-05-06..2026-11-05 | 0.463 (`ocf_debt`) | 中/低：不是纯财务 PIT，价格成分强 |
| `receivable_turnover_ttm` | 派生：TTM 营收 / 平均应收账款 | 71.41% / 272 / 1,093; 2022-05-05..2026-11-05 | 0.303 (`ocf_debt`) | **中高**：R383 verified；R584/R586 仅拒绝 standalone sleeve，conditioning role 未测 |

> R383 的 `verified_factor_ids` 只表示 PIT 审计通过，不代表单独 IC、增量或组合收益已经通过；R383 本身只有 `inventory_turnover_ttm` 和 `receivable_turnover_ttm` 两个 candidate，且 R383 的结论对二者分别是 horizon_rejected / incremental_rejected。R590 也已显示 8 个财务 conditioner 的 conditional sleeve 0/8 通过，因此以上是“值得预筛”，不是可交易结论。

---

## 4. 优先级方法与结果

优先级规则（本次只用于候选排序，不是统计门禁）：

- **高**：R589 panel coverage ≥75%，且与 8 个 R589 conditioners 的 max abs corr ≤0.30，经济含义与现有 conditioner 不同；若为 R383 verified，额外加分。
- **中**：coverage 65%–75%，或 corr 0.30–0.60，或经济价值明确但存在口径/重复风险。
- **低**：coverage <65%，或 corr >0.60，或与已有 conditioner/target factor 明显重复，或需要复杂派生而覆盖不足。

### 4.1 高优先级

| 候选 | 理由 |
|---|---|
| `revenue_qoq` | 95.3% 覆盖；最高相关仅 0.207；直接反映营收短期 momentum，和已测 `revenue_yoy_latest` 不同。 |
| `net_income_qoq` | 95.3% 覆盖；最高相关仅 0.171；直接反映利润短期拐点。 |
| `debt_ratio_chg_qoq` | 90.2% 覆盖；最高相关 0.180；杠杆变化与利润率/现金流 conditioners 低重叠。 |
| `core_earnings_ratio` | 76.0% 覆盖；最高相关 0.109；R383 verified；核心利润质量独立于已测毛利/净利/ROE level。 |
| `receivable_turnover_ttm` | 71.4% 覆盖；最高相关 0.303；R383 verified，营运资金效率与盈利/现金流水平不同。 |

### 4.2 中优先级

`ocfps_qoq`（71.7%，corr 0.229，但累计口径需 `_quarterly_flow`）、`eps_qoq`（85.3%，corr 0.337）、`net_income_qoq_ma4`（80.7%，corr 0.376）、`gross_margin_chg_qoq`（73.7%，corr 0.234）、`net_margin_chg_qoq`（90.2%，corr 0.237）、`inventory_turnover_ttm`（64.7%，corr 0.399）、`dividend_growth_ttm`（89.5%，corr 0.349）、`dividend_initiation_flag`（95.7%，corr 0.069，但非零仅约 6.3%）。

### 4.3 低优先级

`accrual`（与 `ocf_ni` corr 0.829）、`debt_ratio_latest`（0.693）、`pb_latest`（价格成分强）、`eps_yoy`（0.965，与 `net_income_yoy_latest` 近重复）、`roe_chg_yoy`（0.875）、`net_margin_chg_yoy`（0.755）、`bps_qoq`（0.578）、以及所有 8Q stability 中覆盖率 <65% 或与已有水平因子高度重叠的版本。

---

## 5. Top 5 与下一轮 R594 建议

### Top 5

1. **`revenue_qoq`**：营收季环比动量；营收短期加速通常先于盈利改善，且与当前已测 `revenue_yoy_latest` 的相关性只有约 0.21。
2. **`net_income_qoq`**：净利润季环比动量；直接捕捉盈利拐点，与已测净利同比/ROE level 相关性低（max 0.17）。
3. **`debt_ratio_chg_qoq`**：资产负债率季环比变化；降杠杆/加杠杆的边际状态，和利润率/现金流类 conditioner 相关性约 0.18。
4. **`core_earnings_ratio`**：核心利润占利润总额比例；高值代表主营利润质量，R383 verified，且与 R589 conditioners 相关性仅约 0.11。
5. **`receivable_turnover_ttm`**：应收账款周转率；营运资金效率改善，R383 verified，与现有 conditioner 相关性约 0.30，且 R584/R586 只否定了 standalone sleeve，没有测试 conditioner 角色。

### 下一轮建议测试数量

建议 **8 个 conditioner**：

- Top 5：`revenue_qoq`、`net_income_qoq`、`debt_ratio_chg_qoq`、`core_earnings_ratio`、`receivable_turnover_ttm`
- 次级 3 个：`ocfps_qoq`（现金创造动量，需 `_quarterly_flow`）、`gross_margin_chg_qoq`（毛利率边际改善）、`inventory_turnover_ttm`（存货效率，R383 verified）

如果主代理希望把本轮控制在最高置信度，可只测 Top 5；若需要维持与 R589 相同的 8-conditioner BH family，则测上述 8 个。`eps_qoq`、`net_margin_chg_qoq`、`dividend_growth_ttm` 作为第二备选，不建议与 `net_income_qoq`/`net_margin` 同时进入同一轮（候选间相关较高）。

---

## 6. 方法与边界

- 原始 metrics：`125,403` 行、`5,578` 个 symbol、`period_end` `2021-03-31..2026-09-30`、`announce_date` `2021-04-29..2026-11-06`。
- R589 panel：`338,017` 行、`1,414` 个交易日、`301` 个 symbol，日期 `2020-12-31..2026-11-05`；R589 使用同一 PIT 财务快照和同一 `R581` price panel。
- raw metrics as-of 连接使用 `load_fundamental_snapshot` 的 `_announce_metrics`（`financial_pit_date`）并将生效日下移 1 日；与 R589 `attach_fundamental_factors` 的口径一致。
- 相关性是每个 date 的横截面 Spearman rank correlation；对每个候选与每个 R589 conditioner 分别计算，再对日期取平均绝对值；`max abs corr` 取 8 个 conditioner 中的最大值，只用于候选去冗余，不是条件 IC 检验。
- 覆盖率是 as-of panel 的非空行数 / panel 行数；`valid_dates` 指至少有一个非空 symbol 的日期。月度/季度字段的日期级覆盖会因前向填充显得连续，实际独立更新次数远少于日数。
- `revenue`、`net_income`、`operating_cash_per_share` 等流量字段在原始 metrics 中可能是累计值；正式 R594 runner 必须使用 `_quarterly_flow`（连续季度差分）或直接使用已提供的 `revenue_qoq`/`net_income_qoq`，不能把简单 `shift(1)` 当作单季 qoq。
- `ext_alt_hs300_dividend_*` 来自 ext_data，不在 metrics 表内；本报告只把它们作为 R383 verified 旁路候选，下一轮若纳入需明确 ext_data 版本和 PIT 审计。
- 本报告只读：没有创建 runner、没有写 parquet、没有发布 ledger。R590 的 0/8 sleeve 结果和 R584/R586 的 standalone financial sleeve 负知识均保留；本报告不把任何候选称为可交易或已通过。
