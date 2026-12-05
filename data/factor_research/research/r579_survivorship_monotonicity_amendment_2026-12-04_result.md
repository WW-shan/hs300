# R579-SB2 单调性表述修正（amendment）

> 本证据为 amendment：只修正一处 negative-knowledge 措辞。
> 原 JSON、原 Markdown、原 preregistration 的任何字节均未被写入。
> 本文不重新选样、不重新回测、不晋升任何版本。

## 1. 原表述与自身指标的关系

- 原发布：`data/factor_research/research/r579_survivorship_disclosure_2026-12-04_result.json`
  SHA-256 = `318db40457e341cbb2641abf7b7ebbed1b9b65cc0ca79cba48939299633b9509`（sidecar 已校验）
- 原句（`negative_knowledge[1]`）："the missingness shrinks monotonically over time, which is the signature of survivorship bias rather than random data loss"
- 同一文件的 `metrics.missing_clean_transitions`：pairs=1087, increases=27, decreases=37, flat=1023
- 原 Markdown 是否已写「并非严格单调」：是

结论：原句断言的是**严格单调**，而同一文件记录的相邻 session 差分同时包含27 次上升与 37 次下降。原句与自身指标字段不一致。

## 2. 独立复算（本 amendment 不采信原结果数字）

- 窗口 `2022-05-05` → `2026-11-05`，1093 个 session（1088 个干净 session + 5 个全市场快照 session）。
- 干净 K 线 distinct symbol = 301；current = 300；clean − current = ['601059.SH']。
- R526：424200 行 / 1414 session / 460 symbol / 每 session [300]。
- R526 在干净 K 线中完全无数据：159。

### 2.1 年度缺失中位数（趋势）

| 年份 | session 数 | min | median | max |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 165 | 80 | 80.0 | 92 |
| 2023 | 242 | 61 | 74.0 | 80 |
| 2024 | 242 | 37 | 52.0 | 62 |
| 2025 | 243 | 19 | 32.0 | 38 |
| 2026 | 196 | 0 | 19.0 | 20 |

年度中位数序列：2022=80 → 2023=74 → 2024=52 → 2025=32 → 2026=19；单调不增 = True。

### 2.2 逐日相邻差（是否为单调序列）

| 项 | 值 |
| --- | ---: |
| 相邻对 pairs | 1087 |
| 上升 increases | 27 |
| 下降 decreases | 37 |
| 持平 flat | 1023 |

- 逐日序列摘要 SHA-256：`cb1ea559b12a478670691a65d20466b925de847f17f0c6d11821c3a80927f4e1`
- 干净 session `have`：min 208 / median 248.0 / max 300；`have<250` = 637。

## 3. 准确表述

- 年度中位数逐年下降（2022=80 → 2023=74 → 2024=52 → 2025=32 → 2026=19），这是趋势性收敛。
- 逐日相邻差并非单调：27 次上升 / 37 次下降 / 1023 次持平（共 1087 对）。
- 因此正确说法是「趋势下降」，而不是「单调下降」。

## 4. 引用与不可变声明

- 原结果 JSON：`data/factor_research/research/r579_survivorship_disclosure_2026-12-04_result.json`，SHA-256 = `318db40457e341cbb2641abf7b7ebbed1b9b65cc0ca79cba48939299633b9509`
- 原结果 Markdown：`data/factor_research/research/r579_survivorship_disclosure_2026-12-04_result.md`，SHA-256 = `aa7707764be825047c5479a249fac68b5de0622e2f4ad04ee88c7ceb59615916`
- 原 preregistration：`data/factor_research/research/r579_survivorship_disclosure_2026-12-04_preregistration.json`，SHA-256 = `808f2b1f47a265dba553055f3a07cc1ec9b2cf93e03c07d999b16112e4943997`
- R578 结果：`data/factor_research/research/r578_macro_gated_portfolio_result.json`，SHA-256 = `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`
- R578 指标（如实引用，含负值）：`excess_hs300_annual=0.12233467`, `validation_excess_hs300_annual=-0.00679441`, `excess_sharpe=0.85304684`
- **本证据为 amendment，不修改任何原结果字节。**

## 5. 已知限制

- 本 amendment 只修正一处措辞，不重算任何 R578 收益指标。
- 干净 K 线分区定义固定为排除 6 个已知污染分区（1 个非交易日 + 5 个全市场快照）。
- `601059.SH` 在干净 K 线中仅覆盖 2023-02-01…2026-09-14，不是全历史。
- 本报告不改变 R578 的结论状态，也不改变原 R579-SB 的任何数字。
