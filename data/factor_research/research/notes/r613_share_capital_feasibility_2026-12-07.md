# R613 历史股本与 instrument master 补齐可行性预研

> 性质：只读预研笔记。未创建 runner、未发布 ledger、未写任何数据文件（本 notes 除外）、未执行批量抓取或交易。
> 日期：2026-12-07；代码基线：`9a60233d feat(research): add R610 daily shadow append runner and first daily observation`。
> 结论上限：R613 是数据补齐后的 `statistical_screen` 设计；不生成 `active_version`、订单、纸面目标或生产配置。

## 0. 总裁决

| 问题 | 结论 |
| --- | --- |
| 本地 `financials/shares/part.parquet` 能否支撑历史 free_float_ratio | **不能。** 表只有 300 个 symbol，实际是 299 只当前成员 + 已退出的 601059.SH；R526/R387 的 460 只 ever-member 中缺 160 只。 |
| 历史退出成员是否有可补齐源 | **有条件可行。** 东方财富原始 `RPT_F10_EH_EQUITY` 在 3 只退出成员样本上 3/3 成功，包含 `END_DATE`、`NOTICE_DATE`、`LISTING_DATE`、`TOTAL_SHARES`、`UNLIMITED_SHARES`，历史深度到 1993/2009/1997。 |
| 现有 AkShare 封装能否直接复用 | **不能直接复用。** `stock_zh_a_gbjg_em` 丢掉了 `NOTICE_DATE`，且把 `FREE_SHARES` 命名为“已流通股份”，在样例中会把总股本误当流通股本；`stock_share_change_cninfo` 对 2/3 只退出成员返回空记录并发 `KeyError: '公告日期'`。 |
| 现有 provider 能否补历史退出成员 | **不能。** `backend/app/plugins/akshare/provider.py:1040-1042` 把请求集合与当前 HS300 名单取交集；`sync_shares` 又从 `instruments` 取当前标的，因此历史退出成员被静默过滤。 |
| instrument master 是否足够 | **不够。** 当前 `instruments.parquet` 中 300 只当前成员有 188 只 total/float 为空；160 只 R526 退出成员中 150 只有行，但 74 只 total/float 为空，另有 10 只无行。它只是当前快照，不是历史序列。 |
| PIT 语义是否有问题 | **有。** 本地 `period_end` 实际是“变动日期”，不是财报报告期；24.14% 的记录公告日早于变动日，现有 `backend/app/share_capital.py` 只用 `announce_date` 做 as-of，会提前采用尚未生效的股本。 |
| R613 是否可立项 | **有条件可行，当前不能直接开跑。** 技术路径成立；必须先完成 460 只 ever-member 的只读回填与 QA，达到符号覆盖和 PIT 门禁后再做统计筛查。 |

一句话结论：**历史股本不是“无源可补”，而是“现有产品链路把历史退出成员挡在门外”。** 东方财富原始接口是最有希望的统一主源；R613 应先做数据回填和 PIT 审计，再谈 free_float_ratio / 股本事件因子的 alpha。

## 1. 本地 shares 表现状

### 1.1 表结构与覆盖

`data/financials/shares/part.parquet` 实测：

| 项 | 实测值 |
| --- | ---: |
| 行数 | 15,457 |
| symbol 数 | 300 |
| 列 | `symbol`, `period_end`, `announce_date`, `total_shares`, `float_shares` |
| 空值 | 5 列均 0 空值 |
| `period_end` 范围 | 2009-12-29 .. 2026-10-16 |
| `announce_date` 范围 | 2009-12-24 .. 2026-10-17 |
| `symbol + period_end` 重复 | 0 |
| `symbol + announce_date` 重复组 | 166 组、涉及 334 行、97 个 symbol |
| 每 symbol 行数 | 最小 4、P10 22、中位 48、P90 82、最大 179、均值 51.52 |
| `float_shares / total_shares` | 最小 0.0127、P25 0.7349、中位 0.9795、均值 0.8259、最大 1.0；无 null、无 <=0、无 >1 |

最短历史的 symbol（含已退出的 601059.SH）包括 `001280.SZ`（4 行，首期 2025-12-03）、`600930.SH`（6 行）、`001391.SZ`（8 行）、`601059.SH`（10 行）、`601136.SH`（11 行）。这说明表覆盖差异不只来自“退出成员”，也来自次新股和上市较晚的当前成员。

按 `period_end` 年份的行数从 2009 年的 152 行增长到 2022 年的 1,327 行、2024 年的 1,317 行；2018 年 835 行、2019 年 908 行、2020 年 1,133 行，表本身具备 2018 年以来的深度，问题在 symbol 覆盖而不是日期深度。

按 symbol 的首期覆盖：150 只从 2009 年开始；63 只首期晚于 2018-01-01、43 只晚于 2020-01-01、14 只首个 PIT 可用日晚于 2022-05-05。symbol 内部相邻记录的最大间隔为 184 个自然日，没有 >365 天的断档；因此“每 symbol 的 period_end 覆盖”主要是起点晚，而不是中间长缺口。

### 1.2 `period_end` 与 `announce_date` 的真实语义

本地表的字段来源可从 `backend/app/plugins/akshare/provider.py:1060-1089` 确认：

- `period_end` 映射 AkShare/CNINFO 的 `变动日期`，不是财务报表的 `报告期`。
- `announce_date` 映射 `公告日期`，不是“最后更新日”。
- 总股本和已流通股份来自 CNINFO 的“万股”，provider 乘以 `10,000` 存为实际股数。

因此 `period_end` 的真实含义是**股本变动生效/记录日期**；其中 58.5% 落在 03/06/09/12 月末，是定期股本结构快照，41.5% 是增发、解禁、债转股等事件日期。不能把 `financial_pit_date(period_end, announce_date)` 直接套到这张表：那会把“变动日”误当“报告期”，并错误施加 Q1/H1/Q3/FY 的法定披露截止日。

公告日与变动日的关系实测：

| 关系 | 行数 | 占比 | 说明 |
| --- | ---: | ---: | --- |
| `announce_date < period_end` | 3,731 | 24.14% | 公告先于生效；现有 `announce_date` as-of 会提前采用尚未生效的股本 |
| `announce_date = period_end` | 628 | 4.06% | 同日公告/生效 |
| `announce_date > period_end` | 11,098 | 71.80% | 公告晚于生效；现有口径相对保守 |
| 负 lag 最小值 | -23 天 | — | 最多提前 23 个自然日 |
| 正 lag 最大值 | +197 天 | — | 最多滞后 197 个自然日 |
| 全部 lag 中位数 | +42 天 | — | 正 lag 子集中位数约 +59 天 |

负 lag 中有 119 行提前至少 11 天、2 行提前至少 20 天。对事件因子而言，1 个交易日就可能改变信号归属；不能把“公告日”当成“生效日”。

### 1.3 现有 PIT 实现的问题

`backend/app/share_capital.py` 的 `apply_historical_float_shares` 实测逻辑：

1. 只读取 `announce_date` 作为 `_share_available_date`（L54-L75）。
2. 按 `symbol + announce_date` 去重，保留 `period_end` 较晚的一条（L73-L75）。
3. 用 `join_asof(..., strategy="backward")` 在交易日上取 `announce_date <= trade_date` 的最新记录（L80-L95）。
4. 当天行保留 `rows.float_shares`，历史行用 `coalesce` 回退（L97-L102）。

这带来三类风险：

- **提前生效**：24.14% 的记录公告早于变动日，理论上应至少等到 `period_end`；现有实现会提前，最多 23 个自然日。
- **同日去重丢事件**：166 组 `symbol + announce_date` 重复涉及 334 行；按公告日 unique 会把同一公告日的多个不同变动日合并，且保留“变动日更晚”的记录，可能把未来才生效的股本提前应用。
- **同日可用**：`join_asof` 使用 `<=`，公告日当天即生效；`financial_pit_analysis` 的财务因子则是“生效日 + 1 天、严格晚于生效日”。R613 不应沿用当前 turnover 的同日口径。

结论：**现有 `share_capital.py` 适合作为“有历史股本优先、否则回退 instruments”的兼容路径，不适合直接作为 R613 的 PIT 数据构建器。** 另建 `share_pit_date` 并在研究面板中严格 T+1，是更安全的路径。

### 1.4 instrument master 现状

`data/instruments/instruments.parquet` 实测 5,582 行、13 列，`as_of` 全部为 2026-12-07；`total_shares`/`float_shares` 是当前快照字段，不是历史序列。

| 集合 | 有行 | total/float 均非空 | 备注 |
| --- | ---: | ---: | --- |
| 当前 300 成员 | 300 | 112 | 188 只 total/float 为空，listing_date 也为空 |
| R526 历史退出 160 只 | 150 | 76 | 74 只有行但 total/float 为空，10 只无行 |
| R526 ever 460 只 | 450 | 188 | 262 只 total/float 为空，10 只无行 |

R526 历史退出成员中缺失 instrument 行的 10 只为：
`000627.SZ`, `000671.SZ`, `000961.SZ`, `600068.SH`, `600297.SH`, `600705.SH`, `600837.SH`, `601059.SH`, `601198.SH`, `601989.SH`。

补充：R580 结果曾记录“81 of 160 historical constituents absent from instrument master”；当前 `instruments.parquet` 的 mtime 为 2026-12-07 11:54，实测已降为 10 只。**R580 的 81 是旧文件时点数据，不能拿来描述当前状态。** 但 74 只已有行但 share 字段为空，说明“补了 symbol”不等于“补了股本”。

## 2. 缺口量化

### 2.1 两个 ever-member 口径必须分开

任务背景中的“459/460”在本次文件中应取 **460**：`data/research/r387_membership/daily_snapshots.parquet` 和 `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` 都是 460 个 distinct symbol、每 session 300 只，未发现 459 个 distinct 的名单版本。

| 口径 | sessions | rows | distinct symbol | 当前成员 | 历史退出 |
| --- | ---: | ---: | ---: | ---: | ---: |
| R526 PIT bundle | 1,414 | 424,200 | 460 | 300 | 160 |
| R387 daily snapshots | 1,425 | 427,500 | 460 | 300 | 160 |
| R157 monthly + R387 日频的并集 | — | — | 564 | 300 | 264 |

R526 与 R387 在共同 session 上逐行一致；R387 是 R526 的超集，仅多 2026-11-06..2026-11-20 的 11 个 session。R526 最后一个 session（2026-11-05）的 300 只与 `data/hs300/current_members.json`（as_of 2026-12-04）完全一致。R157 是 2018-01-01..2020-12-01 的 36 个月频快照、共 403 个 symbol；其中 104 个没有进入 R387，因此真并集是 564，不是 460。

R613 建议使用 **R526 的 460 只 ever-member**，与 R604/R581 的 2022-05-05..2026-11-05 样本一致；如果要扩展到 2018-2020，才需要额外补 R157-only 的 104 只。

### 2.2 R526 460 只的 shares 缺口

| 集合 | 数量 | 在 shares 表 | 不在 shares 表 |
| --- | ---: | ---: | ---: |
| 当前 300 成员 | 300 | 299 | 1：`002294.SZ` |
| R526 历史退出成员 | 160 | 1：`601059.SH` | 159 |
| R526 ever-member | 460 | 300 | 160 |

因此更准确的说法是：

- **shares 表不是“当前 300 只”**：它包含 299 只当前成员 + 已退出的 `601059.SH`，并缺当前成员 `002294.SZ`。
- **历史退出成员覆盖 1/160**：只有 `601059.SH` 有 10 行股本记录，其余 159 只没有。
- **ever-member 总缺口 160/460**：其中 159 只是历史退出成员，1 只是当前成员。

R604 笔记中的 `free_float_ratio` 探索性覆盖率 82.09%、1,093 个有效日期、中位横截面 245，正是基于这张 300-symbol 旧表；它不能当作 460 只全历史的覆盖率，也不能在换源后直接复用。R613 必须在 R613-D 完成后重新计算覆盖率与面板分布。

若按 R157+R387 的真并集 564 只统计，shares 表覆盖 300/564，缺 264 只：其中 1 只是当前成员 `002294.SZ`，另 263 只是历史退出成员；历史退出成员覆盖 1/264。

### 2.3 退出时间分布

R526/R387 的 160 只历史退出成员，按 R526/R387 最后一个有记录的 `query_date` 统计：

| 最后观察日 | 数量 | 说明 |
| --- | ---: | --- |
| 2021-07-16 | 20 | 2021 年调仓 |
| 2022-01-14 | 18 | 2022 年调仓 |
| 2022-06-10 | 26 | 2022 年调仓 |
| 2023-03-17 | 10 | 2023 年调仓 |
| 2023-06-09 | 6 | 2023 年调仓 |
| 2023-12-08 | 14 | 2023 年调仓 |
| 2024-06-14 | 11 | 2024 年调仓 |
| 2024-12-13 | 16 | 2024 年调仓 |
| 2025-03-07 | 1 | 600837.SH |
| 2025-06-13 | 6 | 2025 年调仓 |
| 2025-09-05 | 1 | 601989.SH |
| 2025-12-12 | 11 | 2025 年调仓 |
| 2026-06-12 | 19 | 2026 年调仓 |
| 2026-10-16 | 1 | 601059.SH |

按年份：2021 年 20 只、2022 年 44 只、2023 年 30 只、2024 年 27 只、2025 年 19 只、2026 年 20 只。这里的“退出日”是**名单最后一个有记录 session**，不是交易所公告日；R157-only 的 104 只只有月频精度（2018-06-01、2018-12-01、2019-06-01、2019-12-01、2020-06-01、2020-12-01 六组）。

### 2.4 shares + instruments 的合并覆盖

以 `shares` 有任意记录或 `instruments` 的 total/float 均非空为“有股本值”：

| 集合 | 数量 | 有任意股本值 | 无任何股本值 |
| --- | ---: | ---: | ---: |
| R526 当前 300 | 300 | 300 | 0 |
| R526 历史退出 160 | 160 | 77（1 shares + 76 instruments） | 83 |
| R526 ever 460 | 460 | 377 | 83 |
| R157+R387 历史退出 264 | 264 | 122（1 shares + 121 instruments） | 142 |

结论：instruments 只能补一部分当前值和少量退出成员的最新值；**历史退出成员仍有 83/160 没有任何股本值，且没有任何时间序列**。R613 的缺口不是“再补几个 symbol”，而是要补 160 只的逐次变动历史。

## 3. 补齐源实测

### 3.1 小样本边界

本次只取 3 只 R526/R387 历史退出成员，未做全量抓取：

| symbol | 最后名单日 | shares | instruments | 选择理由 |
| --- | --- | ---: | ---: | --- |
| 600837.SH | 2025-03-07 | 无 | 无 | 测试“退出 + instrument 也缺”的最难情况 |
| 601989.SH | 2025-09-05 | 无 | 无 | 测试“退出 + instrument 也缺”的第二个样本 |
| 000723.SZ | 2023-12-08 | 无 | 有当前值 | 测试“退出但 instrument 有行”的对照，并覆盖深市代码 |

网络访问只针对这 3 个 symbol 做小样本探测，没有运行全市场同步、没有写任何 parquet。

### 3.2 数据源实测结果

| 源 | 600837.SH | 601989.SH | 000723.SZ | 深度 | 公告日 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| `ak.stock_share_change_cninfo`（巨潮） | 空 `records`，AkShare 抛 `KeyError: '公告日期'` | 空 `records`，同样报错 | 70 行、44 列，变动日 2009-12-31..2026-09-30，公告日 2010-04-23..2026-10-09 | 000723 到 2009；两只退出成员样本无数据 | 有 | 只能补仍有当前记录的股票，不能单独承担历史退出成员回填 |
| `ak.stock_zh_a_gbjg_em`（东财封装） | 31 行 | 30 行 | 66 行 | 1993-10-12..2024-08-15；2009-11-25..2024-05-27；1997-05-15..2026-09-30 | **无** | 3/3 成功，但缺公告日；`已流通股份` 映射的是 `FREE_SHARES`，样例中会高估流通股 |
| 东财原始 `RPT_F10_EH_EQUITY` | 31 行 | 30 行 | 66 行 | 同上 | **有**，3 个样本 `NOTICE_DATE` 空值均为 0 | **首选主源**：3/3 成功，带 `NOTICE_DATE`、`LISTING_DATE`、`TOTAL_SHARES`、`UNLIMITED_SHARES` |
| 新浪 `vCI_StockStructure` HTML | 29 个事件 | 29 个事件 | 63 个事件 | 1993-10-12..2024-08-15；2009-11-25..2024-05-27；1997-05-15..2026-09-30 | 有，2018 后无 1900 占位 | 3/3 可解析，但 2018 后事件数 4/4/36，少于东财；`流通A股` 对 A+H 口径有歧义，只适合交叉校验 |
| 腾讯旧 `stockhtm.finance.qq.com/corp1/stk_structure.php` | HTTP 200 后 302 到新闻页 | 同上 | 同上 | 无股本数据 | 无 | 不可用；`stock.finance.qq.com` 在本机 DNS 解析失败 |
| 其他 AkShare 股本函数 | `stock_share_hold_change_bse/sse/szse`、`stock_shareholder_change_ths`、`stock_lh_yyb_capital` | — | — | — | 无 | 这些是股东持股变动/营业部资本，不是 `total_shares/float_shares` 时间序列 |

### 3.3 东财原始接口是本轮最重要的发现

东财原始接口 `https://datacenter.eastmoney.com/securities/api/data/v1/get`，`reportName=RPT_F10_EH_EQUITY`，`columns=ALL` 返回的字段中包含：

- `END_DATE`：变动日期；
- `NOTICE_DATE`：公告日期；
- `LISTING_DATE`：上市日期；
- `TOTAL_SHARES`：总股本（实际股数）；
- `UNLIMITED_SHARES`：无限售/流通股份（实际股数）；
- `LISTED_A_SHARES`、`B_FREE_SHARE`、`H_FREE_SHARE`、`OTHER_FREE_SHARES`：分市场流通股分项；
- `FREE_SHARES`：该字段在 000723 的 2024-03-31 和 2026-09-30 两行均等于 `TOTAL_SHARES`，与 `LIMITED_SHARES` 矛盾，**不能当 float_shares**；
- `CHANGE_REASON`：变动原因。

3 个样本的 `NOTICE_DATE` 与 `END_DATE` lag：

| symbol | 行数 | lag 最小/中位/最大（天） | 公告早于/等于/晚于变动日 |
| --- | ---: | --- | --- |
| 600837.SH | 31 | -16 / -5 / +107 | 20 / 3 / 8 |
| 601989.SH | 30 | -9 / +2 / +120 | 10 / 3 / 17 |
| 000723.SZ | 66 | -13 / +2 / +116 | 19 / 6 / 41 |

这直接证明：**只按 `NOTICE_DATE` 做 as-of 不够，必须把 `END_DATE` 和 `LISTING_DATE` 一起纳入 `max`。**

### 3.4 东财封装与 CNINFO 的口径差异

以 `000723.SZ` 做重叠核对：

- CNINFO 返回 70 行，东财原始返回 66 行；
- 46 个共同变动日中，`总股本` 46/46 一致；
- `已流通股份` 有 32/46 一致，14/46 不一致，最大差异约 2.98 亿股（约占总股本 6.9%）；
- CNINFO 有 24 个东财没有的日期，东财有 20 个 CNINFO 没有的日期，二者不是简单包含关系。

因此：

- **不能把 CNINFO 和东财的 `float_shares` 直接拼接**；至少必须带 `source` 列并做 source-mixed 敏感性。
- 若 R613 追求“一个总体定义”，优先用东财原始接口统一取 460 只，并以 `UNLIMITED_SHARES` 作为 float；CNINFO 只做 active 样本核对。
- 若东财全量覆盖不达标，再考虑“CNINFO 优先 active + 东财补 exit”，但必须把 source 作为协变量或至少做排除混合源的稳健性结果。

单位提醒：

- CNINFO `总股本`/`已流通股份` 是“万股”，需乘 10,000；
- 东财原始 `TOTAL_SHARES`/`UNLIMITED_SHARES` 是实际股数；
- 新浪 HTML 的“总股本/流通A股”是“万股”，需乘 10,000；
- 本地 shares 的 e9 级数值是实际股数，不能再乘 10,000。

## 4. PIT 语义与推荐规则

### 4.1 `share_pit_date` 定义

参照 `backend/app/backtest/fundamentals.py:184-194` 和 `_latest_effective_snapshot`（L918-L940）的模式，但不要套用财务报告的法定截止日。建议：

```text
change_date  = END_DATE          # 股本变动生效/记录日
notice_date  = NOTICE_DATE       # 公告日；缺失或 1900-01-01 视为不可用
listing_date = LISTING_DATE      # 新股份上市日；缺失时退化为 change_date
pit_date     = max(change_date, notice_date, listing_date)
usable_date  = pit_date + 1 个自然日；在面板中要求 trade_date > pit_date
```

说明：

- `max` 同时处理三种情况：公告早于生效（等到生效）、公告晚于生效（等到公告）、上市晚于变动（等到上市）。
- 不直接使用 `financial_pit_date(period_end, announce_date)`，因为 `period_end` 是变动日而非报告期；也没有 Q1/H1/Q3/FY 的法定截止日可套。
- 若 `notice_date` 缺失：R613 的 PIT 因子按 null 处理，不用 `change_date` 独自替代；若只做 turnover 的兼容路径，可保留现有回退行为，但必须单独披露。
- 若 `listing_date` 缺失：用 `change_date`；这是较弱的保守性，需在数据 QA 中统计缺失率。
- 同一 `pit_date` 多行时：按 `(symbol, pit_date)` 排序，保留 `change_date` 最晚的一条；不要按 `announce_date` 去重。

### 4.2 与现有代码的关系

- `backend/app/share_capital.py` 当前是 `announce_date` only + `<=` 同日 + `unique(by announce_date)`；R613 不应复用它作为研究 PIT builder。
- `backend/app/backtest/fundamentals.py` 的语义是“生效日 + 1 天，`date > announce`”；R613 的 share 规则应与之同构，而不是与 turnover 的旧行为同构。
- `backend/tests/test_financial_shares.py:142-143` 目前断言公告日当天即使用新股本；如果未来修改产品 `share_capital.py` 为 T+1，必须同步修改该测试和所有 enriched 重建路径，不能只改研究代码。
- R604 笔记写的“公告日+1 生效”与现有 `share_capital.py` 的 `<=` 实际不一致；R613 必须在预注册中明确采用严格 T+1 口径。

### 4.3 PIT QA 规则

R613 数据构建必须通过：

1. 每条记录 `change_date`、`notice_date` 可解析；`notice_date` 覆盖率 ≥99%（按 460 只有效记录加权）。
2. 独立审计：对每个 factor 行 `(symbol, date)`，使用的最近记录满足 `pit_date < date`；0 个违反。
3. 同一 `symbol + change_date` 无重复；同一 `symbol + pit_date` 去重后有确定性 tie-break。
4. `0 < UNLIMITED_SHARES <= TOTAL_SHARES`；`free_float_ratio` 在 (0,1]；异常置 null 并计数。
5. 所有事件窗口只使用 `date` 当日已知的 PIT 记录；不得用未来 `LISTING_DATE` 反向填充当前状态，除非该事件的 `NOTICE_DATE <= date` 且预注册为“已知未来解禁日程”。

## 5. R613 研究设计（条件可行）

### 5.1 先做数据回填，不做因子

R613 建议拆成两个阶段：

**R613-D（数据回填与 QA，前置）**

- 目标：460 只 R526 ever-member 的 2009/上市以来至 2026-11-05 的股本历史；至少确保每只有 2018-01-01 以前或上市以来的历史。
- 主源：东财原始 `RPT_F10_EH_EQUITY`；请求 `columns` 至少包含：
  `SECUCODE, END_DATE, NOTICE_DATE, LISTING_DATE, TOTAL_SHARES, UNLIMITED_SHARES, LISTED_A_SHARES, B_FREE_SHARE, H_FREE_SHARE, OTHER_FREE_SHARES, CHANGE_REASON`
- 输出：研究专用 `r613_share_capital_pit` 数据集（含 `source`、原始响应 hash、`change_date`、`notice_date`、`listing_date`、`total_shares`、`unrestricted_shares`、`change_reason`），不直接覆盖 `data/financials/shares/part.parquet`。
- 覆盖门禁：
  - 460 只中至少 437 只（95%）有可用历史；
  - 每只至少覆盖上市日或 2018-01-01 至 2026-11-05 的 90% 年度区间；
  - `NOTICE_DATE` 覆盖 ≥99%；
  - `UNLIMITED_SHARES`/`TOTAL_SHARES` 合法率 100%（允许 null 但必须记录原因）；
  - 3 只样本 + 随机抽样 20 只与 CNINFO/Sina 做交叉核对，total 一致率 ≥99%，float 差异 >5% 的日期必须列明来源差异。
- 若覆盖门禁失败：R613 标记 `data_gap`，不进入因子筛查；不能用当前 300 只结果冒充历史结论。

**R613-S（统计筛查）**

- 仅在 R613-D 完成后、冻结数据 hash、发布独立的预注册和 sidecar 后开始。
- `research_type=statistical_screen`；`output_policy.active_version=null`；不生成订单/纸面目标。
- 不跑组合回测；`standard_validation.gbm=not_applicable`、`parameter_mc=not_applicable`，与 R581/R604 的统计筛查一致。

### 5.2 样本与窗口

- 成员：R526 PIT 日频成员，460 只 ever-member。
- 主样本：2022-05-05 .. 2026-11-05；1,093 个交易日、名义 327,900 个成员-日。
- 训练：2022-05-05 .. 2024-12-31。
- 验证：2025-01-01 .. 2025-10-13。
- 近期：2025-10-14 .. 2026-11-05，仅诊断，不参与选择。
- 数据完整性：按 R581/R604 处理 `2026-10-15` 非交易日和 5 个全市场快照日；不重跑或删除正常交易日。
- 有效横截面按 R526 的 300 只/日上限和缺失成员逐日计算，不用当前名单回填。

### 5.3 候选因子

所有方向先验固定为“低好”；不在训练集上翻转方向。若训练 IC 方向与先验相反，直接判定 reject，不做反向救援。

| id | 公式 | 方向 | 说明 |
| --- | --- | --- | --- |
| `sc613_ffr_low` | `UNLIMITED_SHARES / TOTAL_SHARES` | 低 | 流通比例低，筹码稀缺/大股东控制溢价；方向先验弱，严格按训练段确认 |
| `sc613_ffr_yoy_low` | `ffr_t / ffr_{t-252交易日} - 1` | 低 | 一年流通比例变化；只使用 PIT as-of 值，缺失不补 |
| `sc613_dilution_20d_low` | `max(0, TOTAL_SHARES_t / TOTAL_SHARES_{t-20交易日} - 1)` | 低 | 过去 20 个交易日总股本扩张，代表增发/债转股/股权激励等稀释压力 |
| `sc613_unlock_excess_20d_low` | `max(0, FLOAT_GROWTH_20d - max(0, TOTAL_GROWTH_20d))` | 低 | 流通股增长超过总股本增长的差额，代表解禁/流通供给冲击 |

其中：

```text
TOTAL_GROWTH_20d = TOTAL_SHARES_t / TOTAL_SHARES_{t-20} - 1
FLOAT_GROWTH_20d = UNLIMITED_SHARES_t / UNLIMITED_SHARES_{t-20} - 1
```

补充规则：

- 所有因子在日截面做 1%/99% winsorize；缺失保持 null，不以 0 填充。
- `sc613_ffr_yoy_low` 的 252 交易日按面板交易日计算；若历史不足或 lag 值缺失，置 null。
- 事件窗口 `20` 个交易日为主口径；`60` 个交易日只做稳健性披露，不进入选择、不进 BH family。
- 对已知拆股/送转/转增等“不改变经济股本”的 `CHANGE_REASON`，事件因子窗口置 null 或做敏感性剔除；不能把拆股误判为增发。
- `UNLIMITED_SHARES` 缺失时，允许用 `LISTED_A_SHARES + B_FREE_SHARE + H_FREE_SHARE + OTHER_FREE_SHARES` 重算；四项都为空则 null，不用 `FREE_SHARES` 兜底。

### 5.4 增量口径与 BH family

严格对接 R581/R604 的统计口径：

- 基线：R547 `stable7` rank-percentile composite，成员为
  `amount_level`, `bollinger_width`, `dividend_yield_quantile`, `fund_holding_ratio_absolute`, `max_return`, `turnover_level`, `vol_of_vol`。
- 增量：`0.8 * stable7_pct + 0.2 * candidate_pct`；`incremental IC` 是逐日 combined-vs-base rank IC 差。
- 主收益：5 个交易日 forward close-to-close return；20/60 日只做披露。
- 主 IC：日截面 Spearman rank IC，方向已应用；NW lag=20 的单侧 IC p（`IC > 0`）。
- 增量 p：NW lag=5 的双侧 normal p。
- BH family：**4 个候选 × 1 个 5 日主口径 = 4 个检验**，BH 使用训练段增量 NW5 p，q ≤ 0.20。
- 同时在报告中给出对 R578-13 等权分数的相关和二次增量检查，但它不是主增量基线；R581/R604 的主基线是 stable7。
- 近端样本只报告，不用于选择；若近期反向，只记为诊断。

### 5.5 Gate 表

| Gate | 阈值 | 说明 |
| --- | ---: | --- |
| panel coverage | ≥75% | 与 R581/R604 一致；按 R526 有效成员-日计算 |
| valid dates | ≥500 | 每日非空横截面 ≥30 |
| median cross-section | ≥30 | 不能用少数股票主导 |
| train IC | ≥0.005 且方向与先验一致 | 方向固定为低好，不翻转 |
| train NW20 one-sided p | ≤0.20 | IC 单侧 |
| validation IC | >0 且与训练同号 | 验证段独立 |
| recent IC | 仅报告 | 不参与选择 |
| incremental train Δ | >0 | 80/20 组合相对 stable7 |
| incremental NW5 p | ≤0.20 | 双侧 |
| BH q | ≤0.20 | 4 个候选的训练增量 p |
| max corr vs stable7 | ≤0.85 | 月度截面均值相关 |
| max corr vs R578-13 | ≤0.85 | 独立性检查 |
| neutralized train/validation IC | >0 | 行业 L1 + log float MV 中性化稳健性 |
| source symbol coverage | ≥95% | 460 只中至少 437 只有效 |
| PIT violations | 0 | 独立审计 |

### 5.6 结果上限与停止规则

- 最多 `watch_only`；不产生 `active_version`、订单、纸面目标、生产配置。
- 若 0 个候选通过：写入负知识，关闭“历史股本/free_float_ratio/事件冲击”在 2022-2026 本地数据上的方向，不再搜索 10/20/60 日窗口、方向翻转、事件定义或权重。
- 若 1-2 个通过：只报告统计筛查 finalist，不直接组合化；后续是否组合化另立研究。
- 若数据覆盖或 PIT 门禁失败：不得进入统计筛查，结论为 `data_gap`。
- 不允许在看到结果后增加事件类型、改变 20 日窗口、把 60 日改成主口径，或用近期样本调方向。

### 5.7 替代方案与阻塞

| 情况 | 处理 |
| --- | --- |
| 460 只东财全量覆盖失败 | 尝试“东财 + 新浪公告日”交叉补齐；仍失败则 R613 不成立，保留当前 300 只诊断但明确标注幸存者偏差，不能发表历史结论。 |
| 东财不可用但 CNINFO 可用 | 只能覆盖仍有当前记录的成员；不能解决 159 只退出成员，R613 仍不成立。 |
| 仅能补 symbol、不能补历史 | `instruments` 只能做当前 fallback；不能替代 `shares` 历史，R613 不成立。 |
| 只做 turnover/涨跌停修复 | 可先补 `shares` 和 `instruments` 的当前/历史字段，按现有 `share_capital.py` 兼容路径修；不要把它包装成 free_float_ratio alpha 研究。 |
| 未来想覆盖 2018-2020 | 还需额外补 R157-only 的 104 只退出成员，并把 564 只全集纳入回填；R613 当前 460 只样本不需要这一步。 |

## 6. 对 instrument master 的具体补齐建议

1. **先补 10 只 R526 退出成员的行**：`000627.SZ`, `000671.SZ`, `000961.SZ`, `600068.SH`, `600297.SH`, `600705.SH`, `600837.SH`, `601059.SH`, `601198.SH`, `601989.SH`。这是一次 symbol 级主数据补齐，不会自动产生历史股本。
2. **补 188 只当前成员和 74 只已有行但 total/float 为空的字段**：用东财最新记录或 EM 原始接口的 latest record 填 `total_shares`、`float_shares`、`listing_date`；不要把当前值写入历史。
3. **补 002294.SZ 到 shares 表**：它是当前成员但 shares 缺失；可用最新 CNINFO/EM 记录补当前值，再补历史。
4. **把 `601059.SH` 从“当前 shares 表”逻辑中显式区分**：它已退出，仍留在 shares 表说明表是 2026-10-17 的旧名单切片；不要用 `current_members.json` 直接假设 shares 的 300 只等于当前 300 只。
5. **instruments 只做当前 fallback**：历史 free_float_ratio 和事件因子一律读 `shares`/R613 PIT 数据集；`instruments` 的 `as_of=2026-12-07` 不能作为历史 PIT 证据。

## 7. 最终判断

### 7.1 可行性

**可行，但为条件可行，不是当前即可发布。**

- 技术可行性：东财原始接口在 3/3 退出成员样本上成功，历史深度覆盖 2018 年以前，且带公告日/上市日；优于 CNINFO（退出成员样本为空）和腾讯（无可用接口）。
- 数据可行性：当前 shares 表无法覆盖 160/460 ever-member；instrument master 也无法替代历史序列；必须做一次经批准的 460 只回填。
- 研究可行性：R613 的 free_float_ratio + 稀释/解禁事件因子设计与 R581/R604 的统计口径可对接；可以立项，但先做 R613-D 数据门禁。
- 结论上限：即使通过，也只是 `watch_only` 统计筛查；不能声称组合收益、容量或生产可用。

### 7.2 阻塞

1. **全量 460 只东财覆盖未验证**：本次只测 3 只；必须做 460 只小规模分页/限速回填并核对 `NOTICE_DATE`、`UNLIMITED_SHARES`。
2. **跨源 float 口径未统一**：CNINFO 与东财在 000723 样本 14/46 个共同日期不一致；混合源会产生不可解释的截面偏差。
3. **现有 provider 有 current-HS300 gate**：不修改 provider 或增加显式 backfill 模式，历史退出成员永远进不了 shares。
4. **现有 `share_capital.py` 是 announcement-only + 同日生效**：R613 必须另建 PIT builder；若未来产品化，需要兼容测试与 enriched 重算。
5. **instrument master 缺少 10 只 R526 退出成员和 262 只 ever-member 的 total/float**：不补只能靠 shares，但 shares 又缺 160 只，互为约束。

### 7.3 推荐下一步

1. 先获得用户批准，执行 **R613-D**：460 只东财原始接口只读回填到研究数据目录，保留每只 symbol 的原始响应 hash、抓取时间和失败原因；不覆盖产品 `shares` 表。
2. 用 R613-D 的 QA 结果决定是否启动 R613-S；QA 不通过就只记录 `data_gap`。
3. QA 通过后，按本笔记冻结 R613-S 预注册、4 个候选、5 日主口径、stable7 80/20 增量、BH=4；再创建 runner 和 ledger。
4. 如果 R613-S 0 通过，写入负知识并停止该数据方向；如果通过，最多 `watch_only`，另立组合化研究。

## 附录 A：本次只读输入哈希

| 文件 | SHA-256 |
| --- | --- |
| `data/financials/shares/part.parquet` | `f322f1d279c08f852b7edb16a6a15002bce0dd095623326e25d0cb1e05851177` |
| `data/instruments/instruments.parquet` | `5bf64d37d297d7314e43401b13d5e5858887718d2de8edf25913592ee418c90b` |
| `data/research/r157_membership/monthly_snapshots.parquet` | `5f3284b954847ccf63d7349d884c2a986dec7a580cf9abd38075c7ed8f810d36` |
| `data/research/r387_membership/daily_snapshots.parquet` | `4634484e36c13612bbbd3ca0ddffa226a9e9b85202fc4d157f5730c3aadd61a8` |
| `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` | `3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d` |
| `data/hs300/current_members.json` | `f97f140a72eb9b6c6aafb902a276cca9b952deaaa02fe9ab7f544ed5cb58d1e7` |

## 附录 B：只读复核要点

- `data/financials/shares/part.parquet`：15,457 行、300 symbol、5 列，`period_end`/`announce_date` 无空值，`symbol+period_end` 无重复。
- `R526`：1,414 sessions、424,200 行、460 distinct symbols、300 current、160 historical exits。
- `R387`：1,425 sessions、427,500 行、460 distinct symbols、300 current、160 historical exits；是 R526 的超集。
- `R157`：36 个月频快照、10,800 行、403 distinct symbols；与 R387 并集 564 distinct、264 historical exits。
- R526 历史退出 160 只：shares 覆盖 1 只（`601059.SH`）；instruments 有行 150 只、total/float 均非空 76 只；合并后 77/160 有任意股本值，83/160 完全没有。
- `instruments` 当前 300 只：300 行，但 188 只 total/float 为空。
- 东财原始接口 3/3 成功；`NOTICE_DATE` 空值 0；600837/601989/000723 行数分别为 31/30/66。
- CNINFO 3 只样本：仅 000723 成功（70 行）；600837/601989 空 `records`，AkShare 报 `KeyError: '公告日期'`。
- 新浪 3/3 HTML 可解析；腾讯旧接口 302 到新闻页，`stock.finance.qq.com` DNS 失败。
