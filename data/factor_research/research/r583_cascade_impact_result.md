# R583-CASCADE — R576 前视修复的下游级联影响

> 归因研究（attribution），只读取并核对冻结结果；不重跑 R577/R577A/R578，
> 不重写既有产物，不产生收益、订单或生产结论；`active_version=null`。

## 影响面量化

| 检查项 | 实测值 |
| --- | ---: |
| R577 `source_r576_finalists` 总数 | 116 |
| R577 中 `m1_m2_scissors_chg_1m` 数量 | 0 |
| R577 `confirmed_finalists` 数量 | 0 |
| R577A `confirmed_finalists` 数量 | 73 |
| R577A 中 `m1_m2_scissors_chg_1m` 数量 | 0 |
| R578 `load_confirmed_pairs()` 当前数量 | 73 |
| R578 中 `m1_m2_scissors_chg_1m` 数量 | 0 |
| R582 修复后新增 pair 数 | 6 |

## R578 的 13 个 FACTOR_DIRECTIONS

| factor_id | direction |
| --- | --- |
| `ext_alt_hs300_cs_spread_60d` | `low` |
| `ext_alt_hs300_dividend_yield` | `high` |
| `ext_alt_hs300_fund_holding_ratio_low` | `high` |
| `ext_alt_hs300_holder_top10_share_chg_qoq` | `high` |
| `ext_alt_hs300_holder_top10_share_chg_yoy` | `high` |
| `ext_alt_hs300_idio_vol_20d_low` | `high` |
| `ext_alt_hs300_idio_vol_40d_low` | `high` |
| `ext_alt_hs300_idio_vol_60d_low` | `high` |
| `ext_alt_hs300_lhb_event_count_20d_low` | `high` |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | `high` |
| `ext_alt_hs300_short_ratio_low` | `high` |
| `ext_alt_hs300_vol_of_vol_20d_low` | `high` |
| `ext_alt_hs300_vol_of_vol_60d_low` | `high` |

R582 的 6 个新增 pair 的 factor_id 全部位于上述 13 个方向中：

- `ext_alt_hs300_cs_spread_60d`
- `ext_alt_hs300_holder_top10_share_chg_qoq`
- `ext_alt_hs300_idio_vol_20d_low`
- `ext_alt_hs300_idio_vol_40d_low`
- `ext_alt_hs300_idio_vol_60d_low`
- `ext_alt_hs300_lhb_inst_net_buy_ratio_20d`

## R578 73 对的 macro 分布

| macro_id | count |
| --- | ---: |
| `ah_premium_chg_1m` | 10 |
| `ah_premium_z` | 7 |
| `cpi_yoy` | 1 |
| `hs300_turnover_z` | 3 |
| `hsciei_mom_20d` | 7 |
| `hsi_mom_20d` | 3 |
| `hsi_rel_hs300_20d` | 1 |
| `m1_m2_scissors` | 2 |
| `m1_m2_scissors_chg_1m` | 0 |
| `m2_yoy` | 6 |
| `margin_safety_z` | 2 |
| `market_breadth_above_ma20` | 5 |
| `market_trend_score` | 6 |
| `nh_nl_diff_20d` | 2 |
| `nh_nl_diff_z` | 2 |
| `pmi` | 2 |
| `qvix_z_252` | 6 |
| `shibor_3m` | 2 |
| `shibor_tightness_z` | 6 |

`m1_m2_scissors_chg_1m` 在 R578 的 73 对中为 **0**。

## 代码依据与 79 对门禁探测

- R577 输入读取：`scripts/research_r577_macro_conditional_confirmation.py:124`，函数 `load_r576_finalists` 读取 `data/factor_research/research/r576_macro_conditional_ic_result.json` 的 `metrics.finalists`，不读取 `metrics.candidates`。
- R577A 输入读取：`scripts/research_r577a_pair_level_gate_amendment.py:155` 与 :156，从 `data/factor_research/research/r577_macro_conditional_confirmation_result.json` 读取 `metrics.confirmed_finalists + dropped`。
- R578 当前门禁：`scripts/research_r578_macro_gated_portfolio.py:190` 的 `len(pairs) != 73` 在 `:191` 抛出 `ValueError`。
- 实测：当前 `73` 对可正常加载；临时构造 `79` 对时 `raises=True`，消息为 `R577A confirmed pair count changed: 79`。
- 这是运行时 `if` + `raise ValueError` 门禁，不是 Python `assert`；它只影响假设中的 79 对物化结果，当前发布链仍是 73 对。

## 级联判定

`cascade_required = False`

- scripts/research_r577_macro_conditional_confirmation.py:124 loads R576 metrics.finalists, not metrics.candidates.
- R577 source_r576_finalists=116 and m1_m2_scissors_chg_1m count=0.
- R577A derives from data/factor_research/research/r577_macro_conditional_confirmation_result.json and has confirmed_finalists=73 with m1_m2_scissors_chg_1m count=0.
- R582 records passing_pairs_before=0 and passing_pairs_after=6, but does not rewrite R576 or any R577/R577A/R578 result bytes.
- R578 currently loads 73 pairs successfully; the hypothetical 79-pair fixture raises at scripts/research_r578_macro_gated_portfolio.py:190.
- Therefore the repair does not enter the published downstream selection chain, and no R577/R577A/R578 rerun is required.

结论：R576 修复后的 6 对只存在于 R582 amendment，不进入 R577 的 116 对、
R577A 的 73 对或 R578 的 73 对；因此**不需要级联重跑**，也**不需要**修改
R578 的 73 对硬编码门禁。若未来要研究这 6 对，应另立新的下游研究，而不是
把 R582 amendment 当作已发布 R577A 输入。

## 源结果 SHA-256（实测）

| 角色 | SHA-256 |
| --- | --- |
| R576 | `8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5` |
| R577 | `6fbc58f5096516e0b00a57be9fdb71d65172f9a6d708d05d40b3275f237681b2` |
| R577A | `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e` |
| R578 | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` |
| R582 | `89ec5e464317a7784fb47072631bb2d57971830be2abb98ac9414d509f870fff` |

## 门禁

- `source_sidecars_verified`：`True`
- `r576_finalist_count_116`：`True`
- `r577_source_count_116`：`True`
- `r577_target_macro_count_zero`：`True`
- `r577_confirmed_count_zero`：`True`
- `r577a_source_count_116`：`True`
- `r577a_confirmed_count_73`：`True`
- `r577a_target_macro_count_zero`：`True`
- `r578_factor_count_13`：`True`
- `r578_pair_factor_set_matches`：`True`
- `r578_current_pair_count_73`：`True`
- `r578_target_macro_count_zero`：`True`
- `r582_new_pair_count_6`：`True`
- `r582_new_pairs_exact`：`True`
- `r582_new_pairs_in_r578`：`True`
- `r582_passing_pairs_before_zero`：`True`
- `r582_passing_pairs_after_six`：`True`
- `r578_hypothetical_79_raises`：`True`
- `r577_reads_finalists_not_candidates`：`True`
- `r577a_reads_r577_pairs`：`True`
- `r577_source_hashes_match_r576`：`True`
- `r577a_source_hashes_match_r577`：`True`
- `r578_source_hashes_include_upstream`：`True`
- `r582_source_hashes_include_upstream`：`True`
- `r577_conclusion_rejected`：`True`
- `r577a_conclusion_admitted`：`True`
- `r578_conclusion_admitted`：`True`
- `r582_conclusion_watch_only`：`True`
- `r578_design_candidates_match`：`True`
- `r582_r578_target_count_zero`：`True`
- `source_bytes_unchanged`：`True`
- `downstream_bytes_unchanged`：`True`

## 已知局限

- 本 runner 只读取冻结 JSON/代码并做临时门禁探测；没有重跑任何统计或组合路径。
- 79 对探测是假设性 fixture，不表示 R577 重跑会真实产生 79 对。
- R582 是 amendment；是否升级 R576 版本仍由用户决策，本报告不作版本升级。
- 结论仅覆盖已发布的 R577/R577A/R578 选择链，不覆盖未来另立研究。
- 不产生 active version、订单、纸面目标或生产启用。
