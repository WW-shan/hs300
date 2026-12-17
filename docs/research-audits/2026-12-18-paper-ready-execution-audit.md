# 模拟盘执行基准（paper-ready execution harness）准入审计（2026-12-18）

> 审计范围：`backend/app/custom/paper_execution/`（snapshot / service / routes）、`backend/app/strategy/paper.py` 模拟账务核心、策略安全加载（`backend/app/strategy/engine.py`、`backend/app/strategy/ai_generator.py`）、行情确认门（`backend/app/services/quote_service.py`）与盘后结算（`backend/app/jobs/daily_pipeline.py`）。
>
> **结论先行**：本审计只核对**执行机制**在 A 股日线独立股票策略上是否具备可绑定的代码与测试边界；**不证明任何策略的 alpha、收益、容量或生产可用性**。当前研究侧没有可绑定的 active 版本（见 [项目整体研究状态与模拟盘准入核对](2026-12-18-overall-research-readiness.md)）。本次审计未启动服务、未联网、未创建账户或订单、未运行收益研究或回放。

## 1. 准入结论

| 维度 | 结论 | 说明 |
| --- | --- | --- |
| 执行机制可绑定（A 股日线独立股票策略） | 是（代码 + 测试证据） | 快照冻结、代码/依赖版本指纹、T+1、费用、涨跌停/停牌顺延、持仓与敞口上限、现金预留、数据确认门、fail-closed 均有代码路径与对应测试。 |
| 策略安全加载 | 有条件（仅可信本地代码） | AST 白名单、危险引用/属性/字符串拦截、载入前复核可拦截已知逃逸；**不是进程或容器沙箱**，不应执行不受信任代码。 |
| Alpha / 收益有效性 | 否 / 未验证 | 执行 harness 不是 alpha 验证工具；研究侧 `active_version=null`，无独立前向/未观察 OOS 确认。 |
| 真实行情与容量验证 | 未覆盖 | 仍依赖真实行情源、真实涨跌停/停牌/ST/新股规则、成交额/冲击成本/部分成交、券商费用等数据验证。 |
| 生产可用 | 否 | 纯模拟盘，不接券商；无实盘下单、真实资金结算、组合级风控与容量约束。 |

**核心表述：paper-ready harness 是“执行基准（execution baseline）”，不是“alpha 已验证”，也不是“可盈利/可上生产”。代码能绑定策略并按其冻结参数在模拟仓生成委托，不等于策略有正收益、可扩容、可承受真实冲击或适合实盘。**

## 2. 执行机制核查明细

状态口径：

- **代码+测试保证**：现有代码路径有明确门控，且现有测试直接覆盖核心行为。
- **代码保证（简化模型）**：机制存在，但金融口径为简化版本，已知与真实市场存在差异。
- **已知缺口**：代码/契约明确不建模或跳过；不能把“可绑定”表述为“已覆盖”。
- **依赖真实数据验证**：需要真实行情、真实市场规则、真实容量/冲击数据或端到端运行验证，本次静态审计无法确认。

### 2.1 快照冻结与绑定前检查（snapshot / service）

- 状态：**代码+测试保证**。
- 机制：
  - `make_snapshot` 拒绝 `research_only`、`composite`、`minute_filter`、非 `stock`、非 `1d`；拒绝未知回测配置字段、`close_t`/`minute_fill`、`regime_filter`、自定义 `position_policy`、`position_sizing` 不在 `{equal, score_weight}`、非 `open_t+1` 的入场/出场成交方式，避免回测静默钳制或当前模拟仓无法表达的配置（[snapshot.py](../../backend/app/custom/paper_execution/snapshot.py)）。
  - 参数按策略 `META` 类型/范围/枚举严格校验而非钳制；`max_positions` 限制在 `1..MAX_POSITION_SYMBOLS(50)`，`max_exposure_pct` 限制在 `0..1`；费用参数有上下界。
  - 快照冻结策略 `params`、`overrides`、股票池、费用、初始资金、最大持仓数、最大敞口、仓位方式、`entry_fill/exit_fill=open_t+1`、依赖文件 SHA-256、`definition_revision`；返回 `revision=digest(snapshot)`。
  - `bind` 必须提交与预览一致的 `revision`；目标账户必须 `active`、无持仓/无待成交委托、无其他来源历史委托、初始资金与快照一致；已有成交的账户不允许改费用；存在启用的旧规则时必须显式 `disable_legacy`。绑定失败会回滚旧规则开关与账户费用。
  - `_load` 校验状态版本、账户与快照摘要；缺失的可选运行字段默认暂停；损坏或未知版本拒绝执行（并让 API 报错或列表显示不可读）。
- 测试证据：[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 中 `test_snapshot_freezes_saved_params_and_backtest_explicit_params_win`、`test_unsupported_or_silently_normalized_parameters_are_rejected`、`test_preview_revision_prevents_stale_binding`、`test_existing_rules_require_explicit_takeover_and_new_conflict_blocks`、`test_newer_or_corrupt_state_is_not_executed`、`test_missing_optional_runtime_fields_default_to_paused`、`test_concurrent_ticks_submit_once`。

### 2.2 策略安全加载与变更失效

- 状态：**代码+测试保证（受限于“非真正沙箱”）**。
- 机制：
  - `StrategyEngine._validate_file` 在 `exec_module` 前重跑 AST 安全检查（同时校验同目录 `_*.py` 依赖），读不到/读不懂时 fail-closed（[engine.py](../../backend/app/strategy/engine.py)、[ai_generator.py](../../backend/app/strategy/ai_generator.py)）。
  - `AIStrategyGenerator._validate_safety` 使用 import 白名单（polars、numpy、`app.backtest.matrix`、受控研究模块、`app.strategy.market_data`、datetime、`__future__` 及同目录依赖），拦截危险内建引用、dunder 遍历、白名单模块命名空间逃逸、字符串拼接/下标绕过等已知模式。
  - `definition_revision` 对已加载策略的 META、过滤器、信号、风控、执行后端与关键函数代码对象做递归指纹；`check_revision` 在启用、评估前与评估后都复核，并逐文件复核依赖 SHA-256。策略/依赖变更会使账户进入 `blocked` 而非继续用新代码。
- 测试证据：[test_strategy_safety_validation.py](../../backend/tests/test_strategy_safety_validation.py)；[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 中 `test_definition_revision_is_stable_across_processes_and_reload`、`test_definition_change_during_evaluation_prevents_orders`、`test_changed_strategy_pauses_instead_of_using_new_code`、`test_dependency_fingerprint_uses_original_files_not_export_serialization`。
- 限制：代码注释明确说明 AST 名单不是真正沙箱。策略仍在后端进程内 `exec_module`，仅适用于本仓库可信本地策略/AI 生成并经校验的代码；若未来运行不受信任策略，需要独立进程/容器隔离。白名单模块 `app.strategy.market_data` 允许策略读取指数/ETF 日 K，策略作者仍需自行保证不使用评估时点之后的数据。

### 2.3 T+1 可卖约束

- 状态：**代码+测试保证**。
- 机制：
  - 买入成交按 `buy_date` 写入批次；`sell_capacity` 按当前交易日现算可卖数量（`lot.date < today`）并扣除同标的 pending 卖单占用；`_fill_order` 在成交时按成交日再次复核可卖数量与更早 pending 卖单占用（[paper.py](../../backend/app/strategy/paper.py)）。
  - 风控路径在入场日不触发保护性卖出（与回测 T+1 口径一致），但记录观测峰值；退出意图先持久化，次日开盘前可补交 `next_open` 卖单。
- 测试证据：
  - [test_paper_trading.py](../../backend/tests/test_paper_trading.py)：`test_sell_requires_holding_and_t1`、`test_pending_sell_occupies_available_quota`。
  - [test_paper_t1_available_at_order.py](../../backend/tests/test_paper_t1_available_at_order.py)：`test_sell_next_day_without_rematerialize`、`test_sell_next_day_after_settle_fill`、`test_pending_sell_quota_uses_current_day_availability`、`test_api_sell_next_day_returns_200`。
  - [test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py)：`test_entry_day_sell_intent_survives_restart_and_queues_before_next_open`、`test_sell_signals_do_not_wait_for_buy_cooldown_and_no_repeated_orders`。
- 限制：只模拟股票份额 T+1；不模拟卖出资金 T+1 可取、红利税、融资融券或交易所其他结算规则。

### 2.4 费用与滑点

- 状态：**代码+测试保证（简化费用模型）**。
- 机制：
  - 默认参数：佣金双边万 2.5、佣金最低 5 元、印花税仅卖出千 1、滑点 5 bps（[paper.py](../../backend/app/strategy/paper.py) `DEFAULT_COMMISSION_PCT` / `MIN_COMMISSION` / `DEFAULT_STAMP_TAX_PCT` / `DEFAULT_SLIPPAGE_BPS`）。
  - 买入费用 `max(qty*price*commission_pct, 5)`；卖出费用在同口径佣金外再加 `qty*price*stamp_tax_pct`；滑点对买方不利上滑、对卖方不利下滑；成交价按滑点后价格计费与扣款。
  - 快照冻结三项费用，首次空账户绑定时同步到模拟账户；已有成交账户禁止改费率；`_check_account` 检测账户费用与快照不一致时暂停该绑定。
- 测试证据：[test_paper_trading.py](../../backend/tests/test_paper_trading.py) 的 `test_fees_min_commission_and_stamp_tax_sell_only`、`test_slippage_direction_adverse`；[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 的 `test_fee_drift_and_manual_orders_pause_only_managed_account`。
- 限制：模拟仓有 5 元最低佣金，文档明确回测无此下限，同费率不保证同成本/同收益；未建模过户费、经手费/证管费、券商最低/阶梯费率变化、红利税与费率政策调整；滑点为固定 bps，不随订单规模、成交额、波动率变化。

### 2.5 日线信号与次日开盘成交（无未来成交价）

- 状态：**代码+测试保证（撮合模型为开盘价 + 滑点）**。
- 机制：
  - 快照只允许 `open_t+1`；日线买卖点在当日收盘数据确认后评估，委托为 `next_open`，次日按 `raw_open` 撮合。
  - 行情服务必须确认当日收盘快照（`final_sync_done=true` 且无 `final_sync_failed`）且 `screener.latest_date()==当天`；否则等待，不用历史日线回放信号（[service.py](../../backend/app/custom/paper_execution/service.py)）。
  - `_placed_after_price_time` 阻止当日开盘后下的 `next_open` 单按当日已打印开盘价成交，也阻止收盘后下的 `close/market` 单按当日收盘价成交（[paper.py](../../backend/app/strategy/paper.py)）。
  - 入场分配按冻结的 `max_positions`、`max_exposure_pct`、`equal/score_weight`、当日账户权益与参考价计算；同一 snapshot/日期只评估一次，来源指纹保证重启不重复下单。
- 测试证据：[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 的 `test_wait_for_confirmed_current_bar_and_do_not_replay_past_signal`、`test_six_signals_are_not_truncated_or_merged_and_restart_does_not_duplicate`、`test_reserved_buys_are_counted_in_cash_and_position_limit`；[test_paper_settle_price_time.py](../../backend/tests/test_paper_settle_price_time.py) 的 `test_next_open_placed_after_open_waits_for_next_trading_day`、`test_next_open_placed_before_open_fills_same_day_open`、`test_close_order_placed_after_close_waits_for_next_close`、`test_close_order_placed_in_session_fills_same_day_close`、`test_market_order_placed_after_close_not_filled_by_close_fallback`、`test_naive_stamp_is_beijing_and_unparseable_stamp_keeps_old_behavior` 等整套时序测试；[test_paper_trading.py](../../backend/tests/test_paper_trading.py) 的 `test_settle_next_open_close_and_postpone_expire`。
- 限制：按开盘价全额成交的简化假设，忽略集合竞价队列位置、盘口深度、部分成交、VWAP/TWAP 与冲击成本；若 `market` 单盘中未撮合，`settle_day` 会以当日 `raw_close` 兜底（受 `_placed_after_price_time` 约束），这是模拟模型选择而非真实成交保证。

### 2.6 涨跌停、停牌与 ST

- 状态：**代码+测试保证（简化涨跌停/顺延模型） + 已知缺口（ST 等真实规则）**。
- 机制：
  - `limit_pct`：主板 10%；创业板/科创板（`300/301/302/688/689` 前缀）20%；北交所（`43/83/87/92` 前缀）30%；ETF 10%。`limit_prices` 股票保留 2 位、ETF 3 位小数。
  - `_fill_order` 买入价达到涨停价、卖出价达到跌停价时拒单；账户 `queue_limit_orders=false`（默认）直接 `expired` 留痕，开启后转为 `next_open` 排队并按 `MAX_POSTPONE_DAYS=3` 个交易日过期。
  - 停牌/缺行情：`settle_day` 对无当日日线 bar 的 pending 单逐交易日计顺延，超过 3 个交易日自动过期并留痕；盘中无快照的 `market` 单跳过当轮，等待后续快照或结算兜底。
- 测试证据：[test_paper_trading.py](../../backend/tests/test_paper_trading.py) 的 `test_limit_prices_by_board`、`test_limit_pct_chinext_302`、`test_limit_pct_star_689`、`test_limit_up_buy_rejected`、`test_limit_down_sell_rejected`、`test_limit_queue_default_off_rejects_immediately`、`test_limit_queue_retries_next_open_then_expires`、`test_limit_queue_fills_when_open_below_limit`、`test_settle_next_open_close_and_postpone_expire`；[test_paper_settle_price_time.py](../../backend/tests/test_paper_settle_price_time.py) 的 `test_limit_queue_intraday_waits_for_next_open`。
- 已知缺口/限制：
  - **ST 未识别**：`paper.py` `limit_pct` 注释明确写明 “V1 简化: ST 未识别 (无名称数据)”，因此 ST/*ST 5% 涨跌停限制不会被模拟。
  - `_prev_close` 缺失时（新股上市初期、数据缺口）跳过涨跌停检查。
  - 未建模新股前 N 日无涨跌幅限制、退市整理期、北交所/主板规则变更、交易所最小价位与涨跌停价取整细则、一字板实际成交概率与封单队列。
  - 停牌以“无当日日线数据”近似，无法区分真实停牌与数据缺失；真实公告与复牌节奏需真实数据验证。

### 2.7 保护性风控与最大持有天数

- 状态：**代码+测试保证（基于轮询观测点的风控）**。
- 机制：
  - 冻结 `stop_loss`、`take_profit`、`trailing_stop`、`trailing_take_profit_activate/drawdown`、`max_hold_days`（[snapshot.py](../../backend/app/custom/paper_execution/snapshot.py) `RISK_FIELDS`）。
  - 盘中 `_risk_tick` 仅在连续竞价时段运行；要求行情服务 `quote_age_ms` 在 `[0, 90s]` 且逐标的 `raw_close` 对应 `quote_ts` 在 `[0, 90s]` 内，使用不复权原始价、真实入场成交价（按除权因子换算）与观测峰值计算阈值；过期/缺失时等待新鲜行情而不下单。
  - 入场日不触发保护性卖出（T+1）；`max_hold_days` 使用仓库实际交易日序列计数，缺交易日数据会报错阻断，不以自然日替代。
- 测试证据：[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 的 `test_risk_uses_raw_prices_and_fresh_per_symbol_timestamp`、`test_stale_symbol_quote_does_not_trigger_protection`、`test_risk_thresholds`、`test_max_hold_uses_trading_bars_not_calendar_days`。
- 限制：
  - 只能按轮询快照观测，无法重放两次快照之间的价格路径；盘中跳空或轮询间隔内穿越阈值时，只能在下一次新鲜快照才发现。
  - 进程停止、行情源中断或过期期间不保证保护性退出（文档明确列为已知差异）。
  - 只有单标的止损/止盈/移动止盈与持有天数，没有组合层面最大回撤熔断、日内亏损上限、行业/风格集中度、相关性约束或波动率目标。

### 2.8 持仓上限、敞口上限与现金预留

- 状态：**代码+测试保证**。
- 机制：
  - 核心 `paper.create_order` 限制单账户持仓标的数 `MAX_POSITION_SYMBOLS=50`（仅限制新标的开仓，已有持仓加仓不受限），买入资金预检按参考价上滑点 + 佣金估算；卖出校验 T+1 可卖与 pending 卖单占用。
  - 策略层 `max_positions`（1..50）与 `max_exposure_pct`（0..1）冻结在快照中；`_daily_orders` 将已持仓与 pending 买单共同占用持仓席位，按权益、已有市值、pending 买单预留与目标权重计算容量。
  - `_reserved` 对每张 pending 买单预留 `qty*ref_price*(1+slippage)+buy_fee`；`_fill_order` 对更早 pending 买单再做资金占用兜底，避免多张 pending 买单同时穿透现金。
- 测试证据：[test_paper_trading.py](../../backend/tests/test_paper_trading.py) 的 `test_position_symbol_cap`、`test_pending_buy_occupies_cash_at_fill`、`test_qty_from_amount_floors_to_lot`、`test_create_order_rejects_bad_qty_and_insufficient_cash`；[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 的 `test_reserved_buys_are_counted_in_cash_and_position_limit`；[test_paper_auto_max_positions.py](../../backend/tests/test_paper_auto_max_positions.py) 与 [test_paper_auto_sell_cap.py](../../backend/tests/test_paper_auto_sell_cap.py) 覆盖自动跟单的席位与卖出上限。
- 限制：只有数量/敞口上限与参考价预留，没有单票市值占比、行业集中度、ADV/成交量参与率或流动性上限；次日跳空和实际开盘价与参考价差异会使预算在成交阶段被拒或部分不足。

### 2.9 数据新鲜度与收盘确认门

- 状态：**代码+测试保证（门控逻辑）；真实行情源端到端可靠性需真实数据验证**。
- 机制：
  - `ExecutionService._tick_account` 只在工作日 15:05 后处理日线信号；要求 `screener.latest_date()==当天`、`quotes.status().final_sync_done=true` 且 `final_sync_failed` 为空；否则保持 `waiting` 并给出原因（[service.py](../../backend/app/custom/paper_execution/service.py)）。
  - `QuoteService.status` 暴露 `quote_age_ms`、`final_sync_done`、`final_sync_failed`；最终同步到边界时间戳才算确认，超过重试窗口仍未确认会记录 `final_sync_failed` 并停止轮询，由盘后官方日线校正（[quote_service.py](../../backend/app/services/quote_service.py)）。
  - 盘中保护性风控逐标的检查 `quote_ts` 与 `quote_age_ms`，过期时等待；行情监控评估仅在有当日股票快照（`stock_ready`）且处于连续竞价/允许的竞价策略窗口时运行。
- 测试证据：[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 的 `test_wait_for_confirmed_current_bar_and_do_not_replay_past_signal`、`test_stale_symbol_quote_does_not_trigger_protection`、`test_risk_uses_raw_prices_and_fresh_per_symbol_timestamp`。
- 限制/待验证：
  - 真实行情供应商的停牌/复牌、快照延迟、时间戳单调性、跨日残留、节假日探针准确性与部分标的缺行情时的行为，需要真实行情环境端到端验证。
  - `evaluate_intraday` 使用监控轮次的 `enriched_today` 快照按 `raw_close` 撮合 `market` 单（并由 `stock_ready`/时段门控），函数内部不逐标的复核 `quote_ts`；真实行情下瞬时陈旧快照对即时单的影响需验证。
  - `paper_settle` 在盘后管道中是软失败（异常记入 `stage_errors` 不阻断主管道），若同步/结算失败且未重跑，账户会停留在未结算状态，需要运维监控与重跑机制。
  - 交易日历/节假日以系统配置与探针为准，真实节假日与临时休市需要验证。

### 2.10 无未来数据、无历史回放

- 状态：**执行控制层代码+测试保证；策略代码层的时点纪律需单独审查**。
- 机制：
  - 快照只允许 `open_t+1`，拒绝 `close_t`、`minute_fill`、分钟策略、叠加策略、研究模板；日线确认在收盘后并等待当日日线与收盘快照确认；过期的历史日期不补跑、不回放。
  - `_placed_after_price_time` 防止使用下单时已打印的价格；`settle_day` 对当日开盘后下的 `next_open` 单不顺延计数但留到下一交易日。
  - `next_open` 单的参考价仅用于仓位/资金预算，不决定实际成交价；实际成交价为确认后的次日 `raw_open` 加滑点。
- 测试证据：[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 的 `test_wait_for_confirmed_current_bar_and_do_not_replay_past_signal`；[test_paper_settle_price_time.py](../../backend/tests/test_paper_settle_price_time.py) 全套 8 个时序测试。
- 限制：
  - 执行层不阻止策略代码自身在 `filter`/`filter_history` 中误用未来数据；AST 白名单放行 `app.strategy.market_data`（指数/ETF 日 K）和 `polars`/`numpy`，策略作者与预注册审查必须负责时点正确性。
  - 历史回测报告/候选可能未保存策略代码版本，文档已明确“无法证明当前代码就是当年那一版”；财务/公告修订 vintage 属于数据层问题，不在执行 harness 内保证。
  - 理论上策略函数可以做任意允许计算（含本机允许导入库内的非预期时点逻辑），没有通用未来函数静态审计或隔离。

### 2.11 不可降级（fail-closed）与账户隔离

- 状态：**代码+测试保证**。
- 机制：
  - `_tick_account` 捕获任何异常后将该绑定置为 `enabled=False, status="blocked"` 并写入原因；策略/依赖变更、缺失买卖信号、账户冻结、费用漂移、外来委托、旧规则重新启用、未知状态版本均阻断执行而非降级继续。
  - `check_revision` 在评估前与出单前再次校验；绑定失败回滚旧规则开关和费用修改。
  - `routes.build_router` 用 SQLite exclusive 租约确保多进程/多 worker 只有一个执行者；拿不到租约时扩展返回 503 而不在另一进程并行执行；线程退出时不再下单（`stopping` 检查）。
  - 单个账户异常只阻断该绑定，不影响其他账户或监控告警链路；账务核心成交告警落盘失败只记录日志，不影响账务。
- 测试证据：[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) 的 `test_changed_strategy_pauses_instead_of_using_new_code`、`test_missing_signal_blocks_account_instead_of_silently_ignoring_it`、`test_fee_drift_and_manual_orders_pause_only_managed_account`、`test_newer_or_corrupt_state_is_not_executed`、`test_definition_change_during_evaluation_prevents_orders`、`test_extension_api_and_lifecycle` 等；多账户隔离见 [test_paper_trading.py](../../backend/tests/test_paper_trading.py) `test_multi_account_isolation`。
- 限制：fail-closed 需要人工检查并重新启用，不会自动修复；运维需监控 `blocked` 状态与后端日志。`paper_settle` 软失败（见 2.9）意味着管道阶段失败不会显式阻断，需要运行监控。

### 2.12 账务一致性、幂等与公司行为

- 状态：**代码+测试保证（除权数量/成本调整；现金分红不建模）**。
- 机制：
  - `fills.jsonl` 为 append-only 唯一事实源；`replay_positions` 从成交台账重放持仓与现金，`rebuild_positions` 可在中断后恢复；`settle_day` 幂等（订单状态守卫、同标的同日仅应用一次除权）。
  - 除权按 `ex_factor` 调整持仓数量与成本，保留原买入日期用于 T+1；现金分红不在因子数据中，明确不处理。
  - `daily_nav` 缺失行情持仓按成本保守估值并记录告警；盘后 `daily_pipeline` 在所有账户上执行 `settle_day`。
- 测试证据：[test_paper_trading.py](../../backend/tests/test_paper_trading.py) 的 `test_immediate_fill_cash_and_positions_consistent`、`test_committed_fill_recovers_before_next_quote`、`test_legacy_committed_order_recovered_before_cancel`、`test_partial_ledger_line_does_not_swallow_retried_fill`、`test_settle_idempotent_no_double_fill`、`test_corporate_action_adjusts_position_and_idempotent`、`test_nav_and_overview_math`、`test_round_trips_fifo_stats`；[test_paper_daily_scan_schema.py](../../backend/tests/test_paper_daily_scan_schema.py) 覆盖日线分区扩展列读取。
- 限制：现金分红、配股/增发等非除权因子公司行为、税费调整未建模；缺行情时按成本估值只是保守口径，不是可交易净值。

## 3. 仍依赖真实行情 / 容量 / 生产数据的限制

以下内容不能通过“可绑定代码”或现有本地测试推断，需要在允许时用真实行情、真实市场规则与真实容量数据单独验证：

1. **Alpha 与收益有效性**：执行 harness 不验证因子/策略收益。当前研究侧无 active 版本，固定当前 283 只成分池存在幸存者偏差，基准为 `000300.SH` 价格指数而非官方全收益指数；没有独立前向/未观察 OOS 确认（详见 [整体研究状态](2026-12-18-overall-research-readiness.md)）。
2. **真实涨跌停/ST/新股/停复牌规则**：ST/*ST 5% 未识别；新股无涨跌幅限制期、退市整理期、临时停牌、复牌、涨跌停价交易所取整、一字板成交概率均未建模。
3. **容量与流动性**：无 ADV/成交额参与率/单笔规模上限、无盘口深度与部分成交、无冲击成本曲线；固定 bps 滑点不能替代真实容量压力测试。
4. **真实行情可靠性**：需要真实行情源验证最终收盘确认、时间戳新鲜度、跨日残留、节假日探针、部分标的缺行情、行情中断/重连以及盘中 `market` 单撮合时效。
5. **真实费用与公司行为**：最低佣金 5 元与回测不一致；过户费/经手费/证管费、券商费率变化、印花税政策变化、现金分红与红利税、配股等未建模。
6. **风控路径完整性**：仅观察轮询快照，无法覆盖两次快照之间的价格路径；进程停止/行情中断期间不保证保护性退出；缺少组合级回撤熔断、行业/风格集中度与相关性约束。
7. **运维与故障恢复**：SQLite 独占租约确保单执行者，但执行进程故障时需验证租约释放与重启恢复；`paper_settle` 软失败需监控与重跑；`blocked` 绑定需人工排查。
8. **策略代码隔离**：AST 安全检查不是真正沙箱；对不受信任代码需要独立进程/容器隔离和资源限制。策略代码对未来数据的使用需策略作者与预注册审查负责。

## 4. 准入判定与边界

- **可以说的**：对符合快照闸门的 A 股日线独立股票策略，`paper_execution` 的绑定、冻结、执行时序、T+1、费用、风控、持仓/现金上限、数据确认门与 fail-closed 行为已有代码与回归测试支撑，可作为**模拟盘执行基准**。
- **不可以说的**：不能据此声称策略有超额收益、可实盘、容量充足或生产就绪；不能将“可绑定”写成“已通过研究准入”。当前研究状态仍为无 active 版本（见 [项目整体研究状态与模拟盘准入核对](2026-12-18-overall-research-readiness.md) 与 [模拟盘执行契约](../../backend/app/custom/paper_execution/README.md)）。
- 建议在另行获批前不启动模拟盘、不创建账户/订单、不激活版本；若未来进入真实前向验证，先完成无订单的只读/shadow 观察与上述容量、真实规则和运维验证。

## 5. 审计证据索引

- 核心实现：[paper.py](../../backend/app/strategy/paper.py) · [paper_execution/snapshot.py](../../backend/app/custom/paper_execution/snapshot.py) · [paper_execution/service.py](../../backend/app/custom/paper_execution/service.py) · [paper_execution/routes.py](../../backend/app/custom/paper_execution/routes.py) · [paper_execution/README.md](../../backend/app/custom/paper_execution/README.md)
- 策略加载与行情/结算：[engine.py](../../backend/app/strategy/engine.py) · [ai_generator.py](../../backend/app/strategy/ai_generator.py) · [quote_service.py](../../backend/app/services/quote_service.py) · [daily_pipeline.py](../../backend/app/jobs/daily_pipeline.py)
- 测试：[test_paper_execution_extension.py](../../backend/tests/test_paper_execution_extension.py) · [test_paper_trading.py](../../backend/tests/test_paper_trading.py) · [test_paper_t1_available_at_order.py](../../backend/tests/test_paper_t1_available_at_order.py) · [test_paper_auto_max_positions.py](../../backend/tests/test_paper_auto_max_positions.py) · [test_paper_auto_sell_cap.py](../../backend/tests/test_paper_auto_sell_cap.py) · [test_paper_settle_price_time.py](../../backend/tests/test_paper_settle_price_time.py) · [test_paper_daily_scan_schema.py](../../backend/tests/test_paper_daily_scan_schema.py) · [test_strategy_safety_validation.py](../../backend/tests/test_strategy_safety_validation.py)
- 相关背景：[项目整体研究状态](2026-12-18-overall-research-readiness.md) · [模拟盘设计文档](../paper-trading-plan.md)
- 机器可读审计记录：[2026-12-18-paper-ready-execution-audit.json](2026-12-18-paper-ready-execution-audit.json)
