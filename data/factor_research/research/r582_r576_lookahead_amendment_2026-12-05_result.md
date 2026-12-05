# R582 — R576 月度差分前视缺陷正式修订证据

> 归因研究（attribution），只固化冻结结果的缺陷事实和修复后复算结果；
> 不重写 R576/R578，不升级版本，不产生组合收益、订单或生产结论。

## conditioner 对照

| 项目 | R576 原始（缺陷口径） | R582 修复后复算 |
| --- | ---: | ---: |
| threshold | 0.2 | -0.3 |
| macro_p | 0.68831165 | 0.012987 |
| macro_q | 0.84474612 | 0.02191556 |
| passing pairs | 0 | 6 |
| best candidate | `ext_alt_hs300_lhb_event_count_20d_low` | `ext_alt_hs300_idio_vol_60d_low` |
| best pair p | 0.05294705 | 0.000999 |

- 原始值直接读取冻结的 R576 result JSON，并把该 JSON 的实测 SHA-256 写入本研究的 `source_result_hashes`。
- 修复后值来自导入 R581-LA runner 的 `measure()` 重建；缺陷口径 macro_p 先自校验为 `0.68831165`，再切换到正确序列。

## 修复后 6 个通过 pair

- `ext_alt_hs300_cs_spread_60d`
- `ext_alt_hs300_holder_top10_share_chg_qoq`
- `ext_alt_hs300_idio_vol_20d_low`
- `ext_alt_hs300_idio_vol_40d_low`
- `ext_alt_hs300_idio_vol_60d_low`
- `ext_alt_hs300_lhb_inst_net_buy_ratio_20d`

- `passing_pairs_before=0`
- `passing_pairs_after=6`

## 结论边界

R576 顶层 conclusion 的 admitted_for_research 状态由本 amendment 记录， conditioner 级通过集合发生变化；是否升级 R576 版本由用户决策

R576 的顶层 `admitted_for_research` 原文仍按其冻结字节存在；R582 只记录 conditioner 级通过集合发生变化。是否升级 R576 版本由用户决策，本 runner 不作升级、降级或替代决定。

## Regtime 参考

- 来源：`R581-LA`
- rank：32 → 27
- tier：`inverse_direction` → `watch_conditioner`
- 修复前后样本数一致：`True`

## R578 核对

- R578 result SHA-256：`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`
- 与任务指定值一致：`True`
- confirmed pairs：73
- 含 `m1_m2_scissors_chg_1m` 的 pair：0
- R578 保持 `admitted_for_research`；本修订不宣称 R578 被推翻、失效或不可用。

## 门禁

- `r576_source_sidecar_verified`：`True`
- `r581_la_source_sidecar_verified`：`True`
- `r577a_source_sidecar_verified`：`True`
- `r578_source_sidecar_and_expected_sha256_verified`：`True`
- `defective_series_reproduced_exactly`：`True`
- `defective_macro_p_reproduced`：`True`
- `repaired_summary_reproduced`：`True`
- `passing_pairs_before_zero`：`True`
- `passing_pairs_after_six`：`True`
- `regime_flip_reproduced`：`True`
- `r578_sha256_matches_expected`：`True`
- `r578_confirmed_pair_count_73`：`True`
- `r578_target_conditioner_rows_zero`：`True`
- `source_bytes_unchanged`：`True`

## 已知边界

- 本 runner 不重建 ext_data v4，不重跑并覆盖 R576，不修改任何既有产物字节。
- 修复后数值是对 conditioner 输入的只读重建与 R576 统计函数复算，不是新的组合回测。
- 只审计 `m1_m2_scissors_chg_1m`；其他 ext 字段不在本次修订范围。
- R578 的核对只证明 73 个冻结 confirmed pair 中该 conditioner 计数为零，不扩展为新的组合结论。
