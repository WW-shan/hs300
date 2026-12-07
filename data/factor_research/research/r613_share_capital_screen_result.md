# R613 股本结构因子统计筛查

> 这是项目数据上的统计筛选，不是组合收益或交易结论。finalists 只代表可以进入后续独立轮次的候选线索。
> R613 按可行性笔记冻结的 4 个候选、5 日主口径、stable7 80/20 增量口径、PIT=max(END_DATE,NOTICE_DATE,LISTING_DATE)+1 自然日和 BH family=4 执行。

## 数据与 PIT

- 股本来源：东方财富原始 `RPT_F10_EH_EQUITY`（研究缓存，单一来源）。
- `float_shares`：`UNLIMITED_SHARES`；缺失时仅用 `LISTED_A_SHARES + B_FREE_SHARE + H_FREE_SHARE + OTHER_FREE_SHARES` 重算；不使用 `FREE_SHARES`。
- `pit_date = max(END_DATE, NOTICE_DATE, LISTING_DATE)`；`trade_date > pit_date`；`NOTICE_DATE` 缺失的记录不进入 PIT 因子。
- 同一 `(symbol, pit_date)` 保留 `change_date` 最晚的一条。

## R613-D QA

- 460 只有效历史：460/460（100.00%）
- NOTICE_DATE 覆盖（有效数值记录）：100.00%
- PIT 违规：0
- float>total：0；UNLIMITED_SHARES>total：0
- shares 表重叠（0.1% 容差）总股本一致率：99.59%

## 基线与数据完整性

- stable7：`amount_level`, `bollinger_width`, `dividend_yield_quantile`, `fund_holding_ratio_absolute`, `max_return`, `turnover_level`, `vol_of_vol`
- 基线覆盖行：380,443
- 价格 panel：338,017 行 / 1,414 个交易日 / 301 个 symbol；因子评估 panel 为 272,893 行 / 1,093 个交易日 / 301 个 symbol
- 最终结论：`rejected`

## 候选结果

| 候选 | 覆盖 | valid dates | 中位横截面 | train IC | train NW20 单侧 p | validation IC | recent IC | 增量 IC | 增量 p | BH q | stable7 相关 | 中性 train IC | 中性 validation IC | 筛选 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `sc613_dilution_20d_low` | 96.40% | 1093 | 239.0 | 0.007364 | 0.09890031 | -0.010531 | 0.006025 | -0.001006 | 0.30178816 | 0.30178816 | 0.074035 | 0.003325 | 0.014117 | reject |
| `sc613_ffr_low` | 98.78% | 1093 | 246.0 | -0.033717 | 0.99988249 | 0.006636 | -0.023472 | -0.012104 | 4.095e-05 | 0.0001638 | 0.175361 | -0.020209 | 0.006634 | reject |
| `sc613_ffr_yoy_low` | 88.58% | 1093 | 219.0 | -0.000645 | 0.5431953 | 0.003195 | 0.00867 | -0.005472 | 0.0030489 | 0.0060978 | 0.036905 | 0.001676 | -0.000916 | reject |
| `sc613_unlock_excess_20d_low` | 96.40% | 1093 | 239.0 | 0.004165 | 0.26394115 | -0.019866 | 0.008725 | -0.001969 | 0.04503925 | 0.06005233 | 0.088046 | -0.002178 | 0.005919 | reject |

## 入选、数据缺口与负知识

- finalists：无
- data gaps：无
- rejected：sc613_dilution_20d_low, sc613_ffr_low, sc613_ffr_yoy_low, sc613_unlock_excess_20d_low

## 负知识

- sc613_dilution_20d_low: validation_ic_positive, incremental_train_positive, incremental_nw_p_le_0_20, fdr_q_le_0_20
- sc613_ffr_low: train_ic_positive, incremental_train_positive
- sc613_ffr_yoy_low: train_ic_positive, incremental_train_positive
- sc613_unlock_excess_20d_low: validation_ic_positive, incremental_train_positive

## 边界

- R613 is a statistical factor screen, not a portfolio return, drawdown, Sharpe or trading conclusion.
- The statistical_screen contract upper bound is admitted_for_research/watch_only for a candidate clue; portfolio validation requires an independent round.
- Share-capital history is a research cache from Eastmoney raw RPT_F10_EH_EQUITY; float shares use UNLIMITED_SHARES or LISTED_A+B_FREE+H_FREE+OTHER_FREE components, never FREE_SHARES.
- PIT uses max(END_DATE, NOTICE_DATE, LISTING_DATE) and strict trade_date > pit_date; missing NOTICE_DATE records are excluded, not backfilled with change_date.
- R526 membership and industry are reconstructed research inputs, not provider publication vintages.
- The R613-D cache covers all 460 R526 ever-members, but R157-only historical members are out of scope.
- The 20-day event factors are nulled when a split/bonus event becomes PIT-visible inside the window; this is a conservative mechanical-share-change treatment.
- The R613-D shares-table overlap check passes at a 0.1% CNINFO rounding tolerance; residual cross-source total-share differences in the overlap are documented in qa_report.json and are not mixed into R613 factors.
- R613-D QA: symbol coverage 100.00%, notice-date coverage 100.00% on valid numeric records, PIT violations 0, float>total violations 0, unlimited>total violations 0.
- No active version, orders, paper target, leverage or production configuration is produced.

## 结论上限

- R613 是 statistical_screen；即使结果通过，也只能进入后续独立轮次，不能直接组合、下单或生产启用。
- `active_version=null`，不生成订单、纸面目标或生产配置。
