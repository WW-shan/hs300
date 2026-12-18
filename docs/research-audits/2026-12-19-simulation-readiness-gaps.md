# 本地模拟前的执行缺口与信号等价审查

> 第1–5节保留初始只读审查快照，代码位置和“建议”均对应修复前状态；已完成的实现与当前限制见末尾第6节，不能继续将B1–B4当作未修复事项。

本次按 `CONTRIBUTING.md`、`docs/secondary-development.md` 和 `docs/research-standard.md` 作只读代码审查。范围是现有日线策略、模拟账户与 R714 → R768/R769 → R775 → R794 评分链的衔接；没有修改实现、运行收益或 IC、联网、启动服务、创建账户、绑定策略或生成订单。本文的测试均为建议验收项，未在本次运行。

研究证据尚未确认，不妨碍在独立、无订单的路径中观察信号。实际账户撮合应先修复下列确定性缺陷，并显式接受第二节的近似。当前 `preview` 只制作快照，`bind` 会启用跟单；不能把这两个入口等同于无订单观察。

## 1. 账户撮合前应修复的确定性缺陷

### B1. 股票涨跌停价使用 Python round，偏离现有交易所四舍五入规则

证据：`backend/app/strategy/paper.py:338` 的 `limit_prices` 直接 `round(prev_close * (1 ± pct), digits)`；同仓库 `backend/app/price_limits.py:207`、`:308` 已有 Polars/NumPy 的整数分四舍五入实现。

仅作算术核对即可构造错误成交：主板前收 5.05、跌幅 10%，正确跌停价为 4.55，Python `round(5.05 * .9, 2)` 得到 4.54。`_fill_order` 在默认 5 bps 滑点下，把原价 4.55 的卖单变成 4.5477；它大于错误下限 4.54，因而绕过跌停阻挡。另一个方向，前收 3.05 的正确涨停价为 3.36，当前函数给出 3.35，会过早阻挡买入。

最小补丁：股票价格舍入复用 `app.price_limits` 的现有算法；如需标量入口，只在共享模块增加很小的标量包装。ETF 的三位精度应单独保留其既有契约，不能机械套用股票分精度。

建议验收：

- 股票边界值 3.05、3.75、4.55、4.85、5.05 的上下限与共享实现完全一致。
- 零滑点下，前收 3.05、买价 3.35 不因错误上限被挡；前收 5.05、卖价 4.55 按现有涨跌停排队/过期设置处理，不能成交。默认滑点也覆盖后一情形。
- 保留 `test_paper_trading.py` 的普通限价用例与 ETF 三位小数用例；与 `test_price_limits.py::test_polars_and_numpy_limit_prices_use_identical_half_up_rounding` 同口径。

### B2. 缺失或无效参考价会跳过限制；历史原收也不足以证明除权日参考价

证据：`paper.py:700` 仅在 `_prev_close(...) is not None` 时检查涨跌停。`:899` 的 `_prev_close` 在缺数据、扫描异常、空值时返回 `None`，随后撮合继续；非空返回值没有 finite/正数校验。NaN 会令边界比较为假，零参考价也没有合法金融含义。`:879` 的 `read_daily_bar` 同样未校验原价为有限正数。

另一个已定位的口径缺口是 `_prev_close` 只取早于成交日的最后一条 `raw_close`。除权日的交易所参考价可能与上一交易日原收不同。现有 enriched/matrix 链已处理这一点：`indicators/pipeline.py:815`、`backtest/matrix.py:2211`，并有 `test_price_limits.py` 的除权参考价及更晚除权事件回归测试。不能只修 `None`，再把任意历史原收认作当天权威参考价。

最小补丁：在写成交和改现金前校验原价与参考价；无法证明有效限价时保留可诊断的未成交状态，明确记录缺失原因。参考价选择应复用现有当日权威限价/参考价和除权口径，校验日期，不能使用过期行情。明确无涨跌幅限制的交易日，可复用 `app.price_limits.is_no_limit_day` 与已知上市日期；不能把“参考价缺失”解释为“无涨跌幅限制”。

建议验收：

- 缺分区、缺 symbol、空参考价、NaN、Infinity、零/负参考价，以及非有限/非正成交原价，均不新增成交、不改变现金或持仓，并有可读原因。
- 有明确元数据的新股无涨跌幅限制日，遵循共享规则；元数据缺失时不能自动放行。
- 当日有效权威价、过期权威价、除权日及随后再次除权的场景，与共享规则一致；回归 `test_paper_daily_scan_schema.py`，保持混合 parquet schema 可读。
- 上述失败不应破坏订单幂等、后续有效交易日重试及排队上限。

### B3. 创建账户绕过已有费率/滑点范围校验，初始资金也未拒绝非有限数

证据：`paper.py:173` 的 `create_account` 对资金只检查数值类型和 `> 0`，未拒绝 Infinity；佣金、印花税、滑点直接 `float(...)` 入账户。`api/paper.py:36`、`:440` 的普通/批量创建请求也只有普通 float 字段。负滑点可产生有利成交价，负印花税可导致负卖出费用。相比之下，`paper.py:263` 的 `update_settings` 已限制佣金 `[0, .01]`、印花税 `[0, .05]`、滑点 `[0, 200]`；快照中的 `number` 也有 finite 检查。

最小补丁：在领域层让创建和设置更新共用简单数值校验，拒绝 bool、非有限数、非数值及越界值，在任何账户文件写入前完成验证。API 可补充相同约束，但不能只依赖 API。保留账户创建的既有幂等语义，不用新参数覆盖同 id 的既有账户。

建议验收：

- 域函数与普通/批量 API 拒绝 NaN/Infinity 资金、负/越界费率、负/越界滑点；有限合法边界被接受。
- 非法批量请求不能留下部分账户、规则或其他文件。现有 `test_paper_arena.py::test_arena_batch_create_validates_before_writing` 的原则应覆盖费用参数。
- `update_settings` 原有约束、正常默认值、同 id 幂等和快照费率漂移保护保持有效。

### B4. 损坏或未来时间戳可把委托填到已经过去的开盘/收盘

证据：`paper.py:963` 的 `_placed_after_price_time` 在时间解析失败时返回 `False`；日期与结算日不同也直接返回 `False`，没有区分更早日期与未来日期。`settle_day:1013` 据此决定能否使用当日价格。`test_paper_settle_price_time.py:175` 明确保留了坏时间戳沿用旧行为的断言：空 `created_at` 可以使用已经过去的当日开盘。

这是输入完整性缺陷，正常 API 新建委托通常不会触发。不能据此声称正常 `next_open` 缺少时间保护。

最小补丁：解析失败的订单隔离为未成交并记录原因；有效时间戳按完整北京时间与该结算价格时刻比较，包括未来日期。保留无时区合法时间戳按北京时间解释的约定。不要为损坏时间戳静默补造一个更早时间。

建议验收：

- 原有空时间戳“照旧成交”断言改为明确未成交，说明兼容行为变化；坏 `queued_at` 同样覆盖。
- 未来日期委托、当日开盘之后委托不能使用更早开盘；收盘后委托不能使用已过去收盘。
- `test_paper_settle_price_time.py` 已有的正常盘前/盘中/盘后、ETF market 转换、自动规则、排队时间、无时区合法时间用例全部保留。

## 2. 需要界定的近似与历史数据限制

| 项目 | 实际能力与边界 | 本地阶段的处理 |
| --- | --- | --- |
| ST 与历史板块涨跌幅 | `price_limits.price_limit_pct` 已按日期处理：主板 ST 在 2026-07-06 前为 5%，此后 10%；创业板改革日前后的规则也已实现。`paper.limit_pct` 仍只看板块，不接日期/风险名称。 | 不能把“ST 当前都应 5%”列作本轮缺陷。若扩展历史撮合，接共享日期规则，并需要当时风险状态；当前名称不能伪造历史 PIT 状态。现有 paper_ready anchor 已排除 ST。 |
| 最低佣金 | `paper.buy_fee`/`sell_fee` 已实现每笔最低 5 元，印花税仅卖出收取，`test_paper_trading.py` 已覆盖。回测现有按成交额比例收费，没有同样的最低 5 元。 | 同费率不代表同净收益。将其作为已知成交模型差异，不为强求收益相等删除最低佣金或改写冻结研究结果。费用入参验证属于 B3。 |
| next_open 记账时刻 | 正常下单时间保护已存在。日线 next_open 在盘后结算时按原始开盘价记账；`evaluate_intraday` 只处理 market 单。 | 可用于接受该约定的盘后本地模拟，但新仓在实际开盘至盘后之间未进入账户盘中状态，不能声称具有完整盘中路径等价。尤其不能据此重放入场当日盘中最高价以改进 trailing stop。 |
| 成交与流动性 | 现有固定 bps 滑点、整笔撮合；没有盘口深度、ADV 参与率、部分成交或市场冲击模型。日线读取也未以成交量证明每笔单都能成交。 | 明示近似。R799 脚本自身已排除 impact/partial fill/intraday path 等变化，不能把该压力审计解释为这些能力已通过验证。 |
| 历史池/财报/行业与名称 | 冻结研究池存在幸存者偏差；财报 `financial_pit_date` 对不可信公告日采用法定期限加缓冲重建；当前行业/名称不能替代真实历史状态。 | 保留来源、缺失和替代标识。历史信号一致只证明复现既有口径，不能消除这些限制，也不能把固定研究池带入产品的官方动态 HS300 来源。 |

历史 ST 缺失数据和盘中近似，不妨碍先做无订单信号比对。若要扩展为声称历史真实成交的重放，才必须满足对应数据与撮合验收。

## 3. 已实现，直接复用

| 能力 | 现有位置/覆盖 |
| --- | --- |
| 日期化涨跌幅、交易所半入舍入、无涨跌幅限制、有效日期权威限价 | `backend/app/price_limits.py`；`test_price_limits.py` 覆盖 ST 制度变化、302 前缀、无涨跌幅限制、过期行情、除权参考价。B1/B2 应接入这条链。 |
| 正常委托时间保护 | `test_paper_settle_price_time.py` 有 9 个测试函数，覆盖盘前/开盘后 next_open、queued_at、ETF、自动规则、收盘价格等；B4 只修坏时间戳/未来日期缺口。 |
| T+1 与跨日可卖数量 | `test_paper_t1_available_at_order.py` 已覆盖不重物化持仓时的次日卖出、结算后成交、待卖额度和 API 路径。无需重建 T+1 模型。 |
| 跟单快照、参数与代码冻结、费用漂移保护、幂等与重启 | `backend/app/custom/paper_execution/{snapshot,service}.py` 和 `test_paper_execution_extension.py`；包括不截断信号、待买现金/槽位、数据确认、版本变化暂停、进程租约、风险行情新鲜度等。 |
| 引擎与矩阵策略 | `StrategyEngine`、`StrategyDataContext`、`MatrixStrategyPipeline`、`FactorRankResearchMatrixStrategy` 及现有 DataStore/Repository/enriched。二次开发文档中的目标策略接口不能当作已存在 API。 |
| 最低佣金、印花税和费用快照 | 直接保留当前纸面账户实现；修创建参数验证即可。 |

`paper_execution.service.ExecutionService.preview:100` 只调用 `make_snapshot`，没有求分或评估信号。`bind:157` 写入 `enabled=True`；后续 `_tick_account` 调 `engine.run`，`_daily_orders` 最终经 `_submit` 调 `paper.create_order`。绑定后再关闭不能充当无订单观察。当前也没有单独暴露的无订单评分观察运行模式。

`factor_rank_research` 带 `research_only=True`，现有快照入口会拒绝研究模板。这是正式跟单入口的能力边界；并非禁止在独立本地只读评估中复用同一个矩阵策略。快照入口没有替代研究 ledger 的全套 active/evidence 审核，不应虚构这层保护。

## 4. 最小历史信号等价方案

第一步只验证已有研究评分与现有引擎的接线，使用本地固定输入，不计算收益/IC，不连接账户、bind 或订单函数。保持冻结 runner 与结果字节不变，复用现有 helper，而不是再写一个经济公式：

1. 以 R714 修正财报链为基准，沿用 `research_r714_financial_correction_replay.py::_score_panel`/`_prepare_loaded`、R657A `materialize_cash_quality_scores`、R768/R769 的 `combine_*`、R775 `blend_scores` 和 R794 `asset_blend_score`/`build_scores`。R711 与 R787 的原始因子加工也复用其既有实现。
2. 将同一批已准备好的 `MarketDataMatrix` 放入已有 `StrategyDataContext.market`，通过现有矩阵策略/引擎路径评估。参考 `R714.strategy_entry_impact` 已有逐日掩码比较，以及 `test_paper_execution_extension.py:401` 已有的引擎/回测入口信号比较方式。此步证明引擎接线一致，不代表独立实时输入已等价。
3. 固定逐日 symbol 轴、有效池、行业映射和参数，依次比较原始复合分、有效/空值掩码、矩阵最终分、entry/exit mask、top20 边界与同分顺序、行业 c3 后的候选集合。数值容差应与现有 float32 口径一致，离散掩码及候选集合必须完全相等。不能只比较相关系数或某日名次。
4. 下一小步才是单一 `as_of` 输入装配：截断本地已有源数据到该时点，调用相同 helper，保持同一公告生效/宏观状态/残差回归口径，对固定截点作 prefix invariance。无未来行时分数和掩码应相同；缺源报出具体缺失原因，不零填，不用当前资料伪造历史资料。

有三处容易在衔接时改变策略：

- R657A 的 K6/K7 EP 门控、核心 fallback 和现金质量残差都有既定实现。其历史残差解释变量是 `core_score / 100`；重写为 `rank(core_score)` 会改变策略，不能再称等价。
- R775 的两个子分仅一个有效时使用有效子分，两者都缺失时保留空值；R794 资产周转缺失时沿用 R775。保持这些缺失分支。
- `backtest/matrix.py:3978` 的 `build_matrix_score` 会对该日输入做最终 min-max 归一化，并对无效位置置零。原始复合分不能直接替代最终分。`factor_rank_research.py:308` 的 c3 是每天候选集行业上限，不是持仓组合层面始终最多同行业 3 只。

### enriched 确实缺少的输入

本次只读检查了本地 `data/kline_daily_enriched/date=*/part.parquet` 的全部 2,166 份 schema（2018-01-02 至 2026-12-07），列集合完全相同：

```text
symbol, date, open, high, low, close, volume, amount,
raw_close, raw_high, raw_low, turnover_rate,
consecutive_limit_ups, consecutive_limit_downs, quote_ts
```

这是落盘 schema；`indicators/pipeline.py:135` 声明的技术指标可由现有管线计算，`name/total_shares/float_shares` 可由 repository 接入。不能把“未落盘”一概当成“系统不会算”。但 `ScreenerService.build_strategy_context:476` 的当前 enriched/history 装配没有自动调用上述研究分数链，下列研究输入确实需要按现有 helper 额外装配：

| 环节 | 必要字段/状态与现有来源 | 与 enriched 的关系 |
| --- | --- | --- |
| R578/R654 的 13 个核心因子 | `ext_alt_hs300_dividend_yield`、`fund_holding_ratio_low`、`holder_top10_share_chg_qoq`、`holder_top10_share_chg_yoy`、`lhb_event_count_20d_low`、`lhb_inst_net_buy_ratio_20d`、`short_ratio_low`、`idio_vol_20d_low`、`idio_vol_40d_low`、`idio_vol_60d_low`、`vol_of_vol_20d_low`、`vol_of_vol_60d_low`、`cs_spread_60d`。除第一项完整书写外，其余字段同样具有 `ext_alt_hs300_` 前缀；来源是现有 extension-factor 存储/加载链。 | 全部不在上述 schema，不能仅凭 OHLCV 推得持仓、龙虎榜、融券或分红字段。部分价格类因子也应复用原定义/窗口。 |
| 核心宏观门控 | R578 `load_confirmed_pairs` 中固定配对需要的宏观时间序列、R576 `state_frame` 的 `_state_<macro_id>`，以及 `_support_<factor_id>`、`_active_<factor_id>`、`_n_active`、fallback。`R576.MACROS` 包括货币、PMI/CPI/PPI、Shibor、期限利差及市场状态字段；所需子集由冻结 pairs 决定。 | 不在 enriched；不能仅把 13 个因子等权平均当作原核心分。沿用状态拟合/时点规则。 |
| R654/R657A EP 与现金质量 | R632B `build_work_panel` 通过现有 `load_fundamental_snapshot`/`attach_fundamental_factors`/DSL 生成 `uf_ep_roe_pb` 与 `uf_cash_quality`；依赖 `roe_latest`、`pb_latest`、`ocf_ni`、`accrual` 及各自公告生效日期。随后产生 `_core_numerator`、`_core_denominator`、`core_score`、`_n_active`、`_fallback`、EP/现金质量横截面 rank 与残差。 | 原始财报、公告日期和这些派生列均不在 enriched。复用 `backtest/fundamentals.py`，不再实现一份财报或 TTM 管线。 |
| R711 十大股东留存 | `_holder_panel` 明确要求 `symbol, period_end, announce_date, holder_rank, holder_name`，并检查连续季度完整十人名单、公告严格早于评分日和报告新鲜度。原 helper 从 `data/research/r87_sina_holder_full/` 加载。 | 缺少上述股东字段及留存因子。原 runner 的研究池 hash 与 2026-11-05 cutoff 是冻结边界，不能直接声称它已覆盖未来观察日或新池。 |
| R787/R794 资产周转 | 现有 `r787.raw_factor` 使用 `revenue, total_assets, period_end, announce_date, balance_announce_date`，连续季度构造 TTM 收入和年同比平均资产；另需 `industry_l1` 排除金融行业，再作公告生效/asof join，得到 `asset_turnover_ttm`。 | 财报、日期、行业与资产周转因子均不在落盘 enriched；行业需沿用研究映射，当前映射不能冒称历史 PIT。 |
| 矩阵信号选择 | 复合 score 列、有效 symbol/date 轴、`industry_by_symbol`、top20/c3 参数，以及 strategy 所需的 `valid/universe`。 | 部分市场轴由已有矩阵提供；复合 score 和研究行业/池口径不会由普通 enriched 自动产生。 |

对当前冻结输入进一步核对：`r577a_pair_level_gate_amendment_result.json` 的 73 个固定配对实际使用以下 18 个宏观字段，其 `_state_<id>` 均需由原状态函数生成，全部不在上述 enriched schema：

```text
ah_premium_chg_1m, ah_premium_z, cpi_yoy, hs300_turnover_z,
hsciei_mom_20d, hsi_mom_20d, hsi_rel_hs300_20d, m1_m2_scissors,
m2_yoy, margin_safety_z, market_breadth_above_ma20, market_trend_score,
nh_nl_diff_20d, nh_nl_diff_z, pmi, qvix_z_252, shibor_3m, shibor_tightness_z
```

现有本地数据足以做多大范围的复现，应由逐源可用性清单决定。若某一观察日缺少尚未采集的股东、宏观或财报公告资料，记录该日不可计算即可；不把历史复现失败误归因为需要重建整个数据源、评分、因子或回测框架。

## 5. 建议交付顺序与完成证据

先由维护者复审 B1–B4 的具体范围，再作小补丁及上述聚焦用例；正常时序、T+1、混合 schema、快照和幂等用例作为回归保护。之后先提交本地历史信号等价报告，逐项列出输入 hash/日期、缺源、数值差异及离散掩码差异，再单独决定无订单前向观察与账户模拟。

本次交付仅此审查文档。验证限于源码/测试阅读、全部 enriched schema 元数据核对和价格舍入的纯算术核对；未宣称任何新测试通过、收益结论、研究状态变更或模拟账户运行结果。

## 6. 实现接续与当前结论

以下记录初始审查之后的修复，保留上文的复现依据，不改写冻结研究。

- 提交96151ea1完成B1–B4：共享半入舍入和日期化限价、有限正成交/参考价、当日除权参考价、创建参数校验及损坏/未来委托时间保护。
- 提交c3271038修复两个历史组合撮合路径的受阻退出和末端倒置卖出。未成交持仓单列估值，不能回填成更早的真实卖出；主代理164项后端和52项包回归通过，独立48项终态测试通过。独立非组合候选路径不在修复范围。
- 提交f999e8fd将无法完整核验的公司行动记录为corp_action_pending，不从除权因子推断股数或现金；事件日起净值暂停定版，资产/收益标为估算。主代理纸面账户及限价相关342项测试、前端9项测试和最新构建通过；独立复核无阻断。未进行浏览器人工检查或真实账户运行。

pending不是完整权益结算：原始来源缺登记日、到账日、上市日、税款及配股证明，当前不自动解封。最低佣金、盘后记录next_open、整笔成交和无盘口/冲击模型等近似仍在；R799只是冻结成交的ADV与执行统计，不是这些近似已消除的证明。

输入依赖按所选候选拆分：R714静态对照关闭宏观与EP，fallback为真且n_active为0，不需要加载上文18个宏观状态来决定静态评分；现金质量及核心扩展字段仍需要原链装配。R775的K6/K7腿则确实依赖其冻结宏观配对；不能把R714与R775混写成完全相同的宏观依赖。原训练中位数校准的历史可见性，必须与冻结复现分开解释。

现已完成[原283全轴评分复现与五截点实际引擎信号等价](2026-12-19-r802-signal-equivalence-preflight.md)：R714/R775及R768/R769各七窗冻结哈希精确匹配，五截点28个评分阶段、entry/exit、候选顺序、分数和信号ID一致；主代理独立复跑同报告SHA，12项测试通过。这不是1093日引擎逐日全检，也不是历史PIT或paper迁移完成。

另已确认R775/R794实际经R715→R654→R576调用全训练期median，f1/f2及f3早期使用后续观测；R707严格过去阈值未接入原链。下一步须另立最小宏观修正版，并与末端执行影响分轴冻结测量：末端影响固定原评分与成员，宏观影响固定撮合与成员，分别解释为条件性影响，不扩成完整2×2收益网格。R802仍无正式预注册或新收益；四单元在正式冻结前明确R775版本，两种池使用同一定义，冻结后不得静默替换。下一步顺序和模拟建议以[全项目复核](2026-12-19-whole-project-research-and-simulation-readiness.md)及[研究目标](../research-goal.md)顶部为准。本次未启动服务、前向采集、定时任务、账户、策略绑定、订单或active版本。
