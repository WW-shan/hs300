# R663 全库候选复核

日期：2026-12-11
范围：R661A 258 个因子的 factor table、library manifest、R657A K7 cash-quality 0.25 prepared score、R662/R662R5 负知识、本地 KLINE 与扩展数据快照。
性质：`derived_analysis_only` / candidate review。只做只读统计核验和未来预注册设计，不运行回测，不生成收益曲线，不修改 R661A、R662、runner、result、ledger 或因子集 head。

## 0. 结论

R663 建议从 R661A 的 **weak_diagnostic** 中选择 3 个相互独立、覆盖完整、在当地数据中实际可取的轴，而不是继续复用 R661A 的 margin / industry / inventory 三个推荐轴：

| 顺序 | factor_id | 信息轴 | train-only 方向 | 用途建议 |
| --- | --- | --- | --- | --- |
| A | `vol_trend_5_60` | 短中期成交量变化 | `low` | 直接 raw 为主，core-residual 作敏感性 |
| B | `ext_alt_hs300_beta_asymmetry_120d` | 上行/下行市场 beta 不对称 | `low`（由 catalog `high` 在 train 内反向） | 直接 raw 与 core-residual 并重 |
| C | `ext_alt_hs300_holder_net_buy_count_90d` | 重要股东 90 日净增减持事件数 | `low`（由 catalog `high` 在 train 内反向） | 直接 raw 与 core-residual 并重；保留源数据零值语义 |

这三个因子全部在 R661A 中为 `weak_diagnostic`，没有使用 `state_candidate`；三者彼此在 train 上的平均绝对日内 rank 相关最高只有 `0.030617`，与 R662 三条已测轴的相关最高为 `0.272191`。它们不是“从未被统计筛过”的处女因子，而是**没有作为 K7 cash-quality 组合增量正式测试过**的弱/负知识轴。这个区别必须在 R663 预注册中原样披露。

不选 `ret_skew_20d`，尽管它是本轮非 R662 因子中 train partial NW t 最高的因子之一：R249/R261 的低偏度执行证据已经失败，直接重测会把“高 train t”误当成“新轴”。

不选 R661A 的 `ext_alt_hs300_margin_chg_1m_low`、`ext_alt_hs300_industry_mom_20d`、`inventory_growth_minus_cogs_growth`，也不把三者的 raw/residual/blend 改权重后重新包装。R662R5 已证明这些变体是诊断负知识或 coverage-limited 条件知识，不是 R663 的新轴。

## 1. 证据身份与读取范围

### 1.1 冻结证据

| 文件 | SHA-256 | 用途 |
| --- | --- | --- |
| `data/factor_research/research/r661a_full_library_incremental_screen_result.json` | `972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6` | 258 行 factor table、disposition、train partial IC/t、coverage、baseline corr |
| `data/factor_research/research/r661a_full_library_incremental_screen_preregistration.json` | `f89c6949a1e3ce2b5021373e642c980170e9c413beaa282578de16945235485a` | 窗口、baseline binding、输入树哈希、统计方法 |
| `data/factor_research/research/r661a_full_library_incremental_screen_result.md` | `04a941925596fb2422f92d7573bf613f1724b65a4088bf4ecdaced7b4764afe5` | 可读的 disposition/negative knowledge |
| `data/factor_research/catalog/library_manifest_2026-12-03_v2.json` | `3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc` | 258 个 factor 的 manifest 定义、PIT、future_data_status、library_state |
| `data/factor_research/research/r662r5_recovery_result.json` | `5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3` | R662 三轴及其 blend 的负知识；仅用于排除，不复用为新收益证据 |

R661A factor table 实际包含 258 个唯一 `factor_id`，数量与 manifest 一致。其处置计数为：

```text
already_tested_component=45
coverage_limited=11
direct_candidate=1
inverse_candidate=1
state_candidate=120
redundant=2
not_computable=5
weak_diagnostic=73
```

本审计不把 `state_candidate` 当作候选证据。R661A 的 state 标签是候选选择之后的 posthoc 标签；R663 只使用它的原始 train 统计、coverage、baseline/candidate 相关和本地可计算性。

### 1.2 本地 prepared score 与数据树

| 项 | 值 |
| --- | --- |
| baseline field | `r657_k7_cq_w0p25_source_score` |
| baseline full score SHA-256 | `1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06` |
| baseline score binding SHA-256 | `46f970197ed9553262f77989b383550878d9165a9a258dc2521ed804bbb62d33` |
| baseline prepared rows | 309,005 |
| baseline prepared dates | 1,093 |
| baseline prepared symbols | 283 |
| baseline valid ratio | 1.0 |
| KLINE enriched tree | `f2bdfb14cbd6e1e1a002d104b13717bd2ea84991acf197292d0ed28c806a7de3`，2,144 分区，截止 `2026-11-05` |
| v8 cutoff extension tree | `fe414a92c5ed3aab806c46315bb27cfb6808e7266d963413869939c42d0ec59f`，2,143 分区，截止 `2026-11-05` |

训练窗口固定为 `2022-05-05` 至 `2024-12-31`。本审计没有使用 validation 或 recent 结果选择因子或方向。

### 1.3 代码和数据定义

| 文件 | 理由 |
| --- | --- |
| `backend/app/factors/registry.py` | `vol_trend_5_60` 的注册公式和依赖 |
| `backend/app/strategy/scoring.py` | `vol_trend_5_60` 的 Polars 表达式口径 |
| `backend/app/backtest/matrix.py` | `vol_trend_5_60` 的矩阵口径、`ret_skew_20d` 等虚拟因子实现位置 |
| `scripts/build_alt_factor_data.py` | beta asymmetry、holder net buy count、price delay 等扩展字段的实际构造 |
| `scripts/research_r661_full_library_incremental_screen.py` | factor table 复算、coverage、baseline corr、pair corr、train-only orientation |
| `scripts/research_r652a_factor_reuse_residual_grid.py` | 已存在的逐日核心残差化实现 |
| `data/research/r62_holder_trade/raw_all.parquet` | holder net buy count 的本地事件源，SHA-256 `9c6e1a1024cc9ff6e63792ea1f1c64d81b72eedd07bd6d4fea4c5aabb42d7ef1` |

## 2. 选择规则与全库复核过程

### 2.1 “新轴”在本审计中的定义

本审计把“新轴”限定为：

1. 与 R662 的 margin / industry momentum / inventory efficiency 三轴不同的经济字段；
2. 不是上述三轴的 raw、residual、降权、状态化、行业化或 blend 变换；
3. 在 R661A 中不是 `already_tested_component`、`not_computable`、`coverage_limited` 或 `redundant`；
4. 在 train 内方向可由该窗口的 partial IC / NW t 冻结；
5. 本地历史数据实际可取，且缺失不填零。

“首次作为 K7 组合增量测试”与“从未做过任何统计筛选”不是同一件事。R579、R575、R634A 等已有统计筛选会保留为 prior negative knowledge；R663 只测试这些轴在新的 K7 cash-quality prepared baseline 下是否仍有组合增量。不能把这些筛选结果当成 virgin evidence。

### 2.2 机械筛选

从 258 个因子开始：

1. 排除 45 个 `already_tested_component`、5 个 `not_computable`、11 个 `coverage_limited` 和 2 个 `redundant`；R662 的 inventory 已在 `coverage_limited` 中，因此再去掉 margin、industry 两个尚在池内的 R662 factor_id，合计排除 R662 三轴；
2. 要求 `future_data_status=clear`、`computable=true`、无 `lookahead_blocked`；
3. 排除 `prior_research` 已标记的因子和带同轴 `peer_to` 的因子；
4. 要求 train partial NW t > 0、full non-null coverage >= 0.75、baseline corr 绝对值 < 0.85；
5. 每个显式 axis 只保留一个代表；
6. 与 R661A 的 45 个已测组件逐一计算 train 日内 rank corr，要求最大绝对值 < 0.60。

结果：

```text
258 total
195 after disposition removal
193 after exact R662-axis removal (margin + industry; inventory already removed as coverage_limited)
167 after future_data_status=clear
164 after computable/lookahead gates
77 after prior_research/peer_to/train/coverage/baseline-correlation gates
75 after one representative per explicit axis
34 after max correlation to any of 45 tested components < 0.60
3 after manual novelty / prior-portfolio review
```

### 2.3 手工复核表

34 个统计幸存者中，优先级最高的若干因子及不选原因如下：

| factor_id | train NW t | 覆盖 | baseline corr | 复核结论 |
| --- | ---: | ---: | ---: | --- |
| `ret_skew_20d` | 1.802051 | 1.000000 | 0.106352 | 不选；R249/R261 的低偏度执行证据已失败，属于同方向历史负知识 |
| `ext_alt_hs300_dividend_ttm_cash` | 1.669893 | 0.945613 | 0.153215 | 不选；与 dividend_yield 的 train 最大相关 0.559251，股息家族不是本轮新轴 |
| `revenue_yoy_latest` | 1.664676 | 1.000000 | 0.178367 | 不选；与 `cf_fundamental_growth_quality` 的相关 0.479308，且财务成长已有多次筛选 |
| `ext_alt_hs300_analyst_rating_change_20d` | 1.651093 | 0.995155 | 0.028523 | 不选；R661A `state_candidate`，且 R560B/R562/R634A 已有负统计知识；不能把 posthoc state 当新轴 |
| `ext_alt_hs300_block_trade_ratio_20d_low` | 1.448359 | 1.000000 | 0.018355 | 不选；train 有效变化日只有 321 天，非零行 23.00%，事件稀疏；不作为“覆盖完整”的候选 |
| `vol_trend_5_60` | 1.437979 | 1.000000 | 0.012679 | 选为 A；train 为正，方向为 `low`，与已测组件最大相关 0.386670 |
| `ext_alt_hs300_price_delay_60d` | 1.409806 | 1.000000 | 0.036390 | 不选；R209 已用高 delay 方向做过正式组合，表现失败；R661A 又是 state candidate，留作未来反向备选而非本轮主候选 |
| `receivable_turnover_ttm` | 1.240303 | 0.892299 | 0.118259 | 不选；R584 已有诊断组合负结果，覆盖也不是完整 |
| `turnover_z_60d` | 1.110875 | 1.000000 | 0.004793 | 暂不选；与 `vol_trend_5_60` 的 train 相关 0.663606，两者不能同时作为独立轴 |
| `ext_alt_hs300_beta_asymmetry_120d` | 1.023180 | 0.999631 | 0.011592 | 选为 B；train 反向为低方向，与已测组件最大相关 0.112848 |
| `ext_alt_hs300_holder_net_buy_count_90d` | 0.838501 | 1.000000 | 0.153118 | 选为 C；事件轴，train 反向为低方向，与已测组件最大相关 0.146454；源零值保留 |

这张表是本审计的核心：高 train t 不是唯一排序目标；历史同轴负知识、state posthoc 标签、覆盖结构、和已选因子的相关性都可能让高 t 因子先被排除。

## 3. 三个候选的具体定义与证据

### 3.1 A：`vol_trend_5_60`

**身份**

```text
factor_id: vol_trend_5_60
label: 量能趋势(5/60)
group: 量价
kind: virtual
data_class: price
factor_version: 1
manifest definition fingerprint: sha256:4bce1e7e8ecd44d61c5f58d67a3183b51edd87adc2f7414e32bdf48c02b42114
resolver definition fingerprint: sha256:7bf7261ad4055321eca3474ded8222a3c4e5a76b75199b87e7cac6d31e1790c1
```

**实际字段与公式**

- 本地字段：`data/kline_daily_enriched/date=*/part.parquet` 中的 `volume`。
- 公式：`rolling_mean(volume, 5) / rolling_mean(volume, 60) - 1`。
- 两个滚动窗口均按交易日、按 symbol 计算；60 日窗口不足时 fail-closed，不填充。
- `scale_free=true`；成交量单位不影响比值。
- `pit_status=not_applicable`；`future_data_status=clear`。

**train-only 统计**

| 项 | 值 |
| --- | ---: |
| train partial IC（方向调整后） | 0.015415 |
| train partial NW t | 1.437979 |
| catalog direction | `none` |
| selected direction | `low` |
| orientation | `train_raw_ic` |
| train valid rows | 183,498 / 183,498 |
| train valid dates | 649 |
| train min cross-section | 281 |
| full coverage | 1.000000 |

**相关**

- 与 baseline score 的 train 日内 signed mean corr：`0.012679`。
- 与 45 个 R661A 已测组件最大平均绝对相关：`0.386670`，对象 `cf_trend_confirmation`。
- 与 R662 三轴最大相关：`0.272191`，对象 `ext_alt_hs300_industry_mom_20d`。
- 与候选 B/C 的相关：B `0.030617`，C `0.002734`。

**直接/残差用法**

- 主变体：raw 低方向，w=0.05。
- 辅助变体：逐日 rank 对 baseline core score rank 做带截距 OLS，残差再逐日 rank；w=0.05。
- 不使用零填充；不使用负权重。`direction=low` 只表示低 rank 方向，不是做空。

**可证伪假设**

> 在 K7 cash-quality 0.25 prepared baseline 固定、p10/c3 固定、成本 2x/3x 固定的条件下，低 5/60 成交量变化（短期成交相对 60 日基准收缩）在 train 内产生正的增量年化超额和可解释的风险补偿。

只要出现以下任一情况即不成立：

- train 的增量年化超额 <= 0；
- 3x 成本下增量优势消失；
- core-residual 变体的偏 IC/NW t 不再为正；
- 收益只由少数交易日或单一 symbol 贡献，且集中度无法由预注册风险预算解释。

**既有负知识**

R579 已把 `vol_trend_5_60` 作为 7 个未测纯价量因子之一做过统计筛选，结论为 reject（增量 p=0.83043092、q=0.83043092）。R663 不是在声称该因子“首次被发现”，而是在新的 K7 cash-quality baseline 下重新检验其方向是否仍可复用。若本轮不能产生正增量，应保留为 `weak_or_rejected_reuse`，不能晋升。

### 3.2 B：`ext_alt_hs300_beta_asymmetry_120d`

**身份**

```text
factor_id: ext_alt_hs300_beta_asymmetry_120d
label: HS300另类因子·HS300上行beta减下行beta（高好）
group: 扩展数据
kind: base
data_class: price
factor_version: 1
manifest definition fingerprint: sha256:e0f46a3eea784ea4b04b2a2f7da1df6d3c1fa29081f3fe44f59a9dc009c8be99
resolver definition fingerprint: sha256:703feb7f0e9b5087a4db7f9fe0f5b9a64172848501520ef3454b587c6fd0dcdd
```

**实际字段与公式**

- 扩展字段：`data/ext_data/alt_hs300_v8_cutoff_2026_11_05/timeseries/date=*/part.parquet` 中的 `beta_asymmetry_120d`。
- 使用 stock 前复权 `close` 与 HS300 指数 `000300.SH` 的日收益。
- 120 个交易日的滚动窗口；至少 20 个市场上涨日和 20 个市场下跌日。
- 分别计算条件上行 beta 与条件下行 beta，字段值为：

```text
beta_asymmetry_120d = beta_up - beta_down
```

- 窗口不足、上行/下行有效日不足或方差退化时返回 null，不填充。
- `scale_free=false`；R663 的排序必须使用横截面 rank，而不是直接跨股票比较原值。
- `pit_status=not_applicable`；`future_data_status=clear`。

**train-only 统计**

| 项 | 值 |
| --- | ---: |
| train partial IC（方向调整后） | 0.014325 |
| train partial NW t | 1.023180 |
| catalog direction | `high` |
| selected direction | `low` |
| orientation | `reversed` |
| train valid rows | 183,384 / 183,498 |
| train coverage | 0.999379 |
| train valid dates | 649 |
| train min cross-section | 278 |
| full coverage | 0.999631 |

**相关**

- 与 baseline score 的 train 日内 signed mean corr：`0.011592`。
- 与 45 个 R661A 已测组件最大平均绝对相关：`0.112848`，对象 `cf_liquidity_structure`。
- 与 R662 三轴最大相关：`0.057522`。
- 与候选 A/C 的相关：A `0.030617`，C `0.016767`。

**直接/残差用法**

- 主变体：raw 低方向，w=0.05。
- 辅助变体：逐日 rank 对 baseline core score rank 做带截距 OLS，残差再逐日 rank；w=0.05。
- 由于 catalog 方向是 `high`，本候选用 train 反向为 `low`；这个反向必须在预注册中固定，不能根据 validation/recent 回头改回 high。
- 不使用零填充；缺失的 0.06% train 行保持 null。

**可证伪假设**

> 在 K7 基线下，上行 beta 相对下行 beta 较低（更少的上行不对称）的股票在 train 内具有增量正收益；该信息不是已有 trend/liquidity/quality 组件的重包装。

失败条件：

- 原始方向 `high` 和反向 `low` 的 train partial NW t 都不能稳定为正；
- core-residual 不保留正增量；
- 收益完全被 `cf_liquidity_structure`、低成交额或已有 risk 组件吸收；
- 低方向的正 IC 只在单个市场状态下出现，不能构成可复用的横截面信号。

**既有负知识**

R634A 对 `ext_alt_hs300_beta_asymmetry_120d` 的统计结果为 weak，train 增量 IC 为 -0.0164、validation 为 -0.0473、q=0.9461。R661A 是在 K7 基线下把该轴反向为 `low`；本候选的意义是检验“方向修正后的弱复用”，不是宣称原 high 方向已被证明。

### 3.3 C：`ext_alt_hs300_holder_net_buy_count_90d`

**身份**

```text
factor_id: ext_alt_hs300_holder_net_buy_count_90d
label: HS300另类因子·重要股东90日净增持事件数
group: 扩展数据
kind: base
data_class: flow
factor_version: 1
manifest definition fingerprint: sha256:73df1642a1113da43ba4287bfd548945f195f275d536916a54d37f37f5865284
resolver definition fingerprint: sha256:23d5547b52967ef3edd89e2bb5ae6dfad761eb06162ec13cfadbd6b831b9ef9c
```

**实际字段与公式**

- 本地原始事件缓存：`data/research/r62_holder_trade/raw_all.parquet`，SHA-256 `9c6e1a1024cc9ff6e63792ea1f1c64d81b72eedd07bd6d4fea4c5aabb42d7ef1`。
- 使用字段：公告日、增减持方向、变动数量/占流通股比例、股东名称；按 symbol 和公告日聚合，计算 signed event count。
- `holder_net_buy_count_90d` 为过去 90 个自然日内的重要股东净增减持事件数（增持 +1、减持 -1）。
- 右侧边界使用严格小于当日事件的 `bisect_left` 口径，公告日当日事件不进入当日因子，避免同日事件前视。
- 无事件时源数据保留 0；缺失保持 null。`zero_policy=preserve_source_zero_no_extra_fill`。
- `scale_free=false`，必须逐日 rank。
- `pit_status=declared`；`future_data_status=clear`。

**train-only 统计**

| 项 | 值 |
| --- | ---: |
| train partial IC（方向调整后） | 0.004022 |
| train partial NW t | 0.838501 |
| catalog direction | `high` |
| selected direction | `low` |
| orientation | `reversed` |
| train valid rows | 183,498 / 183,498 |
| train valid dates | 649 |
| train min cross-section | 281 |
| train nonzero ratio | 0.142405 |
| full coverage | 1.000000 |
| zero ratio（full） | 0.857595 |

**相关**

- 与 baseline score 的 train 日内 signed mean corr：`0.153118`。
- 与 45 个 R661A 已测组件最大平均绝对相关：`0.146454`，对象 `uf_low_vol_60`。
- 与 R662 三轴最大相关：`0.035004`。
- 与候选 A/B 的相关：A `0.002734`，B `0.016767`。

**直接/残差用法**

- 主变体：raw 低方向，w=0.05。
- 辅助变体：逐日 rank 对 baseline core score rank 做带截距 OLS，残差再逐日 rank；w=0.05。
- 事件稀疏，不能因为覆盖率 100% 就把它当作连续高密度因子。
- 零值是源数据的“无事件”语义，不是缺失，不额外补零；null 不填零。

**可证伪假设**

> 在 K7 基线下，过去 90 日重要股东净增持事件数较低的股票（低事件拥挤）在 train 内获得增量正收益，且信号不是由少数公告事件或单一 symbol 驱动。

失败条件：

- 反转后的低方向 train partial NW t 不能保持为正；
- 删除最大的若干事件日或单一 symbol 后增量收益消失；
- 事件零值比例导致有效非零暴露不足，不能形成稳定横截面；
- core-residual 不提供任何增量，或完全被已有 risk/quality 轴吸收。

**既有负知识**

R575 已对 `ext_alt_hs300_holder_net_buy_count_90d` 做过扩展因子筛选，结论为 reject（train IC -0.011532、增量 p=0.000071、q=0.0021303）。R661A 在 K7 基线下将其反向为 `low`。R663 必须把该轴视为“负知识反向复用”，不是新 alpha 的既成结论。

## 4. 候选独立性与覆盖汇总

以下相关均为 train 窗、逐日横截面 Spearman rank、有效横截面 >= 30 的平均绝对相关。

| 因子 | baseline corr | 与已测组件 max corr | 与 R662 max corr | 与 A corr | 与 B corr | 与 C corr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A `vol_trend_5_60` | 0.012679 | 0.386670 | 0.272191 | 1 | 0.030617 | 0.002734 |
| B `ext_alt_hs300_beta_asymmetry_120d` | 0.011592 | 0.112848 | 0.057522 | 0.030617 | 1 | 0.016767 |
| C `ext_alt_hs300_holder_net_buy_count_90d` | 0.153118 | 0.146454 | 0.035004 | 0.002734 | 0.016767 | 1 |

结论：

- 三者之间没有超过 0.05 的相关，满足“少量独立轴”的最低要求；
- 三者与 baseline 的相关均低于 0.16；
- 三者与 R662 三轴的相关均低于 0.28；
- A 与已测组件相关最高为 0.3867，仍显著低于 R661A 的 0.85 冗余阈值，但它不是“零相关”因子，应保留 raw 和 residual 两条路径；
- B/C 是 train-only 反向轴，必须明确披露 catalog 方向与 selected direction 不一致。

## 5. R663 预注册变体设计

### 5.1 固定基线

- 评分基线：R657A `K7` / `cash-quality residual 0.25` prepared score，field `r657_k7_cq_w0p25_source_score`。
- 执行和预算基线：R659A `p10/c3`，不重估。
- 所有候选只允许使用 `direction=low/high` 的非负暴露预算；真实方向由 `sign(direction) * rank` 表达，不允许负权重。
- 不使用零填充；候选缺失时该候选在该行保持缺失。

### 5.2 单轴变体

建议固定 7 个新变体，不搜索权重：

| 变体 | 内容 | 候选权重 | 缺失策略 |
| --- | --- | ---: | --- |
| A_raw | `vol_trend_5_60` raw low | 0.05 | no_zero_fill |
| A_residual | `vol_trend_5_60` core-residual low | 0.05 | no_zero_fill |
| B_raw | `beta_asymmetry_120d` raw low | 0.05 | no_zero_fill |
| B_residual | `beta_asymmetry_120d` core-residual low | 0.05 | no_zero_fill |
| C_raw | `holder_net_buy_count_90d` raw low | 0.05 | no_zero_fill |
| C_residual | `holder_net_buy_count_90d` core-residual low | 0.05 | no_zero_fill |
| equal_raw_blend | A/B/C raw low 的可用候选等权均值，总候选预算 0.10 | 各 `0.033333` | 缺失候选从分子和分母同时剔除，不填零；空候选不形成 blend |

不增加行业、状态、持有期、止损或权重的二次网格。`0.05` 单轴 raw/residual 和 `0.10` raw blend 是固定诊断暴露预算，不是最优权重、不是校准权重、也不是生产权重；它们只用于限制候选对基线的最大影响。blend 只对当日非空候选做等权均值并同步缩减分母，缺失绝不填零；若当日没有任何候选，blend 保持缺失。不得在看到 validation/recent 后调权重，也不得把本轮结果解释为最优权重证据。

### 5.3 核心残差化口径

使用项目已有的逐日残差化语义：

```text
per date:
  candidate_rank = cross_section_rank(candidate raw)
  core_rank      = cross_section_rank(baseline core_score / 100)
  candidate_rank = intercept + beta * core_rank + residual
  residual_rank  = cross_section_rank(residual)
```

只用同日横截面，不使用前瞻收益或未来数据。baseline score 固定在 R657A prepared score，不在 R663 中重新估计。

### 5.4 无赢家规则

R663 的 train frontier 按**每个点独立判定**，不是看到某个点失败就把整条 frontier 全否。对每个点 `p` 分别检查：

```text
train_eligible(p) = (
    p.incremental_annual_excess > 0
    and p.min_fold_incremental_sharpe > 0
    and p.compounded_incremental_return > 0
)

eligible_points = [p for p in train_frontier if train_eligible(p)]

if eligible_points is empty:
    selected_variant = null
    result = diagnostic_only_no_winner
    validation_confirmation = {
        status: not_run,
        reason: no_train_eligible_frontier_point
    }
else:
    selected_variant = train-only pre-registered ordering among eligible_points
    validation_confirmation = {
        status: run,
        role: confirm_only
    }
```

因此：单个 frontier 点不满足三项正增量条件时，只排除该点；其他点仍可进入 train-only 选择。只有当所有 frontier 点都被逐点排除时，才允许 `selected_variant=null`，并将 `validation_confirmation.status` 固定为 `not_run`。不能像 R662 一样，在唯一负前沿点上机械选择一个“赢家”。validation/recent 只作后续确认或披露，不能回头改候选、方向、权重或变体。

### 5.5 全部变体的评价画像

即使只做诊断组合，也必须保留：

- 全窗/train/validation/recent 的年化绝对收益、年化超额、累计超额；
- Sharpe、超额 Sharpe、Sortino、Calmar、MDD、跟踪误差；
- 平均盈亏比、profit factor、胜率、上行/下行捕获；
- 2x/3x 成本，5x 仅作压力披露；
- symbol/industry 集中度和最大单票/单行业贡献；
- 缺失、null、零值和 coverage_limited 状态。

不能只报告单月收益、单一 Sharpe、单一 MDD 或 bootstrap。

## 6. 在新研究因子集中的登记方式

### 6.1 不修改现有冻结对象

- 不修改 `data/factor_research/sets/research_ep_gated_v1/versions/v0005.json`；R662 的 v5 保留为负知识。
- 不修改 `head.json` 的当前 watch 版本和 `active_version=null`。
- 不修改 R661A/R662 的 result、Markdown、runner 或 sidecar。

### 6.2 建议版本

建议在现有 `research_ep_gated_v1` 下建立 **R663 research-only branch version**：

```text
path: data/factor_research/sets/research_ep_gated_v1/versions/v0006.json
set_id: research_ep_gated_v1
version: 6
parent_version: 4
```

`parent_version=4` 的用意是从当前 watch 基座 v4 分支，不继承 v5 中已经诊断失败的 R662 三轴；版本号仍按 store 的现有最大版本自动递增。若不希望与 EP-gated 家族混合，也可以另建 `research_r663_incremental_v1@v0001`，但不应同时创建两套语义相同的候选集。

### 6.3 members 建议

保留 v4 的两个基座成员，再追加三个 `research_only=true`、`membership_status=watch` 的候选：

| factor_id | direction | weight | role | factor_version | 说明 |
| --- | --- | ---: | --- | ---: | --- |
| `uf_ep_roe_pb` | high | 1.5 | alpha | 1 | 从 v4 继承，不变 |
| `uf_cash_quality` | high | 0.25 | alpha | 1 | 从 v4 继承，不变 |
| `vol_trend_5_60` | low | 0.05 | alpha | 1 | R663 A |
| `ext_alt_hs300_beta_asymmetry_120d` | low | 0.05 | alpha | 1 | R663 B，train-only 反向 |
| `ext_alt_hs300_holder_net_buy_count_90d` | low | 0.05 | alpha | 1 | R663 C，train-only 反向 |

注册时必须写入 resolver 当前定义指纹，而不是 R661A manifest 的旧定义指纹：

```text
vol_trend_5_60:
  sha256:7bf7261ad4055321eca3474ded8222a3c4e5a76b75199b87e7cac6d31e1790c1
ext_alt_hs300_beta_asymmetry_120d:
  sha256:703feb7f0e9b5087a4db7f9fe0f5b9a64172848501520ef3454b587c6fd0dcdd
ext_alt_hs300_holder_net_buy_count_90d:
  sha256:23d5547b52967ef3edd89e2bb5ae6dfad761eb06162ec13cfadbd6b831b9ef9c
```

manifest 指纹仍必须写入 rationale/evidence refs，作为“候选来自哪个冻结 manifest 定义”的证明。

每个成员至少应绑定：

- R661A result SHA-256 `972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6`；
- R661A prereg SHA-256 `f89c6949a1e3ce2b5021373e642c980170e9c413beaa282578de16945235485a`；
- R662R5 result SHA-256 `5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3`，用途仅为排除 R662 轴和确认不继承其恢复预算；
- A 的 R579 reject 证词、B 的 R634A weak 证词、C 的 R575 reject 证词；
- 本审计 Markdown 及其同名 sidecar；正式冻结 R663 预注册时绑定该 sidecar，并进入 ResearchLedger。

`scope` 至少写明：

```text
research_only=true
base_score=R657A K7 cash-quality 0.25
execution_base=R659A p10/c3
r663_candidate_weight=0.05 each; raw blend total 0.10 (fixed diagnostic budget, not optimized weights)
r663_missing_policy=no_zero_fill
r663_directions=vol_trend_5_60 low;
                beta_asymmetry_120d low (train-only reverse);
                holder_net_buy_count_90d low (train-only reverse)
r663_variant_families=three raw singles; three core-residual singles; one equal raw blend
historical_pit_claim=false
survivorship_bias=acknowledged
active_version=null
```

### 6.4 head 处理

在 R663 结果未产出前：

- `active_version` 保持 null；
- `head.watch_version` 不自动切到 v0006；
- v0006 只由 R663 预注册显式引用；
- R663 结果若没有任何正 train 前沿，保持 branch-only historical record；
- 只有 train 选出的正增量变体通过 validation 确认后，才讨论更新 watch head，仍不激活、不下单。

## 7. 不选与保留项

| 项目 | 结论 | 原因 |
| --- | --- | --- |
| R661A margin / industry / inventory | 不复用 | R662R5 只有诊断负贡献或 coverage-limited 条件结论；industry 不能包装成高收益候选 |
| `ret_skew_20d` | 不选 | R249/R261 低偏度执行失败；高 train t 不足以覆盖直接失败的同方向证据 |
| `ext_alt_hs300_analyst_rating_change_20d` | 不选 | R661A state candidate；R560B/R562/R634A 已有负统计知识；不能把 posthoc state 当新轴 |
| `ext_alt_hs300_price_delay_60d` | 留作反向备选 | R209 已对 high delay 做正式组合并失败；R661A state candidate；若未来单独预注册 low 反向，可再评 |
| `ext_alt_hs300_block_trade_ratio_20d_low` | 不选 | train 有效变化日 321，非零行 23.00%，事件稀疏；不满足本轮“覆盖完整”优先条件 |
| `turnover_z_60d` | 暂不选 | 与 A 的 train 相关 0.663606；若放弃 A，可作为流动性 surprise 的替代轴 |
| `receivable_turnover_ttm` | 不选 | R584 诊断组合已拒绝，且 train coverage 0.892299 |
| `revenue_yoy_latest` / `ext_alt_hs300_dividend_ttm_cash` | 不选 | 财务成长/股息家族已有高相关组件和多次历史筛选 |
| `ext_alt_hs300_holder_net_buy_count_90d` | 选为 C，但有偏置披露 | 85.76% full rows 为零；14.24% 非零；必须保留源零值并做事件集中度披露 |

## 8. 复核边界

- 本审计没有调用 `StrategyBacktestService.run_with_evidence()`，没有生成新 manifest、收益曲线、订单或纸面目标。
- 本审计没有联网、采集、同步或启动定时任务。
- 本审计没有修改 R661A/R662/R661/R662R5 的任何冻结 JSON、Markdown、runner 或 sidecar。
- 本审计没有修改因子集 head、v5 或 active version。
- 本审计新增本 Markdown 和同名 sidecar；没有生成 ResearchLedger 记录或 result。正式 R663 预注册必须绑定本文件及其 sidecar、代码、KLINE/扩展树、prepared score 和 runtime code 的完整哈希。
- 本轮仍是固定当前 283 只 HS300 成分的诊断研究，`historical_pit_claim=false`，存在幸存者偏差，不能称为前向 OOS。
- 三个候选的 train NW t 分别只有 1.437979、1.023180、0.838501；它们是小规模探索候选，不是已证明的组合 alpha。C 还有明显事件稀疏和零值语义，不能把覆盖率 1.0 解释为连续信息密度充足。
