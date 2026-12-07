# R625 R578 回测可复现性缺口审计

- 研究类型：`attribution`
- 生成时间：2026-12-08T02:43:18+08:00
- 结论：`diagnostic_only`
- 当前 KLINE tree：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`
- R618+ 冻结 KLINE tree：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`
- v3 timeseries tree：`735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f`

## 1. 绑定缺口盘点（Part A）

| 轮次 | research_type | 结论 | extension | membership | industry | kline/price | pairs | 绝对水平可比性 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R578 | project_formal | admitted_for_research | yes | yes | yes | no | direct | legacy_pre_rematerialization_unbound |
| R601 | diagnostic_simulation | rejected | yes | yes | yes | no | direct | legacy_pre_rematerialization_unbound |
| R618 | diagnostic_simulation | diagnostic_only | yes | yes | yes | yes | via_r577a_result | same_snapshot_5416f |
| R619 | diagnostic_simulation | diagnostic_only | yes | yes | yes | yes | via_r577a_result | same_snapshot_5416f |
| R620 | diagnostic_simulation | diagnostic_only | no | no | no | no | none | derived_from_5416f |
| R621 | diagnostic_simulation | rejected | yes | yes | yes | yes | none | same_snapshot_5416f |
| R622 | diagnostic_simulation | rejected | yes | yes | yes | yes | via_r577a_result | same_snapshot_5416f |
| R623 | diagnostic_simulation | rejected | yes | yes | yes | yes | via_r577a_result | same_snapshot_5416f |
| R624A | diagnostic_simulation | rejected | yes | yes | yes | yes | direct | same_snapshot_5416f |

- 绑定 KLINE/价格树的轮次：R618, R619, R621, R622, R623, R624A。
- 未绑定 KLINE/价格树的轮次：R578, R601, R620。
- **绝对回测水平不可跨快照比较**：R578、R601（legacy pre-rematerialization）。R618 起各轮均绑定 5416f，可在该快照内比较；R620 为 R620E 的只读派生。

## 2. 价格数据差异量化（Part B）

- 当前 `kline_daily_enriched` 树哈希：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`，与 R618+ 冻结值一致：`True`。
- R618+ 各轮 KLINE 值全部等于当前树：`True`。
- git 追踪的 kline 文件数：`0`；git 历史条目数：`0`；忽略规则：`.gitignore:46:data/**	data/kline_daily_enriched/date=2025-01-02/part.parquet`。
- **旧价格快照不可恢复**：`data/**` 不入库，git 无 `kline_daily_enriched` 历史；只能依赖遗留派生矩阵缓存，不能还原原始 kline 树字节。

### 2.1 遗留派生矩阵缓存

- 路径：`data/.backtest_matrix_cache/v7-0b6bb58093c2e67a89253e91d31234588d03f87b`；manifest：`2d41527c33ef84856de0ac296ca4efa44c7434f72c6de5aff0b73f3c6fb88158`；matrix.bin：`e9ab44c699cb0b9851c05181b26994ef5ad5f197daf15a2b97d12cd5ce86b7cf`。
- `source_generation`：`cd23fdc817db4231b8642b6044c6b143`；旧 matrix symbols：`451`；覆盖：`2022-01-05` → `2026-11-05`。
- 与旧 R578/R601 manifest 逐字段匹配的窗口：`[['R601', 'train', '2x'], ['R578', 'validation', '2x'], ['R578', 'recent', '2x'], ['R578', 'recent', '3x']]`。

### 2.2 宇宙与价格单元差异

- 旧矩阵 symbols `451` vs 当前 `451`；交集 `451`；旧独有 `0`；当前独有 `0`。
- 旧独有样例：`[]`。

| field | both valid | exact equal | mean abs diff | p99 abs diff | max abs diff |
| --- | ---: | ---: | ---: | ---: | ---: |
| open | 346023 | 0.99662161 | 0.00024793063 | 0.0 | 0.094069957733 |
| high | 346023 | 0.99662161 | 0.000250325186 | 0.0 | 0.094212532043 |
| low | 346023 | 0.99662161 | 0.000245570939 | 0.0 | 0.089936256409 |
| close | 346023 | 0.99662161 | 0.000247931459 | 0.0 | 0.090791702271 |
| volume | 527670 | 1.0 | 0.0 | 0.0 | 0.0 |
| amount | 346023 | 1.0 | 0.0 | 0.0 | 0.0 |
| raw_close | 346023 | 1.0 | 0.0 | 0.0 | 0.0 |
| raw_high | 346023 | 1.0 | 0.0 | 0.0 | 0.0 |
| raw_low | 346023 | 1.0 | 0.0 | 0.0 | 0.0 |
| turnover_rate | 346023 | 1.0 | 0.0 | 0.0 | 0.0 |

| field | return cells | diff>1e-6 | diff>1e-3 | mean abs return diff | max abs return diff |
| --- | ---: | ---: | ---: | ---: | ---: |
| open | 345219 | 0 | 0 | 1.4695e-10 | 1.7851339e-07 |
| high | 345219 | 0 | 0 | 1.3482e-10 | 1.6991031e-07 |
| low | 345219 | 0 | 0 | 1.3586e-10 | 1.8575632e-07 |
| close | 345219 | 0 | 0 | 1.4002e-10 | 1.6923674e-07 |

- 每日平均重叠 symbols：`295.7462`；平均旧独有：`0`；平均当前独有：`0`；平均 Jaccard：`1.0`。
- 结构字段一致：timestamps `True`、session_ids `True`、tradable `True`、limit_up_locked `True`、limit_down_locked `True`。
- **结论：旧/当前完整矩阵的 raw_close、volume、amount 完全一致，qfq OHLC 仅 0.34% 单元不同，且日收益差最大仅 1.7e-7 —— 原始价格内容不是 5–8pp 回测差异的主因。** 差异发生在价格/成交层的其他未绑定维度：旧 run 复用 451 列全区间矩阵缓存，而当前 train/validation run 使用 298/299 列窗口矩阵；另有 `backtest/engine.py` 代码哈希在 R578 后变化、recent 的 `session_ids` 与 `total_shares` 不同。R625 因此确认“score 一致但 curve 不同”确实发生在成交层，并指出 KLINE 内容之外的矩阵几何与代码绑定缺口。

### 2.3 分区行数审计

- R579A 冻结 inventory：`data/factor_research/research/r579_kline_integrity_partition_inventory_2026-12-04.csv`（sha256 `43bf3584e84b1ea9e9f8e5c763e7ed9fbebb1636f99be24b529592b20fd2649b`）。
- 分区数：old `2163` → current `2166`；共同 `2163`；行数/符号数相同 `2162`；变更 `[{'date': '2026-12-02', 'old_rows': 300, 'current_rows': 5574, 'old_symbols': 300, 'current_symbols': 5574}]`。
- 分区行数几乎不变说明单纯比较行数无法识别“历史成分股被当前成分股替换”；必须结合 matrix symbol union 审计。

### 2.4 R578/R601 发布 run manifest 指纹对照

| 窗口/成本 | 旧 run | 新 run | old symbols | new symbols | old rows | new rows | dataset sha equal | 同字段 | 异字段 |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| train/2x | c012b9a265 | 08ef901f0c | 451 | 298 | 326975 | 216050 | False | session_ids,timestamps | close,field:amount,field:core_score,field:raw_close,field:raw_high,field:raw_low,field:score,field:total_shares,field:turnover_rate,high,limit_down_locked,limit_up_locked,low,open,tradable,volume |
| validation/2x | cd4a278c02 | a9a2299438 | 451 | 299 | 119515 | 79235 | False | timestamps | close,field:amount,field:core_score,field:raw_close,field:raw_high,field:raw_low,field:score,field:total_shares,field:turnover_rate,high,limit_down_locked,limit_up_locked,low,open,session_ids,tradable,volume |
| recent/2x | 0eebe3f56a | 3080e5fdce | 451 | 451 | 152889 | 152889 | False | field:amount,field:core_score,field:raw_close,field:raw_high,field:raw_low,field:score,field:turnover_rate,limit_down_locked,limit_up_locked,timestamps,tradable,volume | close,field:total_shares,high,low,open,session_ids |
| recent/3x | 2a30c4cba6 | 92c3e444f9 | 451 | 451 | 152889 | 152889 | False | field:amount,field:core_score,field:raw_close,field:raw_high,field:raw_low,field:score,field:turnover_rate,limit_down_locked,limit_up_locked,timestamps,tradable,volume | close,field:total_shares,high,low,open,session_ids |

### 2.5 未绑定的 runtime 代码维度

- 当前 code_sha256：`e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`；任何代码变化：`True`；变化文件：`['backtest/engine.py']`。
- R578 发布 run 的 `backtest/engine.py` 为 `fcfee2a1…`，当前为 `3a8d4929…`；R601 train 已在代码修复后运行，代码哈希与当前一致。
- 所有 prereg 均未绑定 `runtime.code_sha256`，因此 R578 的绝对水平还叠加了回测引擎代码变化的不可复现性；R625 不能把 5–8pp 全部归因于 KLINE 内容。

## 3. 六次对照回测（Part C）

| 窗口 | 成本 | run_id | 年化收益 | 年化超额 HS300 | MDD | Sharpe | trades | obs | curve_sha256 | 旧发布年化超额 | 差 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| train | 2x | 08ef901f0c | 0.226300 | +0.231962 | -0.1508 | 1.3500 | 128 | 648 | `bef3afacbbcf208e4cb9c51bc6b4a12fa31d47605991f24f74b321e08b9a6b22` | +0.176500 | +0.055462 |
| train | 3x | 41c6ae8d91 | 0.218600 | +0.224360 | -0.1530 | 1.3100 | 128 | 648 | `eaab9d34b4fe7010a4660c54dae0b191e82fb72b88736fa5ee0384e588e6b5cb` | — | — |
| validation | 2x | a9a2299438 | 0.169300 | -0.060917 | -0.0550 | 1.4200 | 41 | 185 | `62165860de62c4d8e0798aaa5735765230fbc6e8c7993cad7c31232126e3a2cb` | -0.006794 | -0.054122 |
| validation | 3x | d1d01d5ba7 | 0.160800 | -0.069079 | -0.0562 | 1.3500 | 41 | 185 | `4c2f8b08d5032d142e34721e2ba6397869a0a8adeaa482b1aded963abbc65a5a` | — | — |
| recent | 2x | 3080e5fdce | -0.065500 | +0.025950 | -0.1850 | -0.5300 | 52 | 258 | `ac454ba214e6e38aa7f524aeabc05e0b27ba4004e5b602c32394e51b026048ad` | +0.107578 | -0.081628 |
| recent | 3x | 92c3e444f9 | -0.071300 | +0.020092 | -0.1876 | -0.5800 | 52 | 258 | `2b698355a31a4dbd46aa18dcb64cd8c6cf660472debbaa8aac6112f801d3eb37` | +0.100464 | -0.080372 |

## 4. 影响范围判定

| 轮次 | 结论 | gate 类型 | 绝对水平 gate | R625 判定 |
| --- | --- | --- | --- | --- |
| R578 | admitted_for_research | absolute_level | True | needs_revalidation |
| R601 | rejected | absolute_level_selection | True | needs_revalidation |
| R618 | diagnostic_only | relative_delta_and_completeness | False | unaffected_same_snapshot |
| R619 | diagnostic_only | relative_delta_plus_snapshot_comparability | False | unaffected_same_snapshot |
| R620 | diagnostic_only | derived_read_only | False | unaffected_diagnostic |
| R621 | rejected | relative_delta_plus_beta_significance | False | unaffected_same_snapshot |
| R622 | rejected | relative_non_inferiority | False | unaffected_same_snapshot |
| R623 | rejected | relative_eight_gate | False | unaffected_same_snapshot |
| R624A | rejected | relative_eight_gate_baseline_derived_floors | False | unaffected_same_snapshot |

- 不受影响：R618, R619, R620, R621, R622, R623, R624A（同快照相对/完整性 gate）。
- 需重验：R578, R601（绝对水平/绝对阈值 gate）。
- 条件：不受影响仅指这些轮次在其已绑定的 KLINE 5416f 快照上可复现，且其判定相对自身 baseline/同一快照；任何未来再次重物化或切换到其他 KLINE 快照，都需要重新执行并重新预注册。

## 5. 建议（result.metrics.recommendations）

1. 未来所有组合回测 runner（project_formal、diagnostic_simulation、attribution 中实际产生组合收益者）的 preregistration.input_hashes 必须绑定 KLINE/价格树哈希；在 ResearchPreregistration 校验器中增加 fail-closed gate，缺少 kline_daily_enriched（或等价 price tree）不得冻结。
2. KLINE 绑定应使用窗口化树哈希（覆盖 load_start..end 的分区），并同时记录完整树哈希、data_generation、price_basis 与每分区 parquet 摘要；只绑定会随每日同步增长的整树哈希会把未来新分区误判为历史输入变更。
3. 建立统一的“快照基准”声明：round → snapshot_id / kline_tree_sha256 / data_generation / pit_end / universe_policy；已发布轮次不改字节，只新增 registry/attachment 或在后续报告中引用统一声明。
4. R618-R624A 的 rejected/diagnostic 判定可以保留为同快照相对结论；任何引用其绝对收益、绝对超额或绝对阈值的文字必须同时标注 5416f 快照，且不得与 R578/R601 旧发布值直接相减比较。
5. R578/R601 的绝对水平与依赖绝对阈值的 admission/rejection 结论视为不可复现的历史结论；如需继续引用，必须以当前快照重新预注册并重跑（R625 不改变其历史字节或状态）。
6. 保留旧派生矩阵缓存（data/.backtest_matrix_cache 中 source_generation=cd23fdc8… 的 451-symbol cache）作为只读证据快照，并复制到不可变证据目录加 hash sidecar；但明确它不是原始 kline 字节，不能替代原始数据的归档。
7. 未来 enriched KLINE 重新物化必须视为新数据快照：写入新的 data_generation、保留旧快照可读副本、禁止原地覆盖历史分区；否则任何历史回测都只能提供相对结论，不能提供可复现的绝对水平。
8. 每条新发布 result 应增加 snapshot_baseline 字段（kline_tree_sha256_window、kline_tree_sha256_full、data_generation、price_basis、universe_policy、pit_end），并在 Markdown 结论页固定展示。
9. preregistration 还应绑定 backtest runtime 的 code_sha256（至少 backtest/engine.py、backtest/strategy.py、backtest/matrix.py、strategy/engine.py、strategy/scoring.py）与 prepared matrix 指纹（symbols/dates/字段摘要）；仅绑定数据树无法防止矩阵缓存几何或引擎行为变化。
10. 任何 matrix cache、列 universe 或 prepared matrix 形状变化都必须使回测结果进入新的 snapshot baseline；旧 run 的 451 列全区间矩阵与当前窗口矩阵的差异应作为独立披露项，而不是只看 KLINE 文件树哈希。

## 6. 边界

- R625 是 attribution 审计，只做诊断性归因；不是 project_formal、策略准入、交易建议或前向 OOS 证据。
- 旧原始 kline 价格树字节不在 git（data/** 被忽略），无法从 git 恢复；R625 只能读取遗留的派生矩阵缓存，该缓存不是原始数据归档且可能被清缓存操作删除。
- 六个对照回测在当前离线快照（KLINE 5416f）上运行，用于量化当前重跑与 R578/R601 发布值之间的差异；不是对旧原始 kline 树的重建或逐字节复现。
- R625 的价格内容对比显示：旧/当前完整矩阵的 raw_close/volume/amount 全等、qfq 日收益差最大约 1.7e-7；5–8pp 的曲线差异主要来自矩阵列几何、session_ids/total_shares 与未绑定的 backtest engine 代码等成交层因素，不能单独归因于原始 KLINE 数值内容。
- R618 起的轮次虽然 KLINE 树一致，但其历史价格宇宙仍是当前 300 只成分股回溯投影，存在幸存者偏差；因此其绝对水平也只在同一快照内可比。
- R578 的非 2x variant comparison 字段复用了 2x comparison 对象（R578 展示层缺陷）；R625 对 old-vs-current 的 3x 对照只使用 stats/trade_count 等可区分字段。
- R620/R620E 的数值来自已冻结 R620A/R620D 回测清单，未在 R625 中重跑。
- R625 不修改任何已发布字节、不生成 active version、订单、纸面目标、生产启用、前向采集、同步、定时任务或网络抓取。
- R625 不评价 73 对因子/宏观条件本身的统计显著性，也不评价 R618-R624A 相对结论的经济含义；只审计可复现性与绑定缺口。

## 7. 负知识

- R578 与 R601 preregistration 未绑定 KLINE/价格树，因此其发布绝对回测水平不可跨快照复现。
- R578 发布 validation 年化超额 -0.67944% 与 recent 10.75778%，在当前 5416f 快照上变为约 -6.09168% 与 2.59495%；R601 train 17.65005% 变为 23.19623%。
- 当前 kline_daily_enriched tree 与 R618/R619/R621/R622/R623/R624A preregistration 冻结值 5416f... 一致，说明这些轮次的同快照内部比较仍可复现。
- 旧价格原始字节不可从 git 恢复；遗留派生矩阵缓存可重建旧 run 的 451 列完整矩阵，且与旧 manifest 逐字段匹配。
- 旧/当前完整矩阵的原始价格字段与日收益几乎完全一致（qfq 日收益差最大约 1.7e-7），因此 5–8pp 回测差异不是原始价格修订造成，而是价格/成交层的矩阵列几何、session_ids/total_shares 与未绑定 engine 代码等维度变化造成。
- R578/R601 的绝对水平 gates 与 R618-R624A 的相对/同快照 gates 必须分开解读；前者需重验，后者不需因旧 R578 水平漂移而重验。

## 8. 复现

```bash
backend/.venv/bin/python scripts/research_r625_backtest_reproducibility_audit.py --preflight
backend/.venv/bin/python scripts/research_r625_backtest_reproducibility_audit.py
```
