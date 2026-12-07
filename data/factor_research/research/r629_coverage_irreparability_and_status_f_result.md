# R629（round F）历史成分价格覆盖缺口的不可修复性论证与项目准入状态总结

- 结论：`data_gap`
- 生成时间：2026-12-08T04:51:48+08:00
- Research type：`attribution`（纯历史只读；零回测、零前向采集、零网络）

## 结论摘要

- **事实复核**：train（prepared load 2022-01-05..2024-12-31）PIT 412 只，prepared matrix 298 只，PIT-only 138；validation（2024-09-03..2025-10-13）PIT 325 只，matrix 299 只，PIT-only 54。
- **覆盖复核**：train member-day 覆盖 165,536/217,500 = 76.11%；validation 69,280/79,500 = 87.14%；score 覆盖与价格覆盖完全相同，缺口完全来自价格行缺失。
- **原始字节不存在**：138 只中 3 只（600705.SH/600837.SH/601989.SH）原始全历史无 kline；135 只的原始首日期全部是 2026-10-16，2026-10-16 之前零行。
- **不可修复性**：kline_daily 与 kline_daily_enriched 的 symbol-date 覆盖逐日完全一致；enriched 重建、复权、分区归一化只能变换已有字节，无法补回 2022-2024 从未存在的原始价格。R579/R580 只审计/计划，R600/R609 只修 ext_data 宏观字段且 R609 gate 失败。
- **偏差方向**：train 138/138、validation 54/54 缺失成员全部是非当前名单的历史成分（已退出指数）；R579 年度中位缺失 80/74/52/32/19 呈当前名单收敛。幸存者偏差方向使当前绝对超额系统性偏乐观；观测绝对超额应视为真实完整 PIT 的上界，真实情况很可能更差。
- **项目状态**：R578 历史 admission 不可复现（R626D 3/14 gates 失败）；static 替代也不行（R627A 2/14 gates 失败）；R618-R624A 系列均 rejected 或 diagnostic_only；当前快照无任何可准入组合。
- **R628 补充**：matrix universe 严格 PIT 重建 6 个 2x run 与 R627A 逐值一致（Δ=0）；kline 高缺失 Q1 static/conditional +5.98%/+3.42%，低缺失 Q2-Q3 -26.94%/-25.41%，缺失不是 validation 失败原因（方向相反），但数据层 survivorship 仍限制绝对水平。

## 一、事实复核：PIT vs 价格 vs score

| 窗口 | sessions | PIT symbols | matrix symbols | intersection | PIT-only | matrix-only | net gap | PIT member-days | price member-days | score member-days | 覆盖率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 1169 | 440 | 451 | 437 | 3 | 14 | +11 | 350700 | 288716 | 288716 | 82.3256% |
| train | 725 | 412 | 298 | 274 | 138 | 24 | -114 | 217500 | 165536 | 165536 | 76.1085% |
| validation | 265 | 325 | 299 | 271 | 54 | 28 | -26 | 79500 | 69280 | 69280 | 87.1447% |
| recent | 338 | 332 | 451 | 331 | 1 | 120 | +119 | 101400 | 95290 | 95290 | 93.9744% |

- train 76.11% = 165,536 / 217,500；validation 87.14% = 69,280 / 79,500。full 与 recent 的覆盖率分别为 82.33% 与 93.97%。
- train PIT 历史成分 139 只，其中缺失 138 只、clean 历史成分 1 只（即 601059.SH）；validation PIT 历史成分 55 只，其中缺失 54 只、clean 历史成分 1 只。这与 R580 的 160 个历史成分 / 159 个缺 clean kline / 1 个 clean（601059.SH）一致。

## 二、分区级证据

### 2.1 R580 冻结的六个污染分区

| date | classification | raw rows | enriched rows | raw unique symbols | train missing present (raw) | train missing present (enriched) | R580 PIT members | R580 in index calendar |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 2026-10-15 | non_trading_day | 1 | 1 | 1 | 0 | 0 | 0 | False |
| 2026-10-16 | full_market_snapshot | 5570 | 5570 | 5570 | 135 | 135 | 300 | True |
| 2026-10-19 | full_market_snapshot | 5563 | 5563 | 5563 | 134 | 134 | 300 | True |
| 2026-10-20 | full_market_snapshot | 5567 | 5567 | 5567 | 135 | 135 | 300 | True |
| 2026-10-21 | full_market_snapshot | 5566 | 5566 | 5566 | 135 | 135 | 300 | True |
| 2026-10-22 | full_market_snapshot | 5567 | 5567 | 5567 | 135 | 135 | 300 | True |

### 2.2 当前数据中的全市场快照分区（含 R580 之后的 2026-12）

| date | raw rows | raw unique symbols | train missing present | in R580 list |
| --- | ---: | ---: | ---: | --- |
| 2026-10-16 | 5570 | 5570 | 135 | True |
| 2026-10-19 | 5563 | 5563 | 134 | True |
| 2026-10-20 | 5567 | 5567 | 135 | True |
| 2026-10-21 | 5566 | 5566 | 135 | True |
| 2026-10-22 | 5567 | 5567 | 135 | True |
| 2026-12-02 | 5574 | 5574 | 135 | False |
| 2026-12-03 | 5575 | 5575 | 134 | False |
| 2026-12-04 | 5577 | 5577 | 135 | False |
| 2026-12-07 | 450 | 450 | 135 | False |

- 正常分区（排除 6 个 R580 污染分区与当前全市场快照）共 2156 个，行数 min/median/max = 228/286/301。
- 当前 kline_daily/enriched 总分区 2166 个，总行数 643349；两者逐日行数完全一致。

### 2.3 135 只的原始 kline 首日期分布

| first date | count |
| --- | ---: |
| 2026-10-16 | 135 |
| never | 3 |

- `no_kline_anywhere` = 600705.SH, 600837.SH, 601989.SH（3 只，退市）。
- category counts = {"no_kline_anywhere": 3, "only_snapshot_partitions_since_2026_10_16": 135}。
- 完整 138 只明细见附件 `r629_f_missing_symbols.csv`；逐日 train/validation/recent 覆盖见 `r629_f_daily_coverage_train.csv` / `r629_f_daily_coverage_validation.csv` / `r629_f_daily_coverage_recent.csv`；分区明细见 `r629_f_contaminated_partitions.csv`。

## 三、不可修复性论证

### 3.1 逻辑链

1. `kline_daily_enriched` 的价格行只能由 `kline_daily` 原始行 + adj_factor 派生；本 runner 实测两者当前均为 643349 个 symbol-date 行，且逐日行数完全一致。
2. train 窗口 138 个 PIT-only 成员在原始 `kline_daily` 中 0 行，在 `kline_daily_enriched` 中也 0 行；score 覆盖等于价格覆盖，说明不是因子计算或 enriched 管道丢失。
3. 135/138 的原始 kline 最早日期为 2026-10-16；3/138 原始与 enriched 全历史均无行；所有 135 只的原始行只落在全市场快照分区，2026-10-16 之前零行。
4. 因此，本地任何 enriched 重建、复权应用、分区归一化都只能变换已有字节，不能创造 2022-2024 从未存在的原始价格行；这是**信息论意义上的不可修复**，不是调参或重算问题。
5. 唯一修复路径是外部历史回补或替代数据源；在“禁止外部数据采集”的当前约束下不可执行。

### 3.2 历史轮次修复路径与结论

| 轮次 | 做了什么 | 结论 | 为什么不能解决本缺口 |
| --- | --- | --- | --- |
| R579 | 审计 2163 个 kline 分区（6 个污染分区）；对 160 个历史成分逐一检查 clean kline 与 adj factor；披露缺失随年份的分布。 | data_gap | R579 只审计和量化缺口，没有写入任何历史价格行。其负面知识明确：缺失不是上游完全不可用（Sina price payload 与 hfq-factor payload 仍服务退市名称），而是本地从未采集；任何补数都需要外部采集。 |
| R580 | 把 160 个历史成分的恢复工作量量化为 membership symbol-days 与计划行数，并检查 provider 的静态 gate；没有执行实际采集。 | data_gap | R580 是恢复计划而非数据；它同时发现 AkShare provider 的 adj_factor 与 share history 仍按当前 HS300 membership 过滤（provider.py:908/1041），因此即使外部取价，现有 provider 也无法直接生成历史成分的完整复权序列。 |
| R600 | 重建 alt_hs300_v5 扩展数据：2162 个分区、112 列、459 行/分区；校验 cutoff 前后一致性与尾部字段。 | partial_blocked | R600 的目标是 ext_data 宏观/情绪字段，不是 kline_daily 价格。v5 即使成功也不会为任何股票创建历史 OHLCV 行；而且 AH premium 等字段仍为 blocked。 |
| R609 | 用修复后的 H 历史重建 R194 AH premium scan，并设置 2026-08-31 的精确连续性 gate；不通过则不生成 v6。 | blocked | R609 只针对 AH premium 宏观字段，且自身 continuity gate 失败（83 个实际 pair vs 91 个要求；median 差 0.0286），v6 未生成、v5 保留。它与 kline 历史价格无关，不能补回任何价格行。 |

- 逻辑闭包：在禁止外部数据采集的约束下，本地任何重算、enriched 重建、复权应用或分区归一化都只会变换已有字节，不可能创造 2022-2024 从未存在的原始价格行。因此 135 只（另 3 只无任何 kline）的历史价格缺口在本地不可修复；唯一修复路径是外部历史回补或替代数据源。

## 四、偏差方向与保守上界

| 窗口 | PIT member-days | missing member-days | missing member-day share | PIT symbols | missing symbols | missing symbol share | 缺失全部为历史成分 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| train | 217500 | 51964 | 23.8915% | 412 | 138 | 33.4951% | True |
| validation | 79500 | 10220 | 12.8553% | 325 | 54 | 16.6154% | True |

- 年度中位缺失（R579 窗口）：2022=80, 2023=74, 2024=52, 2025=32, 2026=19；R579 参考为 80/74/52/32/19。
- 方向：`observed_absolute_excess_is_optimistic_upper_bound`。138/138（train）与 54/54（validation）缺失 PIT 成员全部是非当前名单的历史成分（已退出指数）；R579 的年度中位缺失数从 2022 年 80 降至 2026 年 19，呈当前名单覆盖随时间收敛的结构性幸存者特征。在退出成分通常表现更差的已知方向下，当前样本的绝对超额水平系统性偏乐观：观测到的绝对超额应视为真实完整 PIT 样本的上界，而不是下界。缺失价格不可得，故幅度不可点识别；R628 5 日 proxy 的组间均值差仅 +0.31pp/+0.22pp（t=0.72/0.33），也不足以识别幅度。方向性上界足以否定把当前正超额当作准入证据的做法。

**R628 5 日 proxy（2026-10-16..2026-10-22；缺失组 vs 存在组 cum5）**

| 窗口 | missing symbols (with proxy) | present symbols (with proxy) | missing mean cum5 | present mean cum5 | missing − present | Welch t |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 138 (135) | 274 (273) | -1.7761% | -2.0836% | +0.31% | 0.72 |
| validation | 54 (52) | 271 (270) | -1.7852% | -2.0044% | +0.22% | 0.33 |

- R628 5 日 proxy：train 缺失组减存在组累计收益均值差 +0.31pp（Welch t=0.72），validation +0.22pp（t=0.33），均不显著。5 个 session 的 proxy 无法识别完整历史偏差的方向或幅度；方向判断来自结构性幸存者选择（缺失成员全部是后续退出指数的历史成分），不是来自该 proxy 的点估计。
- R628 高/低缺失对照：高缺失 Q1 static/conditional +5.98%/+3.42%，低缺失 Q2-Q3 static/conditional -26.94%/-25.41%；若缺失是失败原因，方向应相反。因此缺失不是 validation gate 失败的解释，但仍限制绝对水平的可复现性。

**等权线性敏感性（不是统计估计，只是保守解释边界）**

| 假定缺失名称年化跑输 | train 影响 (pp) | validation 影响 (pp) |
| ---: | ---: | ---: |
| 5% | 1.19 | 0.64 |
| 10% | 2.39 | 1.29 |
| 20% | 4.78 | 2.57 |

- R578 conditional 的 validation 已为 -6.09%，static 的 validation 为 -17.36%；在幸存者偏差使观测值偏乐观的结构性前提下，真实完整 PIT 的 validation 更可能更差，因此 R578/static 的 rejected 判定不仅稳健，而且真实情况可能更糟。

## 五、R618-R628 项目准入状态总结

| 轮次 | 类型 | 结论 | 关键结论 |
| --- | --- | --- | --- |
| R618 | diagnostic_simulation | diagnostic_only | leave-one-macro ablation：20 个变体、72 个 run，无 BH admission；shibor_tightness_z 是最大单 macro 影响（train Δ -6.76pp），但无更优组合。 |
| R619 | diagnostic_simulation | diagnostic_only | leave-one-factor + 子区间归因：62 个 run，无 BH admission；无完全冗余因子；移除 vol_of_vol_60d_low 仅 train +0.88pp，但 validation -4.75pp / recent -1.04pp，未构成改进。 |
| R620 | diagnostic_simulation | diagnostic_only | T53B final diagnostic：保持 diagnostic_only；不改变 R620A 的 rejected 结论。 |
| R620A | attribution | rejected | regime conditional attribution：continuous_subperiod_return_sanity 失败，结论 rejected。 |
| R620E | diagnostic_simulation | diagnostic_only | R620A 的 derived diagnostic：不晋升 R620A，保持 diagnostic_only。 |
| R621 | diagnostic_simulation | rejected | gating threshold grid：0.5/2 阈值未被超越；无候选通过 8 条冻结 gate，结论 rejected。 |
| R621A | diagnostic_simulation | rejected | 修订后的 gating threshold grid：与 R621 同方向，结论 rejected。 |
| R622 | diagnostic_simulation | rejected | redundant macro pruning：non-inferiority 的 three_window_nw20_p_all_gt_0_20 失败，结论 rejected。 |
| R623 | diagnostic_simulation | rejected | factor aggregation form：二值等权未被 4 种连续加权形式超越，结论 rejected。 |
| R624A | diagnostic_simulation | rejected | stop/exit grid：-12% stop / no trailing 未被超越，结论 rejected。 |
| R625 | attribution | diagnostic_only | backtest reproducibility audit：R578/R601 绝对水平未绑定 kline/价格树，跨快照不可复现；同快照 R618-R624A 可复现；原始价格修订不是 5-8pp 漂移来源（qfq 日收益差约 1.7e-7）。 |
| R626A | diagnostic_simulation | rejected | R578 当前快照 14-gate 重验：3 条失败（validation noise floor、full/recent beats static）。 |
| R626D | diagnostic_simulation | rejected | R578 当前快照重验（最终）：full +11.59% vs static +13.53%（-1.94pp）、recent +2.59% vs +5.90%（-3.31pp）、validation -6.09% < -2%；3/14 gates 失败，rejected。 |
| R627A | diagnostic_simulation | rejected | static_equal 提为 primary：validation -17.36% vs conditional -6.09%（spread -11.26pp），且低于 -2% floor 15.36pp；2 条 gate 失败，rejected。 |
| R628 | attribution | diagnostic_only | 两份 R628：(1) matrix universe 审计：train 412 vs 298（PIT-only 138）、validation 325 vs 299（PIT-only 54），strict PIT 重建 6 个 2x run 与 R627A 逐值一致（Δ=0），matrix 不是失败原因；(2) kline 覆盖审计：train/validation member-day 覆盖 76.11%/87.14%，高缺失 Q1 static/conditional +5.98%/+3.42% vs 低缺失 Q2-Q3 -26.94%/-25.41%，缺失不是 validation 失败原因（方向相反），但数据层 survivorship 仍限制绝对水平。 |

### 5.1 失败尝试

- R626B：attempt_1_failed_before_result_publication；KeyError: 'full'
- R626C：attempt_1_failed_before_result_publication；KeyError: 'full'
- R627：attempt_1_failed_before_result_publication；ValidationError: 2 validation errors for ResearchResultEnvelope
negative_knowledge.0
  Input should be a valid string [type=string_type, input_value={'gate': 'validation_beat...gap': 'FAIL by -0.1126'}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.13/v/string_type
negative_knowledge.1
  Input should be a valid string [type=string_type, input_value={'gate': 'validation_exce...gap': 'FAIL by -0.1536'}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.13/v/string_type

### 5.2 当前诚实状态

- 当前快照可准入组合：**0 个**。
- R578 原始结论 `admitted_for_research`；当前快照可复现：**False**；失败 gate：full_beats_static_control, recent_beats_static_control, validation_excess_noise_floor。
- static_equal 替代可准入：**False**；失败 gate：validation_beats_conditional_control, validation_excess_noise_floor。
- 根因：当前快照没有任何可准入组合。R578 的历史 admitted_for_research 不能复现；R626D 的 conditional 3/14 gates 失败；R627A 的 static 替代 2/14 gates 失败；R618-R624A 的 macro/factor/aggregation/stop 系列均 rejected 或 diagnostic_only。根因同时包含数据层 survivorship 与策略本身的 validation 弱势；且幸存者偏差方向表明真实完整 PIT 结果可能更差。

## 六、未来重开条件

| # | 条件 | 可验证完成标准 | 允许声明范围 |
| ---: | --- | --- | --- |
| 1 | 补齐 r526 全部 460 只 ever-member 的 2018-01-02..2026-11-05 完整日线历史与复权因子，并重新生成 enriched 树。 | data/kline_daily 对 460 只 ever-member 在 2018-01-02..2026-11-05 每个交易日（或停牌日）均有可核验分区/行；逐 symbol 交易日覆盖率 >= 99.5%（停牌按交易所状态显式记录）。；train 窗口逐日 PIT 覆盖率 >= 95%（按 PIT member-day 计），validation/recent 窗口逐日 PIT 覆盖率 >= 95%；任何低于 95% 的 session 必须列出原因并 fail-closed。；每只 ever-member 的 adj_factor 覆盖其全部 price rows 且无 null；复权因子连续性审计通过。；重新生成 kline_daily_enriched 后，raw/enriched 的 symbol-date 集合逐日完全一致；新的 full tree sha256 与 manifest 写入 prereg。；使用新数据重跑 R626D 的 14 gates 与 R627A 的 static 替代 gates；validation、full、recent 全部按原阈值重验并发布，不调整 gate。；发布 R625 风格 reproducer：raw/enriched kline tree、membership/industry tree、runtime per-file sha256、matrix generation 全部绑定；重放 metrics/stats/curve 差异 <= 1e-9。 | 可在补齐并通过重验后恢复历史 PIT 绝对收益与准入声明。 |
| 2 | 若无法补齐历史，改为只含当前 300 成分的短窗口研究，并明确放弃历史 PIT 声明。 | prereg 显式声明 universe_policy=current_constituents、historical_pit_claim=false、survivorship_bias=acknowledged。；研究窗口起点 >= 2025-10-14（当前名单覆盖接近完整的时期），且所有收益/风险指标只在该窗口内计算。；至少 6 个月 forward OOS（或 120 个交易日）shadow/paper 证据，且 forward 数据不用于调参；报告明确标注不是历史 PIT。；不再引用 R578 的历史 admission 作为当前证据；R626D/R627A 的历史 gate 只作为背景负知识。；发布数据清单：current_members 版本、kline_daily/kline_daily_enriched tree、窗口起止、样本数、缺失率 <= 0.5%。 | 只允许当前成分短窗口结论；禁止任何历史 PIT、全样本或跨期外推声明。 |
| 3 | 获得分钟级/盘口/逐笔/分析师等新数据源，且具备 PIT 可用时间与完整覆盖。 | 新数据源 manifest 包含 vendor、字段、频率、覆盖窗口、每品种覆盖率、available_at 时间戳；分钟/盘口/逐笔交易日覆盖率 >= 95%，分析师数据按发布时点逐条记录。；available_at 全部早于对应决策时点；lookahead audit 通过；无未来函数。；独立 feasibility probe 发布：数据质量、缺失率、延迟分布、存储大小、可重放性；不得声称可交易收益。；在冻结的 short-window protocol 上完成 >= 120 个交易日 forward OOS；不使用历史 PIT 价格缺口补偿。 | 只允许新数据源上的可行性/前瞻性研究；不得回填或替代历史日线 PIT 声明。 |
| 4 | 任何未来候选必须先通过快照可复现性门禁，才允许讨论准入。 | prereg 绑定 kline_daily/kline_daily_enriched 完整树与窗口树、membership/industry/v3 tree、runtime per-file sha256、matrix generation 与 prepared matrix 全字段指纹。；ResearchPreregistration/freeze 路径必须有 fail-closed 负向单测：缺少任一绑定字段、tree hash 为空、matrix fingerprint 为空或 runtime code_sha256 为空时拒绝冻结；不得只靠文档约定。；在至少两个独立物化快照上重放候选，metrics/stats/curve 的差异 <= 1e-9；否则标记 snapshot_unreproducible。；所有 formal evidence 使用 run_with_evidence + require_formal_evidence，persistence=saved、lookahead=passed、execution_timing=passed。 | 通过后只允许作为可复现候选进入复核，不等于 active/订单/生产启用。 |
| 5 | 在干净数据或当前成分短窗口上，重新预注册一个不依赖 R578 参数选择的新候选，并先通过 validation。 | 预注册的候选不得使用 validation 调参；train 选参、validation 确认、recent 只披露。；validation 年化超额 >= -2% 且 validation beats control；full/recent 不出现显著反向；3x/5x 成本压力不崩。；max exposure <= 100%，无杠杆；formal evidence 全部通过；发布 bootstrap/Pareto/paths 图。；若 validation 失败，fail-closed 记录 negative knowledge，不得改阈值重试同一 family。 | 只允许进入研究复核；正式晋升仍需前瞻 OOS。 |

## 七、已知限制与负面知识

**Known limits**

- r526 membership 与 industry history 是重建 proxy，不是严格发布时点 vintage。
- 缺失的 2022-2024 价格在本地不可观测，偏差幅度不可点识别；只能给出覆盖暴露与方向性上界。
- 2026-10-16..2026-10-22 的五个全市场快照只能作为 5 日 proxy，不能替代 2022-2024 历史反事实。
- R629 不运行任何回测，不重新估计收益、回撤或 Sharpe；所有收益数字均引用 R578/R626D/R627A 已发布结果。
- R600/R609 是外部数据修复记录，不是 kline 价格修复；R629 不重新执行、不联网。
- 当前本地数据在 2026-12-02..2026-12-04 与 2026-12-07 另有全市场快照分区，超出 R580 冻结的六个污染分区清单；本报告单独披露，不将其视为历史价格。
- R578/R601 绝对水平跨快照不可复现，R629 不把 R578 历史 admission 当作当前快照 admission。

**Negative knowledge**

- train 138/412 PIT symbols 在 2022-01-05..2024-12-31 原始 kline_daily 与 kline_daily_enriched 均为 0 行；不是 enriched 管道丢失。
- 135/138 的原始 kline 首日期全部为 2026-10-16；3/138（600705.SH、600837.SH、601989.SH）原始与 enriched 全历史均无行（退市）。
- 135 只的全部原始行只出现在全市场快照分区（R580 冻结的 2026-10-16..22 五个分区，以及当前数据中 2026-12-02..04/12-07 的后续快照）；不存在任何 2022-2024 或正常交易分区行。
- kline_daily 与 kline_daily_enriched 的 symbol-date 覆盖逐日完全一致，score 覆盖等于价格覆盖；本地管道没有丢失可修复的行。
- 本地 enriched 重建、复权应用、分区归一化只能变换已有字节，不能创造不存在的 2022-2024 原始价格；R579/R580 只做审计/计划，R600/R609 只修复 ext_data 宏观字段且 R609 自身 gate 失败。
- train 138/138 与 validation 54/54 缺失成员全部是非当前名单的历史成分（已退出指数）；幸存者偏差方向使当前绝对超额偏乐观，真实完整 PIT 表现很可能更差。
- R628 strict PIT 重建的 6 个 2x run 与 R627A 完全一致；matrix universe 不是 validation gate 失败的解释。
- R578 历史 admission 不可在当前快照复现；R626D 3/14 gates 失败，R627A static 2/14 gates 失败；当前快照无可准入组合。

## 八、Gate

| check | pass |
| --- | --- |
| fact_reverification_complete | True |
| partition_evidence_complete | True |
| irreparability_argument_has_prior_round_refs | True |
| bias_direction_explicit | True |
| status_summary_covers_r618_r628 | True |
| reopen_conditions_verifiable | True |
| no_forward_or_network | True |
| output_policy_clean | True |

**Conclusion: `data_gap`**

> 本文件是纯历史只读 attribution/data_gap 证据；不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据。
> 本 runner 不采集、不同步、不定时、不联网、不回测；output_policy 全 false/null。
