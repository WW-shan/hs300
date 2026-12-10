# R664 候选定义与绑定只读核验

- 日期：2026-12-11
- 性质：`derived_analysis_only` / candidate binding audit
- 范围：R661A 全库统计筛选、R662R5 恢复负知识、R663C 恢复结果、R657A K7 cash-quality 0.25 prepared baseline、本地 factor manifest 与 resolver。
- 边界：未运行收益回测，未联网，未采集、未同步、未设置定时任务，未修改 runner、result、Markdown、ResearchLedger、factor set 或 production 配置；只新增本 Markdown 及同名 sidecar。

## 0. 结论

1. `ext_alt_hs300_price_delay_60d`（low）定义、PIT 和前视声明可核验，覆盖完整；但它是 R209 **高 delay** 执行失败的**反向复用**，不是新 alpha 声明，必须保留 R209/R634A 负知识。
2. `core_earnings_ratio`（high）定义可解析、覆盖 93.41%，但它与 `uf_core_earnings_quality` 的底层公式完全相同（`formula=core_earnings_ratio`）。R661A 把 `uf_core_earnings_quality` 标为 `already_tested_component`，修正后的原因是 `prior_component:R632B:weak`，且 `candidate_eligible=false`；`core_earnings_ratio` 的 train 统计与覆盖逐项相同。**因此它不能作为 R664 的独立新信息轴。** 若保留，只能显式标为同轴弱因子的再次检验，不能计入“三独立轴”。
3. `payables_to_cogs_ttm`（low）定义、PIT 和前视声明可核验；R661A 当前面板覆盖 83.68%（高于 0.75 门槛，但低于另外两轴），且已有 R393 `statistical_rejected`（旧 300 股票样本覆盖 50.61%）以及 R429/R431 负边际 IC。它不是 R662/R663C 同轴，但 R664 预注册必须显式绑定这些先验统计负知识，不能当作干净的首次检验。
4. R663C 的 `PRIOR_NEGATIVE_EXCLUSIONS` **不会阻止**上述三个候选：其中没有这三个 factor_id 或对应 axis。但它是 R663C 的输入 registry，**不包含 R663C 自己的 volume/beta/holder 轴**，也没有 `core_earnings_quality` / `uf_core_earnings_quality` 的同轴条目。R664 若直接复制而不追加，会留下“重复 R663C 失败轴”和“重复 core-earnings 已测组件”的漏洞。
5. K7 基线去重：三个候选都不在 `research_ep_gated_v1@v4` 的 `uf_ep_roe_pb` / `uf_cash_quality` 中，也不在 v5/v6 的已测三轴中；`uf_cash_quality` 的公式是 `ocf_ni - accrual`，不含三者。**K7 成员去重通过；但 `core_earnings_ratio` 是 `uf_core_earnings_quality` 的同轴重包装，新颖性不通过。**
6. R661A 面板中三个候选的 valid zero 行数均为 **0**（full/train/validation），null 按公式保留；`zero_is_missing=false`，不得零填充。

## 1. 证据身份与本地读取

| 证据 | SHA-256 | 用途 |
| --- | --- | --- |
| `data/factor_research/catalog/library_manifest_2026-12-03_v2.json` | `3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc` | 258 个 factor 的 manifest 定义、PIT、future_data_status |
| `data/factor_research/catalog/field_taxonomy.json` | `cef875a73d6303dfd78748d6cfe14acef79c33734c7fe70b497965ef021d6afb` | resolver 的 taxonomy 输入 |
| `data/factor_research/research/r661a_full_library_incremental_screen_result.json` | `972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6` | R661A factor table、train partial IC/NW t、覆盖率、baseline/candidate corr |
| `data/factor_research/research/r661a_full_library_incremental_screen_preregistration.json` | `f89c6949a1e3ce2b5021373e642c980170e9c413beaa282578de16945235485a` | R661A 窗口、方法、输入树和 baseline binding |
| `data/factor_research/research/r661a_full_library_incremental_screen_result.md` | `04a941925596fb2422f92d7573bf613f1724b65a4088bf4ecdaced7b4764afe5` | 可读处置与负知识 |
| `data/factor_research/research/r661a_prior_component_label_amendment_2026-12-10.json` | `85bfb757aa2a2dc4a438559e84e0b414210e293c3487c83ffd1d6a10f1fad7ff` | 修正 `uf_core_earnings_quality` 的 prior-component 来源为 R632B:weak |
| `data/factor_research/research/r662r5_recovery_result.json` | `5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3` | R662 三轴与 blend 负知识 |
| `data/factor_research/research/r663c_factor_reuse_result.json` | `0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297` | R663C 96 replay、无赢家、候选 coverage |
| `data/factor_research/research/r663c_factor_reuse_preregistration.json` | `967e7f17d2cd32ded0bf351fd1a2adf3c942f987669d788359c8131a8c8c0c86` | R663C candidate binding 与 exclusion registry |
| `data/factor_research/research/r663c_factor_reuse_result.md` | `4ecba63491b55c035af3f746a775579371b9681651c347c117c4ead4b069ea55` | R663C 可读负知识 |
| `data/factor_research/research/r634a_core_orthogonality_screen_result.json` | `c24c2d2e989fed1bd63ebc6ad55085f5bf216eaa6a7bfbf5eb93aa82b90d9056` | price_delay R634A weak |
| `data/factor_research/research/r632b_untested_factor_screen_result.json` | `2c1ac95c4b1ae6fa097a7b869763d676b7f3aabcf14c0f7bf8fe2df5f3d4e66a` | `uf_core_earnings_quality` weak |
| `data/factor_research/research/r393_financial_structure_2026-11-22.json` | `310b8815949f1a9db0fe568c1035a2a148dc48eba1802c3c2a6419674d0a7f2b` | payables R393 statistical_rejected |
| `data/factor_research/research/r429_financial_quality_gap_2026-11-22.json` | `c754f7eaa53fcc8e6e6e5018135df43bf63082546b4d0561d61381f77d80c672` | payables/core earnings 旧 IC 缺口 |
| `data/factor_research/research/r431_financial_marginal_ic_2026-11-22.json` | `79914be594d66dc985a946a39f3bcfcf3c812a5fe1991f432d8c82776f622e15` | payables/core earnings 旧边际 IC |
| `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r209_price_delay_quality.json` | `f851d961bd9482f5314eb6219b409002b4d7fa7af63fb2ea6ec3474a51faad1d` | R209 high-delay 执行失败 |
| `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r209_preregistration.json` | `1ae4abeb056241cae71bcaa99d307c196aa480900b5f786acae6ffe0ba606d1f` | R209 预注册方向与门禁 |

另核对 `research_ep_gated_v1`：v4 `99c9039b522ebf247102b9fa6359741032e424e0c78224423fc03aa60ed5bdd7`、v5 `896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8`、v6 `c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de`、head `74b160915accdf351d5585f366185ce2520c14d4524fec474b881c4f32cc3a3d`；head 的 `watch_version=4`、`active_version=null`。仓库当前不存在 `v0007.json`，本审计不创建。

## 2. Manifest / resolver 定义指纹与公式

### 2.1 指纹

| 候选 key | factor_id | manifest definition_fingerprint | resolver definition_fingerprint |
| --- | --- | --- | --- |
| `price_delay` | `ext_alt_hs300_price_delay_60d` | `sha256:be4e23486c6c32d3233c210411cac1254c81c07d09ebf66563393093a68e1497` | `sha256:516b5b34f0bc1d9e6ca5f9c3965fc4c5d172ec0c78cb1c9abb83008ddf190ab1` |
| `core_earnings` | `core_earnings_ratio` | `sha256:e3d45a6151c2485e684f7a8b233f18d15c01f003951d3d5ed7ba5e48c4fb2074` | `sha256:7f33109b6b10a05c0e6bf12f921add5c200e80b43b00a9623df291ef43350df5` |
| `payables` | `payables_to_cogs_ttm` | `sha256:5a177e82fb03a234529d629503987d53d522875f60cde82211fdddde19cc03f4` | `sha256:2fac641ba2bab922b479ccf74c7ab236d9de6417352bb94654b8e125929c0757` |

说明：manifest 指纹是 catalog 层的复合指纹；resolver 指纹是 `ReferenceResolver` 对当前 `FactorSpec + field_taxonomy` 计算的指纹。两者不同是预期分层，不是定义损坏。R664 若写 factor set v7，成员 `definition_fingerprint` 必须使用 **resolver 指纹**；manifest 指纹只作为候选来源与证据引用。R663 的 v6 已验证这一规则：`vol_trend_5_60` 的 manifest `4bce…`、resolver `7bf7…`、factor set 成员 `7bf7…`。

### 2.2 `ext_alt_hs300_price_delay_60d`

- 字段与来源：`data/ext_data/alt_hs300_v8_cutoff_2026_11_05/timeseries` 的 `price_delay_60d`；由 `scripts/build_alt_factor_data.py::_price_delay_daily` 使用 `kline_index_daily` 的 `000300.SH` 收盘价计算。R661A 的 cutoff binding 为 `ext_latest=2026-11-05`、`ext_partition_count=2143`、`kline_latest=2026-11-05`、`kline_partition_count=2144`，`pass=true`。
- 公式：60 个收益窗口上，`b0` 为个股收益对同期 HS300 收益的滚动 beta，`b1` 为个股收益对滞后一日 HS300 收益的滚动 beta；`price_delay_60d = b1 / (abs(b0) + abs(b1) + 1e-6)`。高值表示更多市场信息延迟到下一期。
- 窗口/空值：60 个收益观测、`min_samples=60`；方差不为正或 beta 为空时保持 null，不填充。首个有效值在第 61 个交易日（R209 测试为 2018-04-04）。
- PIT/前视：manifest `pit_status=not_applicable`、`future_data_status=clear`、`lookahead_blocked=false`；信号日 t 只使用截至 t 收盘的收益和 t-1 的市场收益，执行仍为 T+1 open。R661A `static_definition_audit` 对 `kind=base` 标记 `pass=true`。
- 既有负知识：R209 预注册的假设是“高价格延迟更好”，使用历史 HS300、T+1 open、3x 成本执行；2018-2026 全样本候选总收益 -54.48%、对照 -35.39%，MDD -65.09% vs -64.45%，G1/G3/G4/G6/G7/G8 未通过，结论为方向关闭，不在同一 2018-2026 样本上调滞后阶数/权重/股票数。R634A 将 `price_delay_60d` 标为 weak：与核心最大平均绝对相关 0.0855（`ext_alt_hs300_dividend_yield`），train 增量 IC 0.0213、validation -0.0217、q 0.3302，validation 和 BH 门禁失败。R661A 为 `state_candidate`（train 正、validation/recent posthoc 负），train partial IC 0.016911、NW t 1.409806。R664 的 `low` 是对 R209 **high** 方向的反向复用，不是新的 alpha 声明。

### 2.3 `core_earnings_ratio`

- 字段与来源：`app.backtest.fundamentals` 的 TTM 派生列 `core_earnings_ratio`。
- 公式：`TTM 营业利润 / TTM 利润总额`；`TTM 利润总额 <= 0`、季度不完整或数据缺失时保持 null，不填零。`zero_is_missing=false`。
- PIT/前视：manifest `pit_status=verified`、`future_data_status=clear`、`lookahead_blocked=false`；`financial_pit` 按公告日归一，`_latest_effective_snapshot` 将公告日 `+1 day` 作为 effective date，`join_asof(... strategy="backward")`，且要求 `date > announce_column`；公告次日及以后才可见，不使用未来数据。resolver 的 `details.pit_status=declared` 只是 `FactorSpec.pit` 的声明层状态，权威 PIT 审计是 manifest/`field_taxonomy` 的 `verified`。
- 关键同轴问题：`data/user_data/custom_factors/uf_core_earnings_quality.json`（SHA-256 `5e0ce085d0a6d9150c151bfea45566e7ed9d8dfe8cf0dac545a234a2bb68ffd0`）的 `formula` 就是 `core_earnings_ratio`。R661A 对两个 ID 的 train partial IC、NW t、train dates、coverage、baseline corr 完全一致（0.003652 / 0.641408 / 644 / 0.934143 / 0.034017）。`uf_core_earnings_quality` 的 disposition 为 `already_tested_component`，修正后原因 `prior_component:R632B:weak`，`candidate_eligible=false`；R632B 记录 train IC 0.006035、one-sided p 0.13436233、BH q 0.23336615、validation IC 0.023376、coverage 93.41%。
- 结论：`core_earnings_ratio` 是 `uf_core_earnings_quality` 的 base-factor 重表达，**不是独立的新信息轴**。R661A 之所以把 base row 标成 `weak_diagnostic`，但把 custom row 标成 `already_tested_component`，不能反过来当作“base 是全新轴”的证据；R664 必须显式处理这个同轴漏洞。

### 2.4 `payables_to_cogs_ttm`

- 字段与来源：`app.backtest.fundamentals` 的 TTM 派生列 `payables_to_cogs_ttm`。
- 公式：`应付账款 / TTM 营业成本`；`TTM 营业成本 <= 0`、缺失或依赖表不完整时保持 null，不填零。`zero_is_missing=false`。
- PIT/前视：manifest `pit_status=verified`、`future_data_status=clear`、`lookahead_blocked=false`；与 core earnings 使用同一套公告日门控，公告次日及以后才可见。resolver `details.pit_status=declared` 同样是声明层状态，不是 PIT 审计失败。
- 既有负知识：R393（旧 300 股票样本）记录 `payables_to_cogs_ttm` 覆盖率 50.61%、边际 IC 0.001008、NW p 0.7082、BH q 0.8498、`statistical_rejected`；R429 的三个周期边际 IC 为 -0.007908 / -0.011812 / -0.028714，无合格周期；R431 为 -0.00074 / -0.001515 / -0.002704，无合格周期。R661A 当前固定 283 股票面板覆盖 83.68%，与 R393 旧样本口径不同；R664 可以在新 K7 基线下复验，但必须先把“旧统计拒绝”作为先验负知识写入 prereg，不能宣称首次发现。

## 3. R661A train 统计与 full/train/validation 覆盖

R661A 全库 258 个因子、唯一 factor_id 258 个；三个候选均 `future_data_status=clear`、`lookahead_blocked=false`、`candidate_eligible=true`。R661A `lookahead_audit.all_pass=true`、`candidate_data_integrity_pass=true`、`candidate_blocked_ids=[]`、`candidate_unknown_ids=[]`。

| 因子 | disposition | train partial IC | train partial NW t | train partial dates | baseline corr（mean signed） | max candidate corr |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_price_delay_60d` | `state_candidate` | 0.016911 | 1.409806 | 644 | 0.036390 | 0.030306 |
| `core_earnings_ratio` | `weak_diagnostic` | 0.003652 | 0.641408 | 644 | 0.034017 | 0.010218 |
| `payables_to_cogs_ttm` | `weak_diagnostic` | 0.005023 | 0.571544 | 644 | 0.133029 | 0.024161 |

| 因子 | full valid/rows | full coverage | train valid/rows | train coverage | validation valid/rows | validation coverage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_price_delay_60d` | 309,005 / 309,005 | 1.000000 | 183,498 / 183,498 | 1.000000 | 52,575 / 52,575 | 1.000000 |
| `core_earnings_ratio` | 288,655 / 309,005 | 0.934143 | 171,651 / 183,498 | 0.935438 | 48,719 / 52,575 | 0.926657 |
| `payables_to_cogs_ttm` | 258,565 / 309,005 | 0.836766 | 153,693 / 183,498 | 0.837573 | 43,913 / 52,575 | 0.835245 |

| 因子 | full null（行/比例） | train null（行/比例） | validation null（行/比例） | full/train/validation valid zero |
| --- | ---: | ---: | ---: | ---: |
| `ext_alt_hs300_price_delay_60d` | 0 / 0.000000 | 0 / 0.000000 | 0 / 0.000000 | 0 / 0 / 0 |
| `core_earnings_ratio` | 20,350 / 0.065857 | 11,847 / 0.064562 | 3,856 / 0.073343 | 0 / 0 / 0 |
| `payables_to_cogs_ttm` | 50,440 / 0.163234 | 29,805 / 0.162427 | 8,662 / 0.164755 | 0 / 0 / 0 |

零值策略：三者 `zero_is_missing=false`；R661A 面板实际 valid zero 为 0，但 `zero_policy=preserve_source_zero_no_extra_fill`。R664 不得因为“覆盖不足”或“零值为 0”做零填充。`payables` 的 `coverage_limited=false`（高于 R661A 的 0.75 门槛），但 83.68% 仍显著低于另外两轴，报告中应披露。

## 4. K7 基线去重

- R657A prepared baseline：`r657_k7_cq_w0p25_source_score`，full score SHA-256 `1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06`，score binding `46f970197ed9553262f77989b383550878d9165a9a258dc2521ed804bbb62d33`，prepared full rows 309,005、dates 1,093、symbols 283、valid_ratio 1.0。
- `research_ep_gated_v1@v4` 成员只有 `uf_ep_roe_pb`（high，weight 1.5）和 `uf_cash_quality`（high，weight 0.25）。v5 加入 R662 的 margin/industry/inventory；v6 加入 R663 的 volume/beta/holder。三个 R664 候选均不在任何版本的 members 中。
- R578 的 K7 核心因子集是 13 个 `ext_alt_hs300_*` 因子；`uf_cash_quality` 的 custom formula 是 `ocf_ni - accrual`，`uf_ep_roe_pb` 的 formula 是 `roe_latest / (100 * pb_latest)`。三者均不在其中，也不依赖这些公式。
- 但 `core_earnings_ratio` 与 `uf_core_earnings_quality` 的公式相同（见 2.3）；`uf_core_earnings_quality` 是 R632B 已筛过的 prior component。**K7 成员去重通过，经济轴新颖性不通过。**

## 5. R662 / R663C 同轴排除

### 5.1 R662 与 R663C 已测轴

| 研究 | axis | factor_id（direction） | variants |
| --- | --- | --- | --- |
| R662R5 | `margin_change` | `ext_alt_hs300_margin_chg_1m_low`（high） | `margin_raw_w0p10`, `margin_residual_w0p10` |
| R662R5 | `industry_momentum` | `ext_alt_hs300_industry_mom_20d`（low） | `industry_raw_w0p10`, `industry_residual_w0p10` |
| R662R5 | `inventory_efficiency` | `inventory_growth_minus_cogs_growth`（low） | `inventory_raw_w0p10`, `inventory_residual_w0p10` |
| R662R5 | `available_candidate_blend` | 三个 R662 factor | `blend_raw_w0p10`（components 排除） |
| R663C | `volume_trend` | `vol_trend_5_60`（low） | `volume_raw_w0p05`, `volume_residual_w0p05` |
| R663C | `beta_asymmetry` | `ext_alt_hs300_beta_asymmetry_120d`（low） | `beta_asymmetry_raw_w0p05`, `beta_asymmetry_residual_w0p05` |
| R663C | `holder_net_buy_events` | `ext_alt_hs300_holder_net_buy_count_90d`（low） | `holder_events_raw_w0p05`, `holder_events_residual_w0p05` |
| R663C | R663 blend | 三个 R663 factor | `blend_raw_w0p10`（components 排除） |

R662R5 结果 `selected_variant=margin_raw_w0p10`，但 full 2x 增量年化 -0.29pp、validation 相对基准 -5.59pp、min fold 增量 Sharpe -1.738；仅因它是唯一 Pareto 点而被选中，不是正贡献赢家。R663C 结果 `selected_variant=null`，`no_winner_reason=all_frontier_points_nonpositive_incremental_return_or_min_sharpe`，7 个新变体均为 `diagnostic_frontier_ineligible`；validation 为 `not_run`（非确认）。两者都不能当作 R664 的正向确认。

### 5.2 候选与既有轴的重叠

| R664 候选 | R662/R663C factor/axis 重叠 | 结论 |
| --- | --- | --- |
| `ext_alt_hs300_price_delay_60d` | 无 | 不是 R662/R663C 同轴；R209 的 high-direction 执行负知识保留，low 仅反向复用 |
| `core_earnings_ratio` | 无（但同 `uf_core_earnings_quality`） | 不与 R662/R663C 重叠，却与 R632B 已测组件同轴；不能当新轴 |
| `payables_to_cogs_ttm` | 无 | 不是 R662/R663C 同轴；R393/R429/R431 统计负知识需披露 |

Train 内逐日 rank 相关的只读复算结果（以 R661A panel 为准，单位平均绝对相关）：

| 比较 | mean signed | mean abs | n dates |
| --- | ---: | ---: | ---: |
| `price_delay` vs R663 `beta_asymmetry`（最大 prior 相关） | 0.001941 | 0.192226 | 649 |
| `core_earnings` vs R662 `inventory`（最大 prior 相关） | 0.007567 | 0.070677 | 406 |
| `payables` vs R662 `industry`（最大 prior 相关） | 0.000490 | 0.134041 | 649 |
| `core_earnings` vs `payables`（R664 内最大 pairwise） | -0.206458 | 0.206458 | 649 |
| `price_delay` vs `core_earnings` | 0.035772 | 0.057551 | 649 |
| `price_delay` vs `payables` | -0.018820 | 0.096184 | 649 |

这些相关均低于 R661A 的 0.85 候选独立性门槛；`core_earnings` 的问题不是相关性，而是公式层面的同一因子重包装。

### 5.3 R663C negative registry 是否阻止新候选

R663C runner 的 `PRIOR_NEGATIVE_EXCLUSIONS` 实际有 7 条：`margin_change`、`industry_momentum`、`inventory_efficiency`、`available_candidate_blend`、`short_term_risk_reversal`、`merton_dd`、`low_amount`。其 `factor_ids`/`tested_axes` 均不含三个 R664 candidate。用 R663C 当前模块做只读校验：

```text
R663C validate_candidate_binding: PASS (does not block R664 candidates)
R663C validate_variant_novelty: PASS for hypothetical R664 single variants
```

因此答案是：**不阻止**。但这不等于 registry 完整：

- 它只包含 R663C 之前的负知识，**没有 R663C 自身的 volume_trend / beta_asymmetry / holder_net_buy_events 和 R663 blend**；R664 必须追加，否则可以重复 R663C 已失败的轴。
- 它没有 `core_earnings_quality` / `uf_core_earnings_quality` 的同轴条目，无法捕获 `core_earnings_ratio` 的 base-factor 重包装。
- 现有 validator 的语义是：只要候选 `factor_id` 出现在任一 `factor_ids`，或候选 `axis` 出现在任一 `tested_axes`，就阻断；`variant_exclusion="exact"` 还阻断精确 variant 名，`components` 阻断相同组件集合。它没有 direction scope 或 non-blocking flag。

## 6. R664 确切 CANDIDATES 映射

以下为按 R663/R662 现有字段风格给出的**完整候选绑定草案**；`factor_set_member_fingerprint` 均等于 resolver 指纹，不得填 manifest 指纹。`coverage_limited` 全部为 false；`zero_ratio_full` 来自 R661A panel 只读复算，均为 0.0。

```text
CANDIDATES = {
  "price_delay": {
    "factor_id": "ext_alt_hs300_price_delay_60d",
    "label": "HS300另类因子·HS300市场信息60日价格延迟",
    "direction": "low",
    "axis": "price_delay",
    "catalog_direction": "low",
    "orientation": "declared_low_reverse_of_R209_high",
    "kind": "base",
    "factor_version": 1,
    "manifest_definition_fingerprint": "sha256:be4e23486c6c32d3233c210411cac1254c81c07d09ebf66563393093a68e1497",
    "resolver_definition_fingerprint": "sha256:516b5b34f0bc1d9e6ca5f9c3965fc4c5d172ec0c78cb1c9abb83008ddf190ab1",
    "factor_set_member_fingerprint": "sha256:516b5b34f0bc1d9e6ca5f9c3965fc4c5d172ec0c78cb1c9abb83008ddf190ab1",
    "pit_status": "not_applicable",
    "future_data_status": "clear",
    "coverage_full": 1.0,
    "coverage_limited": false,
    "weight": 0.05,
    "train_partial_ic": 0.016911,
    "train_partial_nw_t": 1.409806,
    "train_partial_dates": 644,
    "baseline_corr": 0.036390,
    "max_abs_candidate_corr": 0.030306,
    "zero_ratio_full": 0.0,
    "zero_policy": "preserve_source_zero_no_extra_fill",
    "binding_status": "conditional_pass_reverse_reuse",
    "prior_negative": ["R209_high_delay", "R634A_weak"],
  },
  "core_earnings": {
    "factor_id": "core_earnings_ratio",
    "label": "核心利润占比(TTM)",
    "direction": "high",
    "axis": "core_earnings_quality",
    "catalog_direction": "high",
    "orientation": "declared_high",
    "kind": "base",
    "factor_version": 1,
    "manifest_definition_fingerprint": "sha256:e3d45a6151c2485e684f7a8b233f18d15c01f003951d3d5ed7ba5e48c4fb2074",
    "resolver_definition_fingerprint": "sha256:7f33109b6b10a05c0e6bf12f921add5c200e80b43b00a9623df291ef43350df5",
    "factor_set_member_fingerprint": "sha256:7f33109b6b10a05c0e6bf12f921add5c200e80b43b00a9623df291ef43350df5",
    "pit_status": "verified",
    "future_data_status": "clear",
    "coverage_full": 0.934143,
    "coverage_limited": false,
    "weight": 0.05,
    "train_partial_ic": 0.003652,
    "train_partial_nw_t": 0.641408,
    "train_partial_dates": 644,
    "baseline_corr": 0.034017,
    "max_abs_candidate_corr": 0.010218,
    "zero_ratio_full": 0.0,
    "zero_policy": "preserve_source_zero_no_extra_fill",
    "binding_status": "BLOCKED_as_new_axis_same_as_uf_core_earnings_quality",
    "same_axis_as": "uf_core_earnings_quality",
    "prior_negative": ["R632B_weak", "R661A_already_tested_component", "R429_no_qualified_period", "R431_no_qualified_period"],
  },
  "payables": {
    "factor_id": "payables_to_cogs_ttm",
    "label": "应付款/营业成本(TTM)",
    "direction": "low",
    "axis": "payables_intensity",
    "catalog_direction": "low",
    "orientation": "declared_low",
    "kind": "base",
    "factor_version": 1,
    "manifest_definition_fingerprint": "sha256:5a177e82fb03a234529d629503987d53d522875f60cde82211fdddde19cc03f4",
    "resolver_definition_fingerprint": "sha256:2fac641ba2bab922b479ccf74c7ab236d9de6417352bb94654b8e125929c0757",
    "factor_set_member_fingerprint": "sha256:2fac641ba2bab922b479ccf74c7ab236d9de6417352bb94654b8e125929c0757",
    "pit_status": "verified",
    "future_data_status": "clear",
    "coverage_full": 0.836766,
    "coverage_limited": false,
    "weight": 0.05,
    "train_partial_ic": 0.005023,
    "train_partial_nw_t": 0.571544,
    "train_partial_dates": 644,
    "baseline_corr": 0.133029,
    "max_abs_candidate_corr": 0.024161,
    "zero_ratio_full": 0.0,
    "zero_policy": "preserve_source_zero_no_extra_fill",
    "binding_status": "conditional_pass_prior_statistical_rejection_disclosed",
    "prior_negative": ["R393_statistical_rejected", "R429_no_qualified_period", "R431_no_qualified_period"],
  },
}
```

操作含义：

- 若 R664 坚持“三个独立信息轴”，当前映射不可直接冻结：`core_earnings` 应移除或改名为同轴再次检验，不能计入独立轴。移除后候选为 `price_delay`、`payables` 两轴；计划中的 84 新 / 96 总证据预算不能直接沿用，必须按实际变体重算（例如 2 raw + 2 residual + 1 blend = 5 个新变体 × 12 = 60 条新证据，加 base 12 条 = 72 条总记录，具体以主代理预注册为准）。
- 若 R664 保留 `core_earnings`，必须在候选表、preregistration、result 和因子集中同时写明 `same_axis_as=uf_core_earnings_quality`、R632B weak、R661A `already_tested_component`；不得再使用“第三独立轴”或“首次检验”表述。
- `payables` 虽可复验，但必须在 known limits 中写明 R393 旧样本 50.61% 覆盖率/统计拒绝和 R429/R431 负边际 IC；当前 83.68% 是 R661A 固定 283 股票面板的覆盖率，不是对 R393 的追溯改写。

## 7. PRIOR_NEGATIVE_EXCLUSIONS 追加所需字段

R663C 现有条目字段是：

```text
axis, factor_ids, tested_axes, variants, component_factor_ids,
variant_exclusion, sources, source_result_sha256, action
```

其中 `sources` 每项为 `{research_id, path, sha256}`；`source_result_sha256` 必须等于 `sources[0].sha256`。R664 应保留 R662R5 的 4 条（margin/industry/inventory/blend）及 R663C registry 中已有的 R652A/R656A 条目，然后至少追加：

### 7.1 R663C 自身失败轴（必须追加）

```text
{
  "axis": "volume_trend",
  "factor_ids": ["vol_trend_5_60"],
  "tested_axes": ["volume_trend"],
  "variants": ["volume_raw_w0p05", "volume_residual_w0p05"],
  "component_factor_ids": ["vol_trend_5_60"],
  "variant_exclusion": "exact",
  "sources": [{
    "research_id": "R663C",
    "path": "data/factor_research/research/r663c_factor_reuse_result.json",
    "sha256": "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297"
  }],
  "source_result_sha256": "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297",
  "action": "exclude_from_r664_new_axis"
}

{
  "axis": "beta_asymmetry",
  "factor_ids": ["ext_alt_hs300_beta_asymmetry_120d"],
  "tested_axes": ["beta_asymmetry"],
  "variants": ["beta_asymmetry_raw_w0p05", "beta_asymmetry_residual_w0p05"],
  "component_factor_ids": ["ext_alt_hs300_beta_asymmetry_120d"],
  "variant_exclusion": "exact",
  "sources": [{
    "research_id": "R663C",
    "path": "data/factor_research/research/r663c_factor_reuse_result.json",
    "sha256": "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297"
  }],
  "source_result_sha256": "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297",
  "action": "exclude_from_r664_new_axis"
}

{
  "axis": "holder_net_buy_events",
  "factor_ids": ["ext_alt_hs300_holder_net_buy_count_90d"],
  "tested_axes": ["holder_net_buy_events"],
  "variants": ["holder_events_raw_w0p05", "holder_events_residual_w0p05"],
  "component_factor_ids": ["ext_alt_hs300_holder_net_buy_count_90d"],
  "variant_exclusion": "exact",
  "sources": [{
    "research_id": "R663C",
    "path": "data/factor_research/research/r663c_factor_reuse_result.json",
    "sha256": "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297"
  }],
  "source_result_sha256": "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297",
  "action": "exclude_from_r664_new_axis"
}

{
  "axis": "available_candidate_blend_r663",
  "factor_ids": [],
  "tested_axes": ["available_candidate_blend_r663"],
  "variants": ["blend_raw_w0p10"],
  "component_factor_ids": [
    "vol_trend_5_60",
    "ext_alt_hs300_beta_asymmetry_120d",
    "ext_alt_hs300_holder_net_buy_count_90d"
  ],
  "variant_exclusion": "components",
  "sources": [{
    "research_id": "R663C",
    "path": "data/factor_research/research/r663c_factor_reuse_result.json",
    "sha256": "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297"
  }],
  "source_result_sha256": "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297",
  "action": "exclude_as_high_return_candidate"
}
```

如果实现按 `axis` 建字典且必须保留 R662/R663C 两个不同 component set 的 `blend_raw_w0p10`，使用 `available_candidate_blend_r663` 这类 distinct axis key；阻塞语义应以 `variants` + `component_factor_ids` 为准，而不是依赖同名 axis 覆盖。

### 7.2 `core_earnings_quality` 同轴条目（必须追加；会阻断 `core_earnings_ratio`）

```text
{
  "axis": "core_earnings_quality",
  "factor_ids": ["core_earnings_ratio", "uf_core_earnings_quality"],
  "tested_axes": ["core_earnings_quality"],
  "variants": [],
  "component_factor_ids": ["core_earnings_ratio", "uf_core_earnings_quality"],
  "variant_exclusion": "components",
  "sources": [
    {
      "research_id": "R632B",
      "path": "data/factor_research/research/r632b_untested_factor_screen_result.json",
      "sha256": "2c1ac95c4b1ae6fa097a7b869763d676b7f3aabcf14c0f7bf8fe2df5f3d4e66a"
    },
    {
      "research_id": "R661A",
      "path": "data/factor_research/research/r661a_full_library_incremental_screen_result.json",
      "sha256": "972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
    },
    {
      "research_id": "R661A",
      "path": "data/factor_research/research/r661a_prior_component_label_amendment_2026-12-10.json",
      "sha256": "85bfb757aa2a2dc4a438559e84e0b414210e293c3487c83ffd1d6a10f1fad7ff"
    }
  ],
  "source_result_sha256": "2c1ac95c4b1ae6fa097a7b869763d676b7f3aabcf14c0f7bf8fe2df5f3d4e66a",
  "action": "exclude_as_same_axis_not_new_r664_axis"
}
```

这条会按现有 `validate_candidate_binding` 的 `factor_ids` 语义阻断 `core_earnings_ratio`，这是有意的：如果主代理决定保留它做同轴复验，应另建 non-blocking disclosure registry，而不是把它伪装成新轴。仅调用 `validate_variant_novelty` 不足以拦截单因子 variant，因为 `component_factor_ids` 同时含 base 与 custom 两个 ID；R664 预注册必须保留 candidate binding 校验。

### 7.3 不能直接放进 blocking registry 的两个先验

- **`price_delay` / R209 high-direction**：R209 执行失败只适用于 **high** 方向；R664 的 `low` 是反向复用。现有 schema 没有 `direction_scope`，把 `ext_alt_hs300_price_delay_60d` 放进 `factor_ids` 会连带阻断 low。建议增加 `direction_scope: "high"`、`evidence_kind: "execution"`、`blocking: false`，或放入独立的 `PRIOR_NEGATIVE_DIRECTIONAL_KNOWLEDGE`；来源为 R209 evidence `f851d961bd9482f5314eb6219b409002b4d7fa7af63fb2ea6ec3474a51faad1d`、R209 prereg `1ae4abeb056241cae71bcaa99d307c196aa480900b5f786acae6ffe0ba606d1f`、R634A result `c24c2d2e989fed1bd63ebc6ad55085f5bf216eaa6a7bfbf5eb93aa82b90d9056`。
- **`payables` / R393/R429/R431**：这些是统计筛选负知识，不是执行负知识；R664 的新 K7 baseline 复验可以继续，但必须在 prereg/known limits 中披露。不要为了“先验”把 `payables_to_cogs_ttm` 放进 blocking `factor_ids`，否则会错误地阻止本轮的合法复验。

## 8. 主代理必须确认的事项

1. **决定 `core_earnings` 去留**：若目标是三独立轴，必须移除或替换；若保留，必须在所有研究文档中降级为 `same_axis_as=uf_core_earnings_quality`，不得使用“独立轴/首次检验”措辞，并重新核对 84 新 / 96 总预算。
2. **R664 factor set v7**：使用上述 resolver 指纹，不用 manifest 指纹；parent 建议为 v4（不继承 v5/v6 失败轴），`active_version=null`，不移动 `head.watch_version=4`。当前仓库没有 `v0007.json`，本审计未创建。
3. **R663C registry 追加**：至少加入 7.1 四个条目，否则 R664 可以合法重包装 R663C 的 volume/beta/holder/blend。
4. **core-earnings registry 追加**：至少加入 7.2，或由主代理在 preflight 中以等价断言阻止 `core_earnings_ratio` / `uf_core_earnings_quality` 作为新轴。
5. **R209/R393 先验**：R209 high-only 与 payables R393/R429/R431 应进入非阻断 disclosure；不要把 R209 的 high 失败误写成 low 已验证，也不要把 R393 的旧样本统计拒绝误写成 R661A 当前覆盖。

## 9. 只读验证记录

实际执行的只读命令与结果：

```text
shasum -a 256 <上述 JSON/Markdown 证据>
→ 所有列出的 hash 均与文件/SHA256 sidecar 匹配。

cd backend && uv run python ...
→ ReferenceResolver.from_current(data) 解析三个 candidate：
   ext_alt_hs300_price_delay_60d: sha256:516b5b34f0bc1d9e6ca5f9c3965fc4c5d172ec0c78cb1c9abb83008ddf190ab1
   core_earnings_ratio:             sha256:7f33109b6b10a05c0e6bf12f921add5c200e80b43b00a9623df291ef43350df5
   payables_to_cogs_ttm:            sha256:2fac641ba2bab922b479ccf74c7ab236d9de6417352bb94654b8e125929c0757

cd backend && uv run python ...  # R661A factor panel 只读重建
→ panel shape (522385, 292)；三个候选 full/train/validation 的 null/zero 统计见第 3 节；
   valid zero 全为 0，coverage 与 R661A result 表一致。

cd backend && uv run python ...  # 直接调用 R663C 模块的 registry validator
→ R663C validate_candidate_binding: PASS (does not block R664 candidates)
→ R663C validate_variant_novelty: PASS for hypothetical R664 single variants
```

本审计未运行任何收益回测、`run_with_evidence()`、`--run`、`--preflight`、`--freeze`，未写入 data、ledger、factor set、runner 或 result。本文件同名 `.sha256` 是该 Markdown 的 sidecar。

## 10. 残余未知

- `core_earnings_ratio` 的 base 版本与 `uf_core_earnings_quality` 的 custom 版本是否应在 R664 中视为同一个 factor identity：本审计认定为同一底层公式；主代理若不同意，必须给出新的 resolver 语义证据，不能仅凭 manifest 指纹不同否认同轴。
- R393 的旧 300 股票样本与 R661A 固定 283 股票面板为什么覆盖率从 50.61% 到 83.68%：本审计只记录两套冻结口径，不推测原因；R664 若要声称覆盖改善，需单独给出样本/定义差异证据。
- R209 的 high delay 执行失败不代表 low delay 在 K7 baseline 下有效；R664 的低方向仍可能失败，必须按 train-only 预注册和 validation 确认处理，不得把 R209 留出期正收益当作 low 方向确认。
