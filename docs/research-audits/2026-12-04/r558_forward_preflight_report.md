# R558 前向纸面验证预检报告（只读）

生成日期：2026-12-04  
范围：只回答 Q1（其他前向链路）、Q2（publish 语义）、Q3（实时因子可算性）。未启动回测、research runner、paper/execution/guardian 写入路径，未修改仓库文件。

## 结论摘要

- **Q1：不存在另一条已实现的“前向/纸面/影子”链路同时接受 `research_only` 与 `position_sizing="policy"` / `position_policy`。** `paper_execution` 同时拒绝两者；`paper_auto`/`paper_watch`/`monitor` 不拒绝 `research_only`，但没有组合波动目标仓位；`guardian` 不拒绝 `research_only`，但内部回测配置没有 `position_policy`；`screener`/`strategy.run` 拒绝 `research_only`。唯一同时支持两者的是 `api/backtest.py::strategy_run` 的**历史回测**接口，不是前向/纸面执行。
- **Q2：publish 会把磁盘策略文件中的 `research_only` 由 `True` 改为 `False`，然后热重载并登记策略库；它使策略进入公开列表、可 run、可监控，但本身不生成订单或纸面目标，也不是“生产启用”。** 没有专门的 unpublish 端点；发布端点不可反向调用，只能通过更新源码或手改文件再 reload 翻回 `True`。
- **Q3：6 个 `uf_*` 公式都能被标准因子 DSL 解析，`rank`/`ts_mean`/`ts_max`/`ts_std`/`ts_delay`/`if_else` 都有真实实现；2 个 `cf_*` 复合因子的全部成员都在标准因子注册表中。** 但 R558 在**实时矩阵链路**上仍然算不出：财务因子列（`accrual` 最先触发）没有在 `StrategyEngine`/`ScreenerService` 的实时路径中附加，`matrix_feature` 会抛 `ValueError: unsupported matrix feature: accrual`。

---

## Q1 是否存在其他能承载 `research_only` + 波动目标仓位的前向链路？

### 1.1 `backend/app/strategy/paper.py` 与 `backend/app/custom/paper_execution/`

`backend/app/strategy/paper.py` 本身是虚拟账户/订单/撮合/台账域，不接收策略定义，也没有 `research_only` 判断：

- `paper.create_order()`：`backend/app/strategy/paper.py:368-467`，创建并校验订单（账户状态、T+1、手数、资金等）。
- `paper.evaluate_intraday()`：`backend/app/strategy/paper.py:815-838`，盘中即时单撮合。
- `paper.settle_day()`：`backend/app/strategy/paper.py:950-1030`，next_open/close 单盘后结算。
- `paper.save_order()`：`backend/app/strategy/paper.py:353-355`，写 `data/paper/accounts/<account>/orders/order_*.json`。
- `paper._append_fill()`：`backend/app/strategy/paper.py:606-609`，向 `fills.jsonl` 追加成交。

策略级别的入口在 `backend/app/custom/paper_execution/`：

- `ExecutionService.preview()`：`backend/app/custom/paper_execution/service.py:100-118`，调用 `make_snapshot()`。
- `ExecutionService.bind()`：`backend/app/custom/paper_execution/service.py:120-182`，写扩展绑定状态并可能同步账户费率。
- `ExecutionService.tick()` / `_tick_account()`：`backend/app/custom/paper_execution/service.py:214-320`，按交易日收盘数据评估策略。
- `ExecutionService._submit()`：`backend/app/custom/paper_execution/service.py:337-376`，最终通过 `paper.create_order()` 下单。
- `ExecutionService._save()`：`backend/app/custom/paper_execution/service.py:61-66`，写 `data/user_data/extensions/paper_execution/<account>.json`（策略快照、检查点、事件、风控状态）。
- `make_snapshot()`：`backend/app/custom/paper_execution/snapshot.py:119-287`，这是 paper 策略入口真正接受的“策略定义”：
  - 必须是 `StrategyEngine.get(sid)` 能返回的 `StrategyDef`；`definition_revision()` 读取 `meta`、`basic_filter`、`entry_signals`、`exit_signals`、`filter_fn`、`filter_history_fn`、`matrix_strategy.compute_signals`、`execution_backend`（`snapshot.py:97-116`）。
  - **显式拒绝 `research_only`：`backend/app/custom/paper_execution/snapshot.py:134-135`**（异常文案包含“研究模板”）。
  - **显式拒绝 `position_sizing` 不是 `equal`/`score_weight` 或存在 `position_policy`：`backend/app/custom/paper_execution/snapshot.py:156-159`**。
  - 还拒绝 `composite`/`minute_filter`（同 L134-135）、非 A 股（L136-139）、非日线（L148-149）、非 `open_t+1`（L160-162）、自定义仓位策略（L156-159）。
  - 支持 `matrix_native`：`snapshot.py` 没有拒绝该后端；`service.py:278-300` 对 `matrix_native` 明确跳过信号列检查并调用 `engine.run()`；README 也写明支持 Polars/历史策略/`matrix_native`。
  - 但 `make_snapshot()` 的 snapshot 字典（`snapshot.py:268-286`）不包含 `hs300` 字段；如果从 `config` 传入 `hs300=true`，该配置会被丢弃，paper 不会按 HS300 名单约束。R558 研究 runner 实际使用 `hs300=False` 和显式 `symbols`（`scripts/research_r558_ready_parameter_mc.py:393` 与 `scripts/research_r557_ready_cash_safety_confirmation.py:282-310`），paper 若仅按 `strategy_id` 绑定会变成全市场，不能复现 R558 的固定 300 只股票池。
- `backend/app/custom/paper_execution/routes.py::build_router()`：`routes.py:51-157`，只暴露 `GET /bindings`、`GET /state`、`POST /preview`、`PUT /binding`、`POST /enabled`（`routes.py:129-155`），没有删除绑定的端点；因此 `paper_execution` 的绑定状态只能暂停，不能通过 API 完整回滚，paper 订单/成交仍留在账户台账中。

### 1.2 `backend/app/api/paper.py` 是否暴露 research_only？

`backend/app/api/paper.py` 没有策略定义列表接口，只有账户、手工订单和旧自动规则：

- `GET/POST/DELETE /api/paper/accounts`、`GET /api/paper/account`：`api/paper.py:94-135`。
- 手工订单 `/api/paper/orders`：`api/paper.py:174-207`。
- 自动规则 `AutoRuleModel`：`api/paper.py:381-391`；`POST /api/paper/auto_rules`：`api/paper.py:400-408`；`paper_auto.validate_rule()` 只检查字段形状（`backend/app/strategy/paper_auto.py:45-71`），**不检查 `research_only`，也不检查策略是否存在**。
- 因此 API 层没有把 `research_only` 暴露成可选择策略列表，但旧 `auto_rules` 的 `match_id` 可以填入任意策略 ID；真正执行时在 `paper_watch.sync()` 只做 `strategy_engine.get(sid)`（`backend/app/strategy/paper_watch.py:80-119`，尤其是 L98-99），也没有 `research_only` 过滤。该旧路径没有 `position_policy` 支持：`paper_auto._sizing_qty()` 只支持 `fixed_amount` / `pct_equity`（`backend/app/strategy/paper_auto.py:159-171`）。

### 1.3 逐个列出真实存在的前向/纸面/影子/实时/监控/筛选入口

| 入口（文件 + 函数 + 行号） | 接受 `research_only`？ | 支持 `position_sizing="policy"` / `position_policy`？ | 写盘与回滚 |
|---|---|---|---|
| `backend/app/custom/paper_execution/snapshot.py::make_snapshot()` L119-287；`service.py::ExecutionService.preview/bind/tick` L100-182 / L214-320 | **否**：L134-135 显式拒绝 | **否**：L156-159 显式拒绝 `position_sizing` 非 equal/score_weight 或 `position_policy` | `bind()` 写 `data/user_data/extensions/paper_execution/<account>.json`（`service.py:61-66`、L173）；`tick()`/`_submit()` 生成 paper 订单（`service.py:337-376`、`paper.py:353-355`、L606-609）。无删除绑定 API（`routes.py:129-155`）；只能暂停，paper 订单/成交不可自动回滚。 |
| `backend/app/services/quote_service.py::QuoteService._evaluate_monitors()` L1440-1648 | **是（间接，未检查）**：监控引擎 `_match_strategy` 没有 `research_only` 判断；`paper_watch_events` 只按合成规则来源分流（L1545-1548） | **否**：只把 `rule_events` 喂给 `paper_auto.on_rule_events()`（L1624-1630）；后者只有 fixed_amount/pct_equity | 写 `alerts.jsonl`（`alert_store.append_many` L1551-1555）；通过 `paper.evaluate_intraday()`/`paper_auto.on_rule_events()` 生成 paper 订单（L1624-1630）；订单/成交不可自动回滚 |
| `backend/app/strategy/paper_auto.py::validate_rule/create_auto_rule/on_rule_events` L45-71 / L106-115 / L210-260；`backend/app/strategy/paper_watch.py::sync` L80-119 | **是（未检查）**：`validate_rule` L45-71 无 `research_only`；`paper_watch.sync` L98-99 只 `engine.get()` | **否**：`_sizing_qty()` L159-171 只有 `fixed_amount` / `pct_equity` | `create_auto_rule()` 写 `data/paper/accounts/<account>/auto_rules/<rule_id>.json`（`paper_auto.py:106-109`）；`on_rule_events()` 通过 `paper.create_order()` 写订单（L210-260）；`DELETE /api/paper/auto_rules/{id}` 可删规则（`api/paper.py:421-427`），但订单/成交不删除。 |
| `backend/app/strategy/monitor.py::MonitorRuleEngine._match_strategy()` L1209-1462；`evaluate()` L604-737 | **是（未检查）**：L1225-1234 直接 `strategy_engine.get(sid)`，没有 `research_only` 判断 | **否**：L1330-1338 只调用 `engine.run()`；没有仓位/资金/组合波动目标 | 规则本身由 `api/monitor_rules.py::save_rule()` L278-363 持久化到 `data/user_data/monitor_rules/*.json`（`monitor_rules.save_one` L361）；策略结果只写内存 `_building_strategy_results`（L1348-1361），不生成 paper 订单/纸面目标。 |
| `backend/app/backtest/guardian_runtime.py::run_guardian_runtime()` L94-183；`_check_one()` L337-513；`_evaluate_windows()` L516-626 | **是（未检查）**：L349-355 只 `strategy_engine.get()` | **否**：`_evaluate_windows()` L535-544 的 `StrategyBacktestConfig` 没有 `position_sizing`/`position_policy`，默认 `equal` | `GuardianStore` 写 `data/user_data/strategy_guardian/<strategy_id>.json`（`guardian_store.py:98-102`、`append_check` L173-183、`set_status` L185-202）；run 写 `data/research/guardian/runs/<run_id>/`（`mining_jobs.py:124-137`）；`POST /{strategy_id}/drop` 可删除 profile（`api/guardian.py:182-191`），run 记录保留；无订单/纸面目标。 |
| `backend/app/api/screener.py::strategies()` L475-504；`run_preset()` L545-590；`run_all` 相关 L1032-1052 | **否**：`strategies` L488-490 跳过；`run_preset` L568-569 显式拒绝；L1037/L1049 过滤 | **否**：筛选器没有 `position_policy` 入口 | 只读筛选/结果缓存，不是前向纸面执行；不生成 paper 订单。 |
| `backend/app/api/strategy.py::run_strategy()` L380-425 | **否**：L383 调用 `_get_public_strategy()`，后者 L56-63 对 `research_only` 返回 404 | **否**：`engine.run()` 无仓位策略参数 | 只读策略结果；不生成 paper 订单。 |
| `backend/app/api/backtest.py::strategy_run()` L428-496 | **是（未检查）**：函数内没有 `research_only` 判断，直接 `make_worker_task("backtest", ...)`（L484） | **是**：`position_sizing="policy"` 校验 L443-451，配置透传 L470-472 | 历史回测写入 `data/backtest_runs/<run_id>.json`（`backend/app/backtest/strategy.py::run_with_evidence` L1442-1509，保存 L1503-1509）；这不是前向/纸面入口，不生成 paper 订单/纸面目标。 |
| `backend/app/api/backtest.py::walkforward_stream()` L1337-1365；`optimize_robust_stream()` L1140-1168 | **是（未检查）**：二者无 `research_only` 判断 | **否（实际不可用）**：`_OPT_BT_FIELDS` L1019-1024、`_opt_backtest_kwargs()` L1047-1063 只传 `position_sizing`，不传 `position_policy`；若传 `position_sizing="policy"`，`_resolve_position_policy()` L721-735 会因 `position_policy` 为空而失败 | 历史滚动回测，不是前向纸面；不生成 paper 订单。 |
| `backend/app/backtest/mining_runtime.py::run_mining_runtime()` L835-855；`backend/app/api/mining.py::_validate_selected_strategies()` L848-863 | **否**：L847-850 / L853-856 显式拒绝 `research_only` | 不适用（挖掘/研究） | 挖掘 run 写 `data/research/mining/runs`；不是前向纸面执行。 |

补充：在 `backend/app/` 未发现名为 `shadow` 的执行引擎；`research_windows.py` 的“forward”只是标签/收益计算，不是执行入口。`api/lab.py` 只是守护/挖掘的只读聚合视图。

### 1.4 Q1 结论

**没有其他已实现的“前向/纸面/影子”链路能同时承载 `research_only` 和 `position_sizing="policy"` / `position_policy`。** 旧 `paper_auto`/`paper_watch`/`monitor` 虽不拒绝 `research_only`，但没有组合波动目标仓位；`guardian` 没有 `position_policy`；`screener`/`strategy.run` 拒绝 `research_only`。唯一同时接受两者的入口是 `api/backtest.py::strategy_run()` 的**历史回测**（写 `data/backtest_runs/<run_id>.json`），它不产生纸面订单/纸面目标，不能替代前向纸面验证。

---

## Q2 `backend/app/api/strategy.py` 的 publish 翻转语义

### 2.1 精确定位

- `_set_meta_bool_field()`：`backend/app/api/strategy.py:711-734`，纯文本改写 `META`，不执行代码；有该字段则替换 `True`/`False`，没有则插入（L711-734）。
- `publish_ai_strategy()`：`backend/app/api/strategy.py:1365-1404`。
  - 只允许 AI 来源：`s.source != "ai"` → 400（L1379-1380）。
  - 只有当前仍为 draft（`research_only=True`）才能发布：L1381-1382。
  - 读取磁盘文件：`previous_code = path.read_text(...)`（L1387）。
  - **改写磁盘文件：`path.write_text(_set_meta_bool_field(previous_code, "research_only", False), ...)`（L1388）**。
  - 热重载并确认 `loaded.meta.get("research_only")` 已为 false（L1390-1394）；验证失败恢复 `previous_code` 并再次 reload（L1395-1398）。
  - 成功后 `_invalidate_strategy_runtime(request)`（L1400）和 `strategy_pool.register(sid)`（L1402-1403）。

### 2.2 翻转后的可见性和 paper 可用性

- **进入公开列表：会。** `StrategyEngine.list_strategies(include_research=False)` 在 `backend/app/strategy/engine.py:678-689` 过滤 `research_only`；`api/strategy.py::list_strategies()` L334-365 默认 `include_research=False`（`api/strategy.py:339`、L349-351），`api/screener.py::strategies()` L488-490 也跳过 `research_only`。改为 false 后，这些列表都会返回该策略。
- **可被 paper 调用：对 R558 仍然不行。** `publish` 只解除 `paper_execution` 的第一道门 `snapshot.py:134-135`；R558 还使用 `up_vol_target_14`，会在 `snapshot.py:156-159` 被 `position_policy` 拒绝。对没有自定义仓位策略的普通策略，publish 后才可能进入 paper 的 `preview/bind`；R558 仍卡在第二道门。
- 另外，publish 只对 `s.source == "ai"` 生效（L1379-1380）；R558 位于 `data/strategies/ai/`，`StrategyEngine` 按路径把 `/ai/` 设为 `source="ai"`（`backend/app/strategy/engine.py:510-516`），所以发布端点会接受它的 AI 来源。

### 2.3 是否可逆

- **没有专门的 unpublish 端点。** `grep` 只存在 `POST /{strategy_id}/publish`（`api/strategy.py:1365`），不存在反向路由；再次调用 publish 会因 L1381-1382 报“该策略已是公开状态”。
- 可通过通用代码保存/更新路径翻回：`save_strategy_code_core()` 只在 `create`（或 legacy AI 保存）时强制 `research_only=True`（`api/strategy.py:897-901`）；`update` 路径（L877-881、L895-904）会按提交的代码写入，若代码中的 META 为 `research_only: True`，则可以把已发布策略重新变为草稿。也可直接修改源文件后 reload；但这都不是 publish 端点的反向语义。
- publish 成功没有自动备份/回滚文件；验证失败时才会 `_restore_strategy_file`（L1395-1398）。

### 2.4 是否等于“生产启用”？

**不等于。** `publish_ai_strategy()` 只做三件事：改写策略源文件 META、`engine.reload()`、登记 `strategy_pool`（L1388-1403）。没有调用 `paper.create_order()`、没有写 paper 目标、没有创建 active version、没有启动回测/execution。函数 docstring 也只说“进入公开列表、可 run、可监控”（L1367-1370）。R558 的研究结果本身也明确 `output_policy.active_version = null`、`orders_generated = false`、`paper_target_generated = false`（`data/factor_research/research/r558_ready_parameter_mc_preregistration.json:46-49` 和 `r558_ready_parameter_mc_result.json:13814-13817`）。因此 publish 是“研究草稿→公开策略”的可见性/调用门，不是生产启用或下单动作。

---

## Q3 R558 的因子在实时链路上是否真能算出来？

### 3.1 9 个成分与定义文件

`data/user_data/custom_factors/uf_r550_cash_safety_rank.json:7` 的公式包含 9 个 rank 项：

1. `uf_r550_dividend_q70`：`data/user_data/custom_factors/uf_r550_dividend_q70.json:7`，公式 `if_else(rank(ext_alt_hs300_dividend_yield) >= 0.7, 1.0, 0.0)`。
2. `uf_r550_fund_holding_n005`：`data/user_data/custom_factors/uf_r550_fund_holding_n005.json:7`，公式 `if_else(ext_alt_hs300_fund_holding_ratio_low >= -0.05, 1.0, 0.0)`。
3. `ext_alt_hs300_vol_of_vol_20d_low`：由 `data/ext_data/alt_hs300/config.json:392` 的扩展字段注册为 `ext_*` base 因子。
4. `cf_r550_cash_quality`：`data/user_data/custom_factors/cf_r550_cash_quality.json:6-11`，成员 `ocf_ni`、`ocf_to_revenue_ttm`、`fcf_proxy_to_revenue_ttm`、`accrual`。
5. `cf_r550_value_quality_safety`：`data/user_data/custom_factors/cf_r550_value_quality_safety.json:6-11`，成员 `pb_latest`、`debt_ratio_latest`、`ocf_debt`、`accrual`。
6. `uf_r550_amount_120`：`data/user_data/custom_factors/uf_r550_amount_120.json:7`，`ts_mean(amount, 120)`。
7. `uf_r550_turnover_120`：`data/user_data/custom_factors/uf_r550_turnover_120.json:7`，`ts_mean(turnover_rate, 120)`。
8. `uf_r550_max_return_60`：`data/user_data/custom_factors/uf_r550_max_return_60.json:7`，`ts_max(close / ts_delay(close, 1) - 1.0, 60)`。
9. `uf_r550_boll_width_10`：`data/user_data/custom_factors/uf_r550_boll_width_10.json:7`，`4.0 * ts_std(close, 10) / ts_mean(close, 10)`。

### 3.2 公式函数是否真实存在

全部存在，位于 `backend/app/factors/dsl.py`：

- 算子表 `OPERATORS`：`dsl.py:44-70`。其中 `ts_mean` L45、`ts_std` L46、`ts_max` L48、`ts_delay` L50、`rank` L58、`if_else` L63。
- 函数签名/常量参数校验：`_check_call()` `dsl.py:316-381`。
- 时序实现：`_rolling_apply()` `dsl.py:413-453`：
  - `ts_mean` → `rolling_mean`（L415-416）
  - `ts_std` → `rolling_std`（L425-426）
  - `ts_max` → `rolling_max`（L429-430）
  - `ts_delay` → `shift`（L433-434）
- 截面 `rank`：`_compile_call()` `dsl.py:527-535`，使用 `.rank(method="average").over("date") / count`；对 `date` 做截面排名。
- `if_else`：`_compile_call()` `dsl.py:545-557`，编译为 `pl.when(cond).then(...).otherwise(...)`。
- 编译入口：`compile_formula()` `dsl.py:590-...`；缓存入口 `compile_formula_cached()` `dsl.py:835`。
- 因子定义 → 规格：`backend/app/factors/store.py::to_spec()` L52-155；复合成员递归校验在 L116-155。

只读静态编译核验结果（使用 `backend/.venv/bin/python` 调用 `compile_formula` / `store.to_spec`，未执行策略、未回测）：

- 6 个 `uf_*` 全部 `ok=True`：`uf_r550_dividend_q70`（deps `ext_alt_hs300_dividend_yield`，warmup 1）、`uf_r550_fund_holding_n005`（deps `ext_alt_hs300_fund_holding_ratio_low`，warmup 1）、`uf_r550_amount_120`（deps `amount`，warmup 121）、`uf_r550_turnover_120`（deps `turnover_rate`，warmup 121）、`uf_r550_max_return_60`（deps `close`，warmup 62）、`uf_r550_boll_width_10`（deps `close`，warmup 11）。
- `uf_r550_cash_safety_rank` 本身 `ok=True`，展开依赖包括 `accrual`、`amount`、`close`、`debt_ratio_latest`、`ext_alt_hs300_dividend_yield`、`ext_alt_hs300_fund_holding_ratio_low`、`ext_alt_hs300_vol_of_vol_20d_low`、`fcf_proxy_to_revenue_ttm`、`ocf_debt`、`ocf_ni`、`ocf_to_revenue_ttm`、`pb_latest`、`raw_close`、`turnover_rate`，warmup 121。

注册顺序注意：直接 `compile_formula` 时如果不先 `ext_factors.ensure_synced()`，`uf_r550_dividend_q70` 和 `uf_r550_fund_holding_n005` 会报 `E001 未知标识符: ext_alt_hs300_*`；这不是公式错误。标准启动路径 `backend/app/factors/store.py::load_runtime_registry()` L165-170 先调用 `ensure_synced(data_dir)`，再 `load_into_registry()`；`backend/app/main.py:145-153` 在启动时调用该函数。`ext_factors.ext_factor_specs()` L123-150 负责把 `data/ext_data/alt_hs300/config.json` 中的数值字段注册为 `ext_*` base 因子。

### 3.3 `cf_r550_*` 成员是否都在标准因子库

都在 `backend/app/factors/registry.py`，并且 `_financial()` L88-92 将它们注册为 `kind="base"`、`pit=True`：

- `pb_latest`：`registry.py:231`
- `debt_ratio_latest`：`registry.py:237`
- `ocf_ni`：`registry.py:320-323`
- `accrual`：`registry.py:324-327`
- `ocf_debt`：`registry.py:328-331`
- `ocf_to_revenue_ttm`：`registry.py:368-371`
- `fcf_proxy_to_revenue_ttm`：`registry.py:372-375`

`store.to_spec()` 对 `cf_r550_cash_quality` 和 `cf_r550_value_quality_safety` 均返回成功，成员与权重与 JSON 一致。

### 3.4 实时链路真正卡在哪里

**公式/函数没问题；问题是实时矩阵链路没有把财务因子列附加到 `MarketDataMatrix`。**

精确调用链：

1. `backend/app/strategy/research/factor_rank_research.py::FactorRankResearchMatrixStrategy.compute_signals()` L116-146 调用 `build_matrix_score(market, universe, scoring={"uf_r550_cash_safety_rank": 1.0}, ...)`（L137-145）。
2. `backend/app/backtest/matrix.py::build_matrix_score()` L3978-4065，在 L4001 `resolve_feature(market, name)` 解析 `uf_r550_cash_safety_rank`。
3. `backend/app/backtest/matrix.py::matrix_feature()` L4092-4124：
   - 若因子是 `custom`/`composite`，转 `_registered_matrix_feature()`（L4104-4106）。
   - `_registered_matrix_feature()` L4134-4147 收集 `factor_calculation_order()` 的全部输入；其中 `accrual`、`fcf_proxy_to_revenue_ttm`、`ocf_ni`、`ocf_to_revenue_ttm`、`debt_ratio_latest`、`ocf_debt`、`pb_latest` 都是 `kind="base"` 的财务因子，随后在 L4147 逐个调用 `matrix_feature(market, fid)`。
   - `matrix_feature()` 对 `accrual` 这类 base 财务因子：不在 `market.fields`、不是 `custom`/`composite`、也不在 `_MATRIX_COMPUTED_FEATURES`（L4068-4089），最终在 **L4116-4117 抛出 `ValueError: unsupported matrix feature: accrual`**。`accrual` 是 `factor_calculation_order(["uf_r550_cash_safety_rank"])` 的第一个财务输入（排序结果），所以它最先触发。
4. 实时路径没有附加财务因子：
   - `backend/app/strategy/engine.py::StrategyEngine._run_matrix_strategy()` L1499-1527 从 `context.history` 调 `build_market_data_matrix(source_panel, field_columns=...)`；`build_market_data_matrix()` 在 `backend/app/backtest/matrix.py:534-640`，其中 L574-585 只把 `panel` 中实际存在的数值列放入 `market.fields`，缺失的 `accrual` 等被静默忽略。
   - `backend/app/services/screener.py::ScreenerService._load_enriched_history()` L277-360 的慢路径只读取 `["symbol","date","open","high","low","close","volume","amount","raw_close","raw_high","raw_low","turnover_rate"]`（L325-326）；`_compute_enriched_full()` L222-275 同样只读这些列（L238-239）。没有任何地方调用 `attach_fundamental_factors()` 或 `attach_matrix_fundamental_fields()`。
   - 对比：`backend/app/backtest/engine.py::BacktestEngine._prepare_panel_features()` L450-464 在历史回测中调用 `attach_fundamental_factors()`（L454-463）；矩阵回测在 L631-648 调用 `attach_matrix_fundamental_fields()`。这两个附件函数只存在于历史回测路径，不在 `StrategyEngine`/`ScreenerService` 实时路径。
   - `backend/app/strategy/scoring.py::materialize_scoring_columns()` L420-437 在 L430-431 明确跳过 `spec.kind == "base"`，所以财务 base 因子不会被实时物化；它必须先由上层附加为列。

因此：**R558 在实时链路上算不出来。具体卡点不是 `rank`/`ts_mean`/`ts_max`/`ts_std`/`ts_delay`/`if_else`，而是财务字段 `accrual`（以及随后 `fcf_proxy_to_revenue_ttm`、`ocf_ni`、`ocf_to_revenue_ttm`、`debt_ratio_latest`、`ocf_debt`、`pb_latest`）在 `StrategyEngine` 的实时矩阵路径没有注入；第一个异常点是 `backend/app/backtest/matrix.py::matrix_feature()` L4116-4117，`unsupported matrix feature: accrual`。**

补充：`ext_alt_hs300_dividend_yield`、`ext_alt_hs300_fund_holding_ratio_low`、`ext_alt_hs300_vol_of_vol_20d_low` 属于扩展时序字段，`backend/app/indicators/pipeline.py::compute_signals()` L658-674 和 `compute_enriched_today()` L2307-2311 会通过 `ext_factors.attach_ext_columns()` 注入；它们是可用的。真正的阻塞点是财务 base 因子，不是这 3 个扩展字段。

---

## 最终结论

- Q1：**没有**其他已实现的前向/纸面/影子链路可以承载 `research_only` + `up_vol_target_14`；唯一同时支持两者的是历史回测接口 `api/backtest.py::strategy_run()`，不属于前向纸面验证。
- Q2：publish **会改写磁盘策略文件**并让策略进入公开列表/可 run/可监控，但**不等于生产启用**，不生成订单/纸面目标；没有专用 unpublish 端点，publish 本身不可逆，只能经通用代码更新或手改文件翻回 `research_only=True`。
- Q3：**6 个 `uf_*` 公式和全部所需 DSL 函数都存在且可解析，2 个 `cf_*` 成员也都在标准因子库**；但 R558 因子在**实时链路**上算不出来，卡在实时矩阵未附加财务 base 因子，第一个错误为 `matrix_feature()` 的 `unsupported matrix feature: accrual`（`backend/app/backtest/matrix.py:4116-4117`）。
