# R579-WX2：r387 窗口扩展的幸存者偏差 amendment

> 本证据是 `feasibility_probe` 的带日期 amendment（`R579-WX2`），只用于补齐原 `R579-WX` 预检缺失的第 3 项限定。
> 只读审计：不重跑、不改写任何冻结结果；不声明可交易性、收益或生产可用。

## 1. 本 amendment 存在的原因

原产物 `r579_window_extension_probe_2026-12-04_result.{json,md}` 覆盖了两项限定：

- (a) `+11 交易日` 远低于任何独立 OOS 门槛 —— 原 JSON 已写明。
- (b) 仅适用于纯价量因子 —— 原 MD 有，原 JSON 无显式措辞。

但第 3 项限定完全缺失：

- (c) **扩展后仍含幸存者偏差** —— 原 JSON 与 MD 全文均未出现。

本 amendment **不修改原字节**，只新增带日期的新证据。

## 2. 原结果指纹（只读引用）

| 项 | 值 |
| --- | --- |
| path | `data/factor_research/research/r579_window_extension_probe_2026-12-04_result.json` |
| sha256 | `c47b4991f90b05ad2cf833fefac1195c7cfd8a53a75352cafd5b124daf8f9671` |
| 与预期指纹一致 | 是 |
| research_id | `R579-WX` |
| known_limits 条数 | 4 |
| 是否提到 survivor/bias | 否 |

## 3. r387 vs r526 名单复核

| 项 | r387 | r526 |
| --- | ---: | ---: |
| rows | 427500 | 424200 |
| sessions | 1425 | 1414 |
| distinct symbols | 460 | 460 |
| 每 session symbol 数 | [300] | [300] |
| 起始 | 2020-12-31 | 2020-12-31 |
| 结束 | 2026-11-20 | 2026-11-05 |

- 共同 session：1414
- 仅在 r526：0 行
- 仅在 r387（共同 session 内）：0 行
- name 差异：0 行
- r387 多出的 session（11 个）：2026-11-06, 2026-11-09, 2026-11-10, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20

## 4. 真实 `load_pit_membership` 校验

- r526（未打补丁）：1414 sessions，每 session [300]。
- r387（仅替换模块级 `PIT_BUNDLE` 常量后调用真实函数）：1425 sessions，每 session [300]。
- 是否通过 300-per-session 校验：**是**。

## 5. 扩展的硬约束

| 数据 | 最大日期 | 期望 | 一致 |
| --- | --- | --- | --- |
| `alt_hs300_required_fields` | 2026-11-05 | 2026-11-05 | 是 |
| `five_leg_required_fields` | 2026-11-05 | 2026-11-05 | 是 |
| `industry_history.effective_date` | 2026-10-14 | 2026-10-14 | 是 |

## 6. 扩展窗口 K 线覆盖（2026-11-06 → 2026-11-20）

- 找到 11 个 K 线分区。
- 每 session 命中价格的 r387 成员数最小：300；最大缺失：0。
- 11 个 session 是否全部 300/300：**是**。

| date | r387 want | K 线行数 | K 线 symbol 数 | 有价格成员 | 缺失 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2026-11-06 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-09 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-10 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-11 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-12 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-13 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-16 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-17 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-18 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-19 | 300 | 300 | 300 | 300 | 0 |
| 2026-11-20 | 300 | 300 | 300 | 300 | 0 |

## 7. 扩展不能消除幸存者偏差（本 amendment 的核心证据）

### 7.1 K 线库的宇宙

| 项 | 值 |
| --- | ---: |
| enriched 分区总数 | 2163 |
| 干净分区数 | 2157 |
| 实际存在的污染分区 | ['2026-10-15', '2026-10-16', '2026-10-19', '2026-10-20', '2026-10-21', '2026-10-22'] |
| 全部分区 distinct symbol | 5574 |
| 干净分区 distinct symbol | 301 |
| 当前名单（as_of=2026-12-03, source=csindex） | 300 |

- 干净 K 线 − 当前名单：['601059.SH']
- 当前名单 − 干净 K 线：[]

### 7.2 r526 历史成员 vs 干净 K 线

| 项 | 值 |
| --- | ---: |
| r526 distinct symbol | 460 |
| 不在当前名单 | 160 |
| 在干净 K 线中完全无数据 | 159 |
| 连污染分区也无数据 | 9 |
| 仅出现在污染分区 | 150 |

彻底缺失的 symbol：

`000627.SZ 000671.SZ 000961.SZ 600068.SH 600297.SH 600705.SH 600837.SH 601198.SH 601989.SH`

### 7.3 R578 窗口的横截面损失（2022-05-05 → 2026-11-05）

- sessions：1093（其中全市场快照 5 个，干净 session 1088 个）
- `have_all`：min 208 / median 248.0 / max 300
- `have_clean`：min 208 / median 248.0 / max 300
- `missing_clean`：min 0 / median 52.0 / max 92
- `have_clean < 250`：637 / 1088
- `have_clean < 200`：0；`have_clean < 30`：0

| 年 | sessions | missing_clean min | median | max |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 165 | 80 | 80.0 | 92 |
| 2023 | 242 | 61 | 74.0 | 80 |
| 2024 | 242 | 37 | 52.0 | 62 |
| 2025 | 243 | 19 | 32.0 | 38 |
| 2026 | 196 | 0 | 19.0 | 20 |

逐日相邻差（1087 对）：上升 27、下降 37、持平 1023。

### 7.4 对照：扩展窗口 300/300 vs 历史中位数 248/300

- 扩展 11 个 session：全部 300/300、缺失 0（`all_sessions_fully_covered=True`）。
- R578 窗口干净 session 中位数：248.0/300；637/1088 个 session 低于 250。
- 这两组数字并列说明：扩展窗口的「完整」来自它位于最近 11 个交易日，**不是**历史横截面已经补齐。

## 8. 三项限定（明示）

**(a)** the r387 extension adds only 11 trading sessions, far below any independent OOS threshold

**(b)** the extension is applicable only to price-volume-only factors, because alt_hs300_required_fields and five_leg_required_fields both stop at 2026-11-05 and industry_history stops at 2026-10-14

**(c)** the extension does NOT remove survivorship bias: the K-line store is a current-300-plus-residual panel, not a point-in-time panel; 159 of the 460 historical r526 members have no data at all in the clean K-line store, so extending the window cannot reconstruct the missing historical cross-section

## 9. 不能推出的结论

- 不能把 r387 的 +11 交易日当作前向 OOS 证据。
- 不能据此扩展 R578 的宏观门控组合。
- 不能声明任何策略可交易或可上生产。
- 本 amendment 不重算、不改写、也不重新评价 R578 的任何收益指标。

## 10. 已知限制

- `load_pit_membership` 硬编码 r526 bundle 路径；本预检只替换模块级 `PIT_BUNDLE` 常量，函数体与校验逻辑未改动。
- 本 amendment 不修改原 `r579_window_extension_probe_2026-12-04_result` 的任何字节（sha256 `c47b4991f90b05ad2cf833fefac1195c7cfd8a53a75352cafd5b124daf8f9671`）。
- 本 amendment 不重算、不改变任何收益指标。
- 本预检不做收益计算、不做因子 IC、不做组合回测。
