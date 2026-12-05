# R588 R577A 73 pair 样本延长复测

> research_type=`statistical_screen`；R577A 73 对 frozen set 的 recent-window replication，不是新发现。

## 结论

- 结论：`rejected`
- confirmed：0/73；rejected：73/73；data_gap macros：8；data_gap pairs：33
- partial robustness：False
- segment：2026-11-05 → 2026-12-02，新增 price sessions：19

## Macro 摘要

| macro | status | last valid | recent valid dates | covers END | macro p | macro q | 入选 pair |
| --- | --- | --- | ---: | --- | ---: | ---: | --- |
| `ah_premium_chg_1m` | data_gap | 2026-10-16 | 244 | False | 1.0 | 1.0 | — |
| `ah_premium_z` | data_gap | 2026-10-16 | 244 | False | 1.0 | 1.0 | — |
| `cpi_yoy` | tested | 2026-12-02 | 277 | True | 1.0 | 1.0 | — |
| `hs300_turnover_z` | data_gap | 2026-10-16 | 244 | False | 1.0 | 1.0 | — |
| `hsciei_mom_20d` | tested | 2026-12-02 | 277 | True | 0.59740265 | 1.0 | — |
| `hsi_mom_20d` | tested | 2026-12-02 | 277 | True | 0.29870126 | 1.0 | — |
| `hsi_rel_hs300_20d` | data_gap | 2026-11-20 | 269 | False | 1.0 | 1.0 | — |
| `m1_m2_scissors` | tested | 2026-12-02 | 277 | True | 1.0 | 1.0 | — |
| `m2_yoy` | tested | 2026-12-02 | 277 | True | 1.0 | 1.0 | — |
| `margin_safety_z` | data_gap | 2026-10-16 | 244 | False | 1.0 | 1.0 | — |
| `market_breadth_above_ma20` | tested | 2026-12-02 | 277 | True | 0.94805191 | 1.0 | — |
| `market_trend_score` | tested | 2026-12-02 | 277 | True | 0.97402591 | 1.0 | — |
| `nh_nl_diff_20d` | data_gap | 2026-10-16 | 244 | False | 1.0 | 1.0 | — |
| `nh_nl_diff_z` | data_gap | 2026-10-16 | 244 | False | 1.0 | 1.0 | — |
| `pmi` | tested | 2026-12-02 | 277 | True | 1.0 | 1.0 | — |
| `qvix_z_252` | tested | 2026-12-02 | 277 | True | 1.0 | 1.0 | — |
| `shibor_3m` | tested | 2026-12-02 | 277 | True | 1.0 | 1.0 | — |
| `shibor_tightness_z` | data_gap | 2026-10-16 | 244 | False | 1.0 | 1.0 | — |

## Confirmed pairs

扩展 recent window 下没有 pair 通过方向、block permutation、pair BH 与 macro BH 门禁。

## 边界

- R588 is a replication of the frozen R577A 73-pair set on an extended recent window, not a new discovery.
- Selection windows (train/validation) are unchanged; only the recent window END is extended.
- The primary test uses the extended recent IC series; the R577A source selection result is not re-labeled.
- Confirmed pairs: 0/73; rejected/non-admitted including data gaps: 73.
- Data-gap macros: 8; data-gap pairs: 33.
- Recent-state block permutation measures state-label association, not portfolio or Newey-West significance.
- R581 price panel still carries the documented PIT survivorship limitation.
- Membership after 2026-11-05 uses current_members.json as_of 2026-12-04; this recent-only extension is lookahead-contaminated and is not PIT.
- No active version, orders, leverage, or production enablement is produced.
