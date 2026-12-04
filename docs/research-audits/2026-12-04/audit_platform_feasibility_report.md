# HS300 平台数据与工程可行性审计（2026-12-04）

> 性质：只读审计。基线提交 `bbc5aec619b3f6163d9638bf4ba81be704088ce9`。  
> 边界：本审计未修改仓库文件、未执行 `git add/commit`、未派发子代理、未重跑任何研究 runner、未重新运行回测或测试。下文“已运行”仅指仓库内已存在且可核验的运行产物；本审计新增的数值只限文件清点、哈希与只读数据覆盖诊断，不构成新的收益/策略结论。  
> 工作区提示：审计开始时已有 4 个未提交的 ledger 文件变更；审计期间又出现并发文档变更（`docs/superpowers/specs/2026-11-30-platform-governance-status.md`、`docs/research-history-and-next-steps.md`）。本报告的证据以本次读取时的文件和哈希为准。

## 0. 结论摘要

1. **R578 已实际运行，但不是一个可前向运行的研究策略。** 它确实使用 `StrategyBacktestService.run_with_evidence()` 和真实的 `factor_rank_research` 矩阵策略执行回测，但评分/宏观门控在 `scripts/research_r578_macro_gated_portfolio.py::build_score_panel()` 中预先构造，再通过 `_extend_prepared_with_panel()` 注入；`backend/app/strategy` 没有 R578 的完整信号实现。
2. **R578 冻结窗口 `end=2026-11-05` 之后已有 19 个真实 K 线分区（2026-11-06…2026-12-02）。** `backend/app/backtest/guardian.py::MIN_NEW_TRADING_DAYS=30`，`plan_new_data_window()` 对当前分区返回 `None`；按真实分区还差 **11 个新交易日**，仅按工作日外推，第 30 个新分区最早约在 **2026-12-17**（未计节假日和数据同步滞后）。
3. **但“19 个 K 线分区”不等于“R578 可用的 19 个前向交易日”。** R578 依赖的 `daily_snapshots.parquet` 只到 `query_date=2026-11-05`；18 个宏观字段中 7 个在 11-05 后全为空、1 个只到 11-20；13 个因子中 3 个的 `idio_vol_*` 只到 11-20。用 R578 的 T-1/训练中位数规则做静态覆盖诊断，11-06…12-02 每日仅有 **2 个活跃因子**（历史均值 6.0297、最大值 13），这不是冻结 R578 的忠实前向复验。
4. **当前没有 R578 的 Guardian 档案/基线。** `data/user_data/strategy_guardian/` 不存在，`data/research/guardian/runs` 为空；即使等到 30 个分区，guardian 也没有可复验 profile 可直接运行。必须先完成“前向研究策略/发布 + Guardian baseline”这一步。
5. **严格 PIT 仍为 0。** `research_data_manifest_2026-12-03_v7.json` 的 17 个资产：10 个 `reconstruction_proxy`、7 个 `declared`、0 个 `strict_pit`；只有 `hs300_current_membership_snapshot` 一个资产有 `available_at`，且备注明确它不是历史 vintage。探针结论为 `strict_pit_not_available_from_current_public_sources`。
6. **竞价因子当前只有 1/40 个有效日。** `ext_auction_scan` 只有 `date=2026-12-03` 一个分区、19 行；5 个数值字段为 `event_sparse/declared`，审计全部 `unknown`。按 `event_min_valid_dates=40` 还需 **39 个真实有效交易日**；空命中日不应当作有效日。
7. **140 个 `catalog_only` 不能当作 140 个未测因子。** 机械筛选有 30 个 `stock_cross_sectional + future_data_status=clear` 因子（24 个财务 + 6 个扩展），但它们都已经进入既有研究历史：24 个财务因子在 `data/factor_research/automation/runs` 中各出现 12–27 个运行文件，R569–R574 的 6 个当前口径复跑全部 `rejected`；6 个扩展因子全部在 R575 的 33 个候选集中，R575 的 finalists=0、结论为 `rejected`。**在“不新增数据源、不新增因子定义”的前提下，真正可做的股票级新因子为 0。**
8. **`alt_hs300_v3_2026_12_02` 与 `alt_hs300` 不是“另一套新数据”。** 二者同为 2,163 个分区、992,817 行、459 个标的、110 个 Parquet 列（109 个业务字段 + `symbol`）；仅 792 个历史分区的 `holder_net_buy_ratio_90d` 有 1,123 个浮点末位差异，其余字节相同。v3 只是内部 `.research_internal` 版本标记，不是更新的市场数据。
9. **北向净买额是退役字段，不是“待补数据”。** `northbound_net_buy_20d` 在 992,817 行中 738,531 行非空（74.39%），最后非空日 2024-08-16，之后无 0 值填充；`northbound_source_retirement_2026-12-03.json` 明确 `blocked_source_unavailable`，禁止补零/前向填充。
10. **如果只能做一件事：把 R578 转成一个固定的、每日只读取当日及以前数据的前向纸面研究策略，并把新产生的目标写入不可回改的 ledger；不要再用 2022-05-05…2026-11-05 的历史样本换门禁/权重/窗口。** 这是唯一能改变“独立样本外”证据状态的路径。它需要用户先允许前向纸面验证，并先补齐日度 HS300 名单与 7 个陈旧宏观输入；否则只能得到退化版的 R578（每日 2 个活跃因子），不能算新证据。

## 1. R578 落地缺口：评分、仓位与真实策略入口

### 1.1 评分构造：`build_score_panel`

文件：`/Users/ww/Project/hs300/scripts/research_r578_macro_gated_portfolio.py`  
函数：`build_score_panel(root: Path = ROOT)`（约 L465–L591）

构造链路：

1. `load_confirmed_pairs()` 读取 `data/factor_research/research/r577a_pair_level_gate_amendment_result.json` 的 `metrics.confirmed_finalists`；代码强制 73 个 pair，并校验 factor 集合与 `FACTOR_DIRECTIONS` 完全一致。
2. `_load_membership()` → `scripts/research_r547_incremental_factor_screen.py::_load_membership()` → `scripts/research_r530_unified_factor_library_mc.py::load_pit_membership()`，读取 `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet`。
3. `_load_price_panel()` → `research_r547_incremental_factor_screen._load_price_panel()`，读取 `data/kline_daily_enriched`，按 `LOAD_START` 到 `END=2026-11-05` 截取价格面板。
4. `_load_factor_frame()` → `app.factor_research.extended_parameter_data.load_existing_ext_factors()`；该 loader 优先选择 `data/ext_data/alt_hs300_v3_2026_12_02/timeseries`（`versioned_ext_factor_dataset_root()`）。
5. `_load_macro_frame()` → 同文件 `load_existing_market_factors()`，按日期取市场级字段。
6. 对 13 个 factor：每日按 `rank(method="average")` 计算横截面百分位；`count >= MIN_CROSS_SECTION`（30）才有效；`direction` 为 `low` 的取 `1 - percentile`。结果字段为 `_rank_<factor_id>`。
7. 对 18 个宏观变量调用 `scripts/research_r576_macro_conditional_ic.py::state_frame()`：先把宏观值 `shift(1)`（T-1 可用性），再用训练期 `START=2022-05-05` 到 `TRAIN_END=2024-12-31` 的中位数划分 `_high` 状态。
8. 对每个 factor，其 73 个 pair 的 `state == better_state` 票数 / pair 总数得到 `_support_<factor>`；`>= 0.5` 才 active。`MIN_ACTIVE_FACTORS=2`，active 少于 2 时回退到全部 13 个因子。
9. `score = 100 × (active 且非空的 rank 加权平均)`；`core_score = 100 × 全部 13 个 rank 的 mean_horizontal；active_factor_count 写入面板。

R578 关键参数：
- 13 个候选因子：`ext_alt_hs300_dividend_yield`、`ext_alt_hs300_fund_holding_ratio_low`、`ext_alt_hs300_holder_top10_share_chg_qoq`、`ext_alt_hs300_holder_top10_share_chg_yoy`、`ext_alt_hs300_lhb_event_count_20d_low`、`ext_alt_hs300_lhb_inst_net_buy_ratio_20d`、`ext_alt_hs300_short_ratio_low`、`ext_alt_hs300_idio_vol_20d_low`、`ext_alt_hs300_idio_vol_40d_low`、`ext_alt_hs300_idio_vol_60d_low`、`ext_alt_hs300_vol_of_vol_20d_low`、`ext_alt_hs300_vol_of_vol_60d_low`、`ext_alt_hs300_cs_spread_60d`。
- 18 个宏观变量：`ah_premium_chg_1m`、`ah_premium_z`、`cpi_yoy`、`hs300_turnover_z`、`hsciei_mom_20d`、`hsi_mom_20d`、`hsi_rel_hs300_20d`、`m1_m2_scissors`、`m2_yoy`、`margin_safety_z`、`market_breadth_above_ma20`、`market_trend_score`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`pmi`、`qvix_z_252`、`shibor_3m`、`shibor_tightness_z`。
- 73 个已确认 pair；`MIN_CROSS_SECTION=30`、`MIN_ACTIVE_FACTORS=2`。

### 1.2 `_prepare`、`_run_window` 与仓位

文件同上：

- `_service()`（L594–L597）：`research_r542_recent_failure_attribution.load_runtime(ROOT)` → `runtime["p5"].portfolio._service()`。`research_r542.load_runtime()` 又经 `research_r537_expanded_factor_portfolio.load_runtime()` 取得 `research_factor_increment_p5` 模块；`research_factor_increment_p5.portfolio` 是 `scripts/research_factor_set_portfolio.py`；最终 `_service()` 在 `scripts/research_factor_set_portfolio.py::_service()`（L134–L147）构造：
  - `StrategyEngine(strategy_dirs=[backend/app/strategy/research, data/strategies/ai], ...)`
  - `StrategyBacktestService(BacktestEngine(KlineRepository(DataStore(DATA))), strategy_engine)`
  - `load_into_registry(DATA)` 加载因子注册表。
- `_prepare()`（L600–L610）：调用 `scripts/research_r545_stable7_risk_budget.py::prepare_panel()`。后者用 `p5.portfolio._backtest_config()` 建 seed config（`strategy_id="factor_rank_research"`、`matching="open_t+1"`、`max_positions=20`、`cost=2x`、`max_hold_days=60`），再 `service.prepare_matrix_optimization([seed])`，最后 `p5._extend_prepared_with_panel(prepared_base, panel, ["score","core_score"])`。这就是 R578 将 runner 内评分注入矩阵策略的接口。
- `_run_window()`（L613–L685）：调用 `scripts/research_r533_core_formal_portfolio.py::build_formal_config()` 生成 `StrategyBacktestConfig`；设置 `STOP_LOSS=-0.12`、`trailing_stop=None`、`industry_by_symbol`、`max_industry_positions=INDUSTRY_CAP=3`、`max_exposure_pct=1.0`；主变体 `position_sizing="equal"`，次级 `vol14` 使用 `position_policy="up_vol_target_14"`；检查 `prepared.signature == service._matrix_prepare_signature(config)`，然后 `service.run_with_evidence(config, prepared=prepared)`，紧跟 `require_formal_evidence()`。
- 执行参数：`MAX_POSITIONS=10`、`MAX_HOLD_DAYS=60`、`matching="open_t+1"`、2x 基线 / 3x 压力 / 5x 警示、无杠杆、最大敞口 100%。

### 1.3 是否复用了真实策略入口

**执行层：是。** `_run_window()` 使用项目真实 `StrategyBacktestService`、`StrategyBacktestConfig`、`BacktestEngine`、`StrategyEngine`，并且实际 `run_with_evidence()` + `require_formal_evidence()`；结果 `data/factor_research/research/r578_macro_gated_portfolio_result.json` 的 `formal_evidence` 指向 `data/backtest_runs/a3c29c0353.json`（SHA-256 `cf0fe27e6bf67b046a24f5958a0ef0c7aabf51ccfc46f756deb0c4bf7c8f308e`），lookahead=`passed`、execution_timing=`passed`、persistence=`saved`。

**信号层：否。** R578 的 score/core_score 在 runner 内由 `build_score_panel()` 预先算出，`FactorRankResearchMatrixStrategy` 只通过 `prepared` 的 `score`/`core_score` 字段消费；标准策略入口没有 R578 的宏观 gating 逻辑，也没有 R578 的 73-pair/18-macro 状态机。这个结论与 R578 自己的 `known_limits` 一致：R577A 的 pair 集来自同一已有样本，R578 不是独立 OOS。

### 1.4 `factor_rank_research` 的真实接口

用户列出的 `research/factor_rank_research.py` **不存在**：仓库根目录没有 `research/` 目录，且 `test -f research/factor_rank_research.py` 返回 false。真实的两个路径是：

1. `/Users/ww/Project/hs300/backend/app/strategy/builtin/factor_rank_research.py`
   - 仅兼容转发：`import app.strategy.research.factor_rank_research as _impl`，随后 `sys.modules[__name__] = _impl`。这里没有独立的 `META`/策略类/`MATRIX_STRATEGY` 定义；它只是旧 import 路径的 shim。
2. `/Users/ww/Project/hs300/backend/app/strategy/research/factor_rank_research.py`
   - `META["id"]="factor_rank_research"`，`research_only=True`，`scoring={}`，`order_by="score"`。
   - `EXECUTION_BACKEND="matrix_native"`；`ENTRY_SIGNALS=["signal_factor_rank_entry"]`；`EXIT_SIGNALS=["signal_factor_rank_exit"]`；`STOP_LOSS=-0.08`；`MAX_HOLD_DAYS=30`。
   - `class FactorRankResearchMatrixStrategy`：
     - `__init__(scoring: dict[str,float] | None = None, directions: dict[str,str] | None = None)`
     - `required_fields() -> frozenset[str]`
     - `required_warmup_bars(params) -> int`（固定 60）
     - `required_fields_for_params(params) -> frozenset[str]`
     - `compute_signals(market: MarketDataMatrix, params: dict) -> SignalMatrix`
     - `_compute_dynamic_signals(market, params, dynamic)`
   - 约束：`_MAX_FACTORS=8`（L64）；`_validated_scoring()` 要求非空、权重为正、最多 8 因子；`top_rank` 1–100；`entry_score`/`exit_score` 0–100；支持 `dynamic_scoring`，但每个日期条目仍受 8 因子限制；`MATRIX_STRATEGY = FactorRankResearchMatrixStrategy()`（L347）。
   - 语义差异：`compute_signals()` 对每个评分字段调用 `app.backtest.matrix.build_matrix_score()`；后者是**每日行 min–max 归一化**，并且 `score[~universe | ~all_finite] = 0`（任一评分字段缺失会把整行分数压为 0）。R578 是**横截面 average percentile**、选择性跳过缺失 rank、active 因子等权平均；两者不等价。

### 1.5 R578 的实际运行事实

- 结果文件：`data/factor_research/research/r578_macro_gated_portfolio_result.json`，SHA-256 `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`，`generated_at=2026-12-04T10:06:04+08:00`。
- 结论：`admitted_for_research`；14/14 门禁通过；输出策略仍 `active_version=null`、`orders_generated=false`、`paper_target_generated=false`、`production_enabled=false`。
- 主变体 `conditional_equal`：全样本 2x 年化超额 `+12.23%`、近期 `+10.76%`、验证期 `-0.68%`、超额 Sharpe 代理 `0.853`、3x 压力 `+11.54%`。
- coverage：338,017 行，score 非空 338,017，`date_min=2020-12-31`、`date_max=2026-11-05`，`active_factor_mean=6.0297`、`min=1`、`max=13`。
- 这些是**已有实际运行结果**；本审计没有重跑 `research_r578_macro_gated_portfolio.py`。

### 1.6 “R578 前向可运行研究策略”最小实现

现有抽象不能直接完成这件事，原因不是“缺少一个框架”，而是信号构造不在策略接口内：

- `FactorRankResearchMatrixStrategy` 可复用 **matrix-native 执行、entry/exit、top_rank、industry cap**；
- `StrategyBacktestService.prepare_matrix_optimization()` / `run_with_evidence()` / `require_formal_evidence()` 可复用；
- `scripts/research_factor_increment_p5._extend_prepared_with_panel()` 可复用 **准备面板注入**；
- `app.factor_research.extended_parameter_data.load_existing_ext_factors()` / `load_existing_market_factors()` 可复用 **研究数据装载**；
- `backend/app/services/mining_candidates.py::_render_factor_strategy()` 只能渲染静态 `SCORING`，不能表达 73-pair 宏观 gating；不应把它当作 R578 的可复用实现。

最小、且不新建通用框架的文件集合：

1. **新增** `backend/app/strategy/research/r578_macro_gated_portfolio.py`：实现一个新的 `MatrixStrategy`（固定 13 因子、73 pair、18 阈值；内部复用 `MarketDataMatrix`/`SignalMatrix`/`make_signal_matrix` 或 `FactorRankResearchMatrixStrategy` 的 entry/exit 语义）。该文件是唯一的策略逻辑落点；不需要修改 `backend/app/strategy/builtin/factor_rank_research.py`，也不需要新增策略注册表（`StrategyEngine` 会自动扫描 `backend/app/strategy/research`）。
2. **新增** `backend/tests/backtest/test_r578_macro_gated_portfolio.py`：至少对固定日期验证 `build_score_panel()` 与策略 `compute_signals()` 的 score/entry/exit 对齐、缺失宏观状态、max 13 active、T-1 状态。
3. **新增** `scripts/research_r578_forward_oos.py`（或等价独立 runner）：只对 `start > 2026-11-05` 的前向窗口调用 `run_with_evidence()` + `require_formal_evidence()`；复用 `_extend_prepared_with_panel()`、`build_formal_config()`、`ResearchResultEnvelope`/`publish_research_artifacts`，写新的 amendment；不得修改 R578 原结果字节。
4. **可选** `backend/app/factor_research/extended_parameter_data.py`：
   - 如果允许标准引擎使用公开 `alt_hs300`（与 v3 数值几乎相同）作为实时源，则无需改动；
   - 如果必须字节级使用 `alt_hs300_v3_2026_12_02`，需要新增一个显式的 v3 选择入口，因为 v3 带 `.research_internal`，`ExtConfigStore.load_all()` 默认会排除它，标准策略引擎看不到 v3 字段。

还必须同时解决两个运行时前提，否则“策略文件存在”仍不能产生有效 R578 前向证据：
- `daily_snapshots.parquet` 只到 2026-11-05，且 `current_members.json` 是当前快照、每次覆盖（`backend/app/hs300/current.py::_write_cache()`），没有日度历史；
- R578 的 7 个宏观输入在 11-05 后为空（见 §2.4），必须补到可用日期或把前向起点限定为数据完整后的日期。

## 2. 前向验证数据量与 Guardian 门槛

### 2.1 真实 K 线分区

| 数据集 | 分区数 | 最小日期 | 最大日期 | `2026-11-05` 之后分区数 |
| --- | ---: | --- | --- | ---: |
| `data/kline_daily` | 2,163 | 2018-01-02 | 2026-12-02 | 19 |
| `data/kline_daily_enriched` | 2,163 | 2018-01-02 | 2026-12-02 | 19 |

19 个日期为：`2026-11-06, 11-09, 11-10, 11-11, 11-12, 11-13, 11-16, 11-17, 11-18, 11-19, 11-20, 11-23, 11-24, 11-25, 11-26, 11-27, 11-30, 12-01, 12-02`。这是分区事实，不是“R578 已能计算的交易日”事实。

### 2.2 Guardian 的真实门槛

文件：`/Users/ww/Project/hs300/backend/app/backtest/guardian.py`

- `MIN_NEW_TRADING_DAYS = 30`（L24）。
- `plan_new_data_window(partitions, data_as_of, *, min_new_trading_days=MIN_NEW_TRADING_DAYS)`（L159–L169）：只保留 `value > data_as_of` 的日期；若少于 30 返回 `None`；否则返回 `(fresh[0], fresh[-1])`。
- 实测调用：`data_as_of=2026-11-05`，`fresh` 数量 19，返回 `None`。
- 缺口：`30 - 19 = 11` 个新交易日。
- 按工作日（不扣节假日）从 2026-12-02 往后推 11 个工作日，最早为 **2026-12-17**；这只是日历估计，实际必须以新增分区为准，而且当前 12-03/12-04 尚无分区，存在同步滞后。

### 2.3 Guardian 并不只缺天数

- `data/user_data/strategy_guardian/` 不存在；`data/research/guardian/runs` 为空。Guardian `run_guardian_runtime()` 遍历 `GuardianStore.list_profiles()`，没有 profile 就不会有 R578 的复验。
- `backend/app/services/mining_candidates.py` 只在发布 mining 候选时 `GuardianStore.create_baseline()`；R578 不是 mining 候选，当前也没有 baseline。
- 因此即使 11 个交易日后 `plan_new_data_window()` 返回窗口，R578 仍需先被转成可加载的策略并建立 `data_as_of` 基线，否则仍不能做 guardian 复验。

### 2.4 R578 前向数据覆盖诊断（不是收益结果）

使用的文件：`data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet`、`data/ext_data/alt_hs300_v3_2026_12_02/timeseries/date=*/part.parquet`。

事实：

- 成员名单：`daily_snapshots.parquet` 424,200 行、1,414 个 `query_date`，`query_date` 最小 `2020-12-31`、最大 `2026-11-05`；`update_date` 最大 `2026-11-02`。`current_members.json` 当前 `as_of=2026-12-03`、`fetched_at=2026-12-04T10:07:17+08:00`，只是当前快照。
- 13 个 R578 因子的最后有效日期：
  - 10 个因子覆盖到 `2026-12-02`；
  - `ext_alt_hs300_idio_vol_20d_low`、`ext_alt_hs300_idio_vol_40d_low`、`ext_alt_hs300_idio_vol_60d_low` 最后有效日期为 `2026-11-20`，11-23 起无值。
- 18 个宏观变量：
  - 7 个在 `2026-11-05` 后完全为空，最后有效日均为 `2026-10-16`：`ah_premium_chg_1m`、`ah_premium_z`、`hs300_turnover_z`、`margin_safety_z`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`shibor_tightness_z`；
  - `hsi_rel_hs300_20d` 最后有效 `2026-11-20`；
  - 其余 10 个覆盖到 `2026-12-02`。
- 73 个 pair 中有 32 个 pair 使用上述 7 个陈旧宏观字段；`ext_alt_hs300_lhb_event_count_20d_low` 的 3 个 pair 全部依赖陈旧宏观字段。
- 按 R578 的 `state_frame`（T-1、训练中位数）和 support 规则静态诊断：11-06…12-02 的 19 天每天均只有 **2 个活跃因子**（历史均值 6.0297、最大 13、最小 1）。这不是一个忠实的前向 R578，而是一个由 stale macro 和缺失状态触发的退化信号。
- 结论：**当前 19 个 K 线分区不足以产生有效 R578 前向证据；至少必须先补齐日度 HS300 名单和 7 个宏观字段，或等到这些字段有真实后续值。**

## 3. 严格 PIT 现状

### 3.1 `data/factor_research/pit/latest.json`

- SHA-256：`b06894c62998f871d947126642af495a97263b356ca9f0cd647b7002c2c244de`
- `status="verified"`；`generated_at=2026-12-02T16:42:07Z`；`research_id=sha256:386a1d26...`；`ledger_record_id=lr_6a6fc95e18c29c19e612b39e`。
- `verified_factor_ids` 共 **34 个**，完整列表：
  `accrual, cash_buffer_improvement_yoy, cash_to_assets_latest, cash_to_liabilities_latest, core_earnings_ratio, debt_ratio_latest, ep_latest, ext_alt_hs300_dividend_growth_ttm, ext_alt_hs300_dividend_initiation_flag, ext_alt_hs300_dividend_ttm_cash, ext_alt_hs300_dividend_yield, fcf_proxy_to_revenue_ttm, gross_margin_latest, inventory_growth_minus_cogs_growth, inventory_turnover_improvement_yoy, inventory_turnover_ttm, management_expense_ratio_ttm_low, net_debt_to_equity_improvement_yoy, net_income_yoy_latest, net_margin_latest, net_margin_stability_8q_low, ocf_debt, ocf_ni, ocf_to_revenue_ttm, operating_margin_ttm, payables_to_cogs_ttm, pb_latest, receivable_growth_minus_revenue_growth, receivable_turnover_improvement_yoy, receivable_turnover_ttm, revenue_yoy_latest, roa_ttm, roe_latest, sales_expense_ratio_ttm_low`.
- 这 34 个是财务/股息等相关因子的 **financial PIT 验证集合**，不等于所有 17 个数据资产都是 strict PIT。

### 3.2 `pit_source_availability_probe_2026-12-03.json`

- SHA-256：`4bee514ef72d29de535b1c6c4a68374a921046edc4d738d15a198b4219e794d3`
- `status="strict_pit_not_available_from_current_public_sources"`；`strict_pit_asset_count=0`。
- `decision`：`Do not upgrade any historical asset to strict_pit. Strict PIT requires an explicit provider release time or an immutable live observation with per-partition availability evidence. Keep reconstruction_proxy/declared classifications and fail closed.`
- `notes`：这是 provenance audit，不是收益/晋升声明；没有 synthetic `available_at` 或 forward-fill。

探针逐资产分类：

| 资产 | 分类 | 文件自述原因 |
| --- | --- | --- |
| `hs300_current_membership_snapshot` | `declared` | csindex 当前 300 行样本 dated 2026-12-02；dated URL pattern `000300cons_YYYY-MM-DD.xls` 返回 HTTP 404；当前快照有 `fetched_at`，不是历史 vintage。 |
| `hs300_membership` | `reconstruction_proxy` | BaoStock query/update-date 重建，有 provider update dates 但无 publication-vintage history；date lag 不是 release timestamp。 |
| `industry_history` | `reconstruction_proxy` | 申万 workbook 只有 effective_date，无 provider publication timestamp/revision history。 |
| `financial_*` | `reconstruction_proxy` | 有公告日 + 法定截止日 fallback + T+1，但缺 initial-disclosure 和 restatement vintages。 |
| `alt_hs300_v3_timeseries` | `declared` | 项目 build 声明字段语义和 T-1 规则，但无独立 provider publication vintage。 |
| `ext_auction_scan_timeseries` | `declared` | collector 从 2026-12-03 09:25 才开始记录；只有 1 个 filtered event partition，不是完整历史 universe。 |

### 3.3 `research_data_manifest_2026-12-03_v7.json` 的 17 个资产

SHA-256：`96ecfc55041eefc25951348e65d463fbc5df972fed1ece37154656fb5c951c56`；`asset_count=17`；PIT 分布：**10 reconstruction_proxy / 7 declared / 0 strict_pit**。

| 资产 | pit_class | 关键原因（文件 notes） |
| --- | --- | --- |
| `alt_hs300_required_fields` | `reconstruction_proxy` | 冻结派生 extension panel；无独立 publication-vintage proof。 |
| `alt_hs300_timeseries` | `declared` | 项目 build；LHB/repurchase 事件字段 zero-filled，非空覆盖不代表真实事件覆盖；无独立 provider vintage。 |
| `alt_hs300_v3_config` | `declared` | 内部 research dataset marker；不是公开扩展因子命名空间。 |
| `alt_hs300_v3_timeseries` | `declared` | 当前研究 loader 使用的版本化内部表；25 个 P3 variants 与 builder parity，不等于 vendor authenticity。 |
| `ext_auction_scan_config` | `declared` | 09:25 竞价 collector 声明式配置；是 filtered event table，不是全市场横截面。 |
| `ext_auction_scan_timeseries` | `declared` | 首日 2026-12-03 09:25；只有命中行，不是完整 A 股 universe；no provider publication vintage。 |
| `ext_hy_ths_industry_config` | `declared` | 当前 THS 行业 snapshot 的声明式配置；无历史 vintage claim。 |
| `ext_hy_ths_industry_snapshot` | `reconstruction_proxy` | 当前 THS 行业 snapshot；本地文件 dated 2026-10-16；无 provider publication-vintage history。 |
| `financial_balance_sheet` | `reconstruction_proxy` | 公告日 + 法定 fallback + T+1；缺 initial-disclosure/restatement vintage。 |
| `financial_cash_flow` | `reconstruction_proxy` | 同上。 |
| `financial_income` | `reconstruction_proxy` | 同上。 |
| `financial_metrics` | `reconstruction_proxy` | 同上。 |
| `financial_shares` | `reconstruction_proxy` | 同上。 |
| `five_leg_required_fields` | `reconstruction_proxy` | 冻结派生 comparison panel；无新收益/晋升声明。 |
| `hs300_current_membership_snapshot` | `declared` | 仅当前快照，不是历史 membership vintage；历史研究使用冻结 reconstruction bundle。 |
| `hs300_membership` | `reconstruction_proxy` | query/update-date 重建，range ends query=2026-11-05/update=2026-11-02；不是 provider publication-time snapshot。 |
| `industry_history` | `reconstruction_proxy` | 只有 effective dates，缺 publication vintage；行业中性化是敏感性分析，不是 strict-PIT primary control。 |

补充：`available_at` 非空的只有 `hs300_current_membership_snapshot`（`2026-12-03`）；其余 16 个资产均为 null。  
补充：v7 的 `hs300_current_membership_snapshot.sha256` 记录为 `11129cf9...`，但当前 `data/hs300/current_members.json` 实际 SHA-256 为 `592dbd69...`（as_of=2026-12-03，fetched_at=2026-12-04T10:07:17+08:00）；16/17 个资产哈希仍匹配，但该资产已发生更新，v7 不是“当前实时保证”。

### 3.4 哪些历史数据只能是 reconstruction_proxy/declared

以下判断按文件本身，不是外部猜测：

- **只能是 `reconstruction_proxy` 的历史资产**：`alt_hs300_required_fields`、`ext_hy_ths_industry_snapshot`、`financial_balance_sheet`、`financial_cash_flow`、`financial_income`、`financial_metrics`、`financial_shares`、`five_leg_required_fields`、`hs300_membership`、`industry_history`。原因分别是：派生面板无独立 publication proof；THS 当前快照无历史 vintage；财务只有公告日/法定截止 fallback，缺 initial-disclosure 与 restatement vintage；成员表只有 query/update，无 publication timestamp；行业表只有 effective_date。
- **只能是 `declared` 的历史资产**：`alt_hs300_timeseries`、`alt_hs300_v3_config`、`alt_hs300_v3_timeseries`、`ext_auction_scan_config`、`ext_auction_scan_timeseries`、`ext_hy_ths_industry_config`、`hs300_current_membership_snapshot`。原因是项目 build/collector 自述语义，但没有独立 vendor publication vintage；竞价表是 filtered hit rows，不是全市场；当前名单不是历史 vintage。
- **不能通过编辑元数据“升级”已有历史文件为 strict PIT。** 现有文件没有 per-partition provider release time/immutable observation；按 `pit_source_availability_probe`，只能保持 `reconstruction_proxy`/`declared`。只有未来新的、带 `available_at` 的独立 live capture 才可能成为 strict PIT；这不等于给旧历史补了一个时间戳。

## 4. 竞价因子：采集入口、数据与审计门槛

### 4.1 采集入口

文件：`/Users/ww/Project/hs300/backend/app/custom/auction_scan/__init__.py`

- `EXTENSION_ID="auction_scan"`；`COLLECTOR_ID="auction_scan.market_925"`；`EXT_CONFIG_ID="ext_auction_scan"`。
- `AuctionScanCollector.collect(context)`（L239–L288）：通过 `context.market`/`CoreMarketAccess` 获取实时股票快照，检查目标日快照是否全部 stale；`get_vol_ma5_baseline(target_date, lookback_days=5)` 计算竞价量比分母；`scan_auction_snapshots()` 过滤 A 股正股、写入命中行；`allow_empty=True`、`replace_partition=True`。
- `scan_auction_snapshots(snapshots, vol_ma5_map, name_map, *, target_date, collected_at, ...)`（L146–L211）：`open_gap_pct=(auction_price-prev_close)/prev_close`；`auction_vol_ratio=(auction_volume*240)/vol_ma5_prev`；默认高开 ≥5%、量比 ≥10；停牌/无竞价/缺基准跳过。
- `setup(registrar)` 注册 collector；`startup(context)` 调用 `ensure_auction_scan_config()`；默认配置 `enabled=False`，当前实际配置 `enabled=true`、`last_run=2026-12-03T01:25:14Z`、`last_status=success`、`last_message="扫描 3331 只 (总快照 5582), 命中 19 只 @ 2026-12-03"`。
- 采集器只从启用后首次成功扫描开始积累，不补录历史（配置描述与代码均如此）。

### 4.2 实际分区与 audit

- `data/ext_data/ext_auction_scan/timeseries`：**1 个分区**，`date=2026-12-03`；`part.parquet` 19 行，SHA-256 `4fd09f55e8e7c4de586098bb57851b6b05c87c9e1902f130d5bedd1f60ccae55`；`collected_at` 全部为 `2026-12-03T09:25:14+08:00`。
- `data/factor_research/audits/latest_ext_auction_scan_summary.json`：SHA-256 `c97956900fba15dc0522b050dc32b3f2681e14791af6080930f9b6cef407bde9`；`factor_count=8`；`partition_count=1`；`generated_at=2026-12-03T01:32:36Z`。
- 5 个数值字段均为 `event_sparse`、`data_class` price/flow、`pit_status=declared`、`valid_dates=1`、`median_non_null_symbols=19.0`，并带 `valid_cross_sections_below_recent_minimum` 与 `event_valid_dates_below_minimum`。
- `trade_date`、`name`、`collected_at` 等元数据字段的 audit 分类为 market_level/stock_cross_sectional 但不具备有效因子证据；审计摘要整体仍是 8 个 `unknown`。
- 政策门槛：`backend/app/factor_research/policies.py` 的 `default_v1.sample_sufficiency.event_min_valid_dates=40`；`backend/app/factor_research/audit.py` L355–L357 明确追加 `event_valid_dates_below_minimum`。当前 `valid_dates=1`，所以还需 **39 个真实有效交易日**（不是自然日）。
- 若未来某天 09:25 没有 ≥3 个有效事件标的，该日不能算有效 event day；39 是“每个未来扫描日都满足有效宽度”的乐观下界。按工作日粗略外推，最早约 2027-01-27（未扣节假日、未考虑空命中）。
- 结论：竞价字段当前是“已采集首日但审计未过”，不是可做 IC/组合的新因子；不应复制首日、不该降低 40 日门槛。

## 5. 因子目录未覆盖项：140 个 `catalog_only`

文件：`data/factor_research/catalog/library_manifest_2026-12-03_v2.json`  
SHA-256：`3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc`  
目录总数：258；`with_research_evidence=118`；`catalog_only=140`；`incremental_pass=11`。

重要语义：`scripts/build_factor_library_manifest.py` L95 用 `library_state = "research_evidence" if r391_row or effect else "catalog_only"`。因此 `catalog_only` 只表示“这份 manifest 的 R391/ablation 证据索引里没有记录”，**不等于从未被任何历史研究测试过**。manifest 生成于 2026-12-03 09:33，而 R575 结果生成于 2026-12-03 19:48、R578 结果生成于 2026-12-04 10:06，所以它也没有吸收 R575/R578 的新活动。

### 5.1 单维度分布（140 个）

| group | 数量 | data_class | 数量 | cross_section_type | 数量 |
| --- | ---: | --- | ---: | --- | ---: |
| 扩展数据 | 50 | price | 66 | unknown | 63 |
| 财务 | 29 | financial | 45 | stock_cross_sectional | 47 |
| 组合 | 20 | flow | 11 | market_level | 19 |
| 均线偏离 | 6 | macro | 7 | event_sparse | 10 |
| 波动率 | 6 | sentiment | 6 | industry_cross_sectional | 1 |
| 动量 | 5 | industry | 5 |  |  |
| 流动性 | 5 |  |  |  |  |
| 超买超卖 | 3 |  |  |  |  |
| 量价 | 3 |  |  |  |  |
| 反转 | 2 |  |  |  |  |
| 情绪与反转 | 2 |  |  |  |  |
| 价值/价格位置/收益形态/波动结构/涨停基因/行业动量/规模/资金拥挤/风险 | 各 1 |  |  |  |  |

### 5.2 `group × data_class × cross_section_type` 明细

| group | data_class | cross_section_type | 数量 |
| --- | --- | --- | ---: |
| 财务 | financial | stock_cross_sectional | 26 |
| 组合 | price | unknown | 20 |
| 扩展数据 | financial | stock_cross_sectional | 14 |
| 扩展数据 | macro | market_level | 7 |
| 均线偏离 | price | unknown | 6 |
| 扩展数据 | flow | market_level | 6 |
| 扩展数据 | sentiment | market_level | 6 |
| 波动率 | price | unknown | 6 |
| 动量 | price | unknown | 5 |
| 流动性 | price | unknown | 5 |
| 扩展数据 | flow | stock_cross_sectional | 3 |
| 扩展数据 | industry | event_sparse | 3 |
| 扩展数据 | price | event_sparse | 3 |
| 扩展数据 | price | stock_cross_sectional | 3 |
| 财务 | financial | unknown | 3 |
| 超买超卖 | price | unknown | 3 |
| 量价 | price | unknown | 3 |
| 反转 | price | unknown | 2 |
| 情绪与反转 | price | unknown | 2 |
| 扩展数据 | financial | event_sparse | 2 |
| 扩展数据 | flow | event_sparse | 2 |
| 价值 | price | unknown | 1 |
| 价格位置 | price | unknown | 1 |
| 扩展数据 | industry | industry_cross_sectional | 1 |
| 收益形态 | price | unknown | 1 |
| 波动结构 | price | unknown | 1 |
| 涨停基因 | price | unknown | 1 |
| 行业动量 | industry | stock_cross_sectional | 1 |
| 规模 | price | unknown | 1 |
| 资金拥挤 | price | unknown | 1 |
| 风险 | price | unknown | 1 |

`cross_section_type × future_data_status` 统计：`stock_cross_sectional` 为 30 clear + 17 unknown；`market_level` 为 19 clear；`event_sparse` 为 8 clear + 2 unknown；`unknown` 为 22 clear + 41 unknown；`industry_cross_sectional` 为 1 clear。

### 5.3 `market_level`（19 个，不可做股票截面 IC）

`ext_alt_hs300_etf_share_chg_3m`、`ext_alt_hs300_hs300_turnover_chg_20d`、`ext_alt_hs300_hs300_turnover_chg_20d_ext2017`、`ext_alt_hs300_if_net_short_chg_1m`、`ext_alt_hs300_margin_safety_chg_20d`、`ext_alt_hs300_northbound_net_buy_20d`、`ext_alt_hs300_ah_premium_chg_1m`、`ext_alt_hs300_cpi_yoy`、`ext_alt_hs300_m1_m2_scissors_chg_1m`、`ext_alt_hs300_pmi`、`ext_alt_hs300_ppi_yoy`、`ext_alt_hs300_shibor_3m`、`ext_alt_hs300_shibor_3m_chg_20d`、`ext_alt_hs300_market_breadth_above_ma20`、`ext_alt_hs300_market_emotion_score`、`ext_alt_hs300_market_profit_score`、`ext_alt_hs300_market_speculation_score`、`ext_alt_hs300_market_trend_score`、`ext_alt_hs300_nh_nl_diff_20d`。

这些只能做市场级时间序列/状态分析，不能把它们当作“股票级横截面因子”计算 IC。

### 5.4 `event_sparse`（10 个）

- 财务事件扩展：`ext_alt_hs300_express_surprise_60d`、`ext_alt_hs300_forecast_surprise_60d`（future_data_status 均为 `unknown`）。
- 竞价扫描：`ext_ext_auction_scan_auction_vol_ratio`、`ext_ext_auction_scan_auction_volume`、`ext_ext_auction_scan_auction_price`、`ext_ext_auction_scan_open_gap_pct`、`ext_ext_auction_scan_prev_close`（5 个，均为 clear/declared，但只有 1/40 有效日）。
- 行业事件：`ext_alt_hs300_mainline_leader_flag`、`ext_alt_hs300_mainline_strength`、`ext_alt_hs300_mainline_top1_flag`（3 个，clear）。

这些需要 event study/稀疏事件宽度门槛，不能按普通每日股票截面 IC 处理。

### 5.5 `stock_cross_sectional + future_data_status=clear`（30 个）

- 24 个财务因子：`accrual`、`cash_buffer_improvement_yoy`、`cash_to_assets_latest`、`cash_to_liabilities_latest`、`core_earnings_ratio`、`debt_ratio_latest`、`ep_latest`、`fcf_proxy_to_revenue_ttm`、`gross_margin_latest`、`management_expense_ratio_ttm_low`、`net_debt_to_equity_improvement_yoy`、`net_income_yoy_latest`、`net_margin_latest`、`net_margin_stability_8q_low`、`ocf_debt`、`ocf_ni`、`ocf_to_revenue_ttm`、`operating_margin_ttm`、`payables_to_cogs_ttm`、`pb_latest`、`revenue_yoy_latest`、`roa_ttm`、`roe_latest`、`sales_expense_ratio_ttm_low`。
- 6 个扩展因子：`ext_alt_hs300_holder_net_buy_count_90d`、`ext_alt_hs300_holder_net_buy_ratio_90d`、`ext_alt_hs300_pledge_ratio_chg_1m_low`、`ext_alt_hs300_cs_spread_60d`、`ext_alt_hs300_idio_vol_20d_low`、`ext_alt_hs300_idio_vol_60d_low`。

为什么“30 个”仍不是 30 个新研究：

1. 24 个财务因子在 `data/factor_research/automation/runs` 中有 12–27 个历史运行文件/每个；R569–R574 的当前统一口径 6 个因子全部 `rejected`，R568 的净利率稳定性也 `rejected`；旧财务因子研究已覆盖这些定义，不能把 `catalog_only` 当成 discovery gap。
2. 6 个扩展因子全部出现在 `scripts/research_r575_untapped_incremental_screen.py` 的 33 个候选列表中；R575 的 `metrics.finalists` 长度为 0，结论 `rejected`。其中 `holder_net_buy_count_90d` / `holder_net_buy_ratio_90d` 还是负增量，`cs_spread_60d`、`idio_vol_20d_low`、`idio_vol_60d_low` 与 stable7 高相关，R575 已给出否定/无独立增量的结果。
3. R578（2026-12-04）又把 `cs_spread_60d`、`idio_vol_20d_low`、`idio_vol_60d_low` 纳入 73-pair 宏观门控候选；这是同一历史样本的进一步组合研究，不是新的独立股票级因子。

因此，按当前目录与当前数据，**“真正可做的股票级新因子”= 0**。`unknown` 的 63 个横截面类型未定的价格/组合项不能直接宣称股票级新因子；`industry_cross_sectional` 也不是股票截面 IC。要产生新的因子证据，必须新增外部数据、改变因子定义/频率，或进行真正的前向采集。

## 6. 扩展表：v3 与 alt_hs300、最新数据、northbound

### 6.1 `alt_hs300_v3_2026_12_02` vs `alt_hs300`

| 项目 | `data/ext_data/alt_hs300` | `data/ext_data/alt_hs300_v3_2026_12_02` |
| --- | --- | --- |
| config SHA-256 | `a16bf68a0f9399bce68d2c8c5846d1b5d3646bca6136d090b6530b48379ca539` | `2e9c49c6348075d5fddcfbeb317e631d8675615ca20069ad2ed755520dce9a77` |
| config 业务字段 | 109 | 109 |
| Parquet 列 | 110（109 业务字段 + `symbol`） | 110（相同 schema） |
| 分区目录 | 2,163（2018-01-02…2026-12-02） | 2,163（同一日期集） |
| `part.parquet` 文件数 | 2,163 | 2,163 |
| 总行数 | 992,817 | 992,817 |
| 标的数 | 459 | 459 |
| tree hash（按 R578 `_tree_hash` 规则） | `f46b2555709f3013be93cbbb047b49bfbd6155e8434c9956b37c4630920a3657` | `735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f` |
| 额外文件 | 无 | `.research_internal`（SHA-256 `5540c828624984629ff5560462e44d87e928cd6f39e779cab22451138bfdcf37`） |

差异细节：

- 相对文件路径集合完全相同；两边的 `part.parquet` 都是 2,163 个。
- 有 **792 个分区**的 SHA-256 不同（其中首个 `date=2018-01-02`，最后 `date=2023-06-26`）；其余 1,371 个分区逐字节相同。
- 这 792 个分区的差异只落在 **`holder_net_buy_ratio_90d` 一个字段**，共 1,123 个数值单元格；差异为浮点末位（示例：`0.15000000000000568` vs `0.14999999999999858`；`-1.5100000000000158` vs `-1.5100000000000122`），行数、列数、symbol 集合、其他字段相同。
- 结论：v3 是内部版本化/重建产物，不是比 alt_hs300 更“新”的市场数据；它只是避免了部分浮点重建噪声并加了内部 marker，不能作为“新数据”产生新证据。

### 6.2 是否有比 v3 更新的扩展数据

- 没有更新的 `alt_hs300` 世代。`data/ext_data/alt_hs300_v2_2026_11_30` 与 `alt_hs300_event_parity_2026_11_30` 都只有 2,155 个分区、数据止于 2026-11-20，均早于 v3。
- `ext_auction_scan` 有一个数据分区 `2026-12-03`，比 v3 的数据日期晚 1 天，但它是独立的、filtered event table，不是 alt_hs300 的新版本，且审计只有 1/40 日。
- `ext_hy_ths` 的配置时间/错误状态较新（config 修改于 2026-12-03 10:00），但其 `part.parquet` 仍是 2026-10-16 的旧快照（5,581 行）；`ext_gn_ths` 只有 config、没有 `part.parquet`；两者都因缺少 `fuyao_api_key` 报错。它们不是比 v3 更新的有效数据。

### 6.3 northbound 字段状态

- 字段：`northbound_net_buy_20d`（两个目录 config 均有；catalog 映射为 `ext_alt_hs300_northbound_net_buy_20d`，`library_state=catalog_only`、`cross_section_type=market_level`、`data_class=flow`、`pit_status=declared`、`future_data_status=clear`）。
- 实际：在 `alt_hs300`/v3 共 992,817 行中，非空 738,531 行（74.39%），**0 个 0 值**；最后非空日 **2024-08-16**；之后全为空。
- `data/factor_research/research/northbound_source_retirement_2026-12-03.json`（SHA-256 `3b678fd3c3168899a4310a458a4ff10c18871d279b79d700efa2cbddbe6ce8f9`）：
  - `status="blocked_source_unavailable"`；`upstream.last_non_null_date=2024-08-16`；`staleness_trading_days=554`；`non_null_ratio=0.7439`。
  - 多个 AkShare 端点探测均 `usable_for_factor=false`；其中当前汇总端点返回 `0.0`，文件明确说该 0 不能当作真实净买额。
  - `decision`：保持 blocked，不从扫描/组合准入；**禁止补零、前向填充和合成替代序列**。
- 因此 northbound 不是“覆盖率不足待补”，而是已退役的 source；未来若没有新的独立数据源，不能产生新的北向因子证据。

## 7. 下一步：新证据路径、重复历史与用户决策

### 7.1 如果只能做一件事

**把 R578 转成一个固定的、每日只使用当日及以前数据的前向纸面研究策略，并从可验证的日期起累计不可回改的 paper ledger。**

为什么：

- R578 是当前唯一 `admitted_for_research` 的组合线；但它的 R577A pairs 来自同一历史样本，R578 本身明确不是独立 OOS。
- 2022-05-05…2026-11-05 已被 54 个 `scripts/research_*.py` 共用为 `END`，继续换门控/权重/窗口/子集只会增加同一数据上的试验次数，不会产生独立证据。
- 19 个 11-06…12-02 的分区是当前唯一“未参与 R578 选样”的 K 线数据；但必须先补齐日度名单和 7 个 stale macro，否则会把一个每天仅 2 个活跃因子的退化信号误称为 R578 前向验证。
- 这件事的最大价值不是短期收益率，而是把“历史样本上的 admitted_for_research”转成“未来可审计的 forward record”。在有了足够新数据后，再用原冻结参数做 guardian/derived analysis。

最小行动顺序（不写代码，仅是审计建议）：
1. 用户批准前向纸面验证（不产生订单/不生产启用）。
2. 固定 R578 的 13 因子、73 pair、18 阈值、窗口、成本、仓位规则；
3. 新增一个策略模块（§1.6）和只读历史数据快照，确保它不使用未来数据；
4. 从第一个有效日期起记录 target、score、active_factor_count、macro 状态和数据哈希；
5. 到 30 个新交易日后，按 `plan_new_data_window()` 和原参数做 guardian 复验；不要用 19 天做“提前结论”。

### 7.2 现在做只会重复历史的事情

- **在 `2022-05-05…2026-11-05` 同一段样本上再次换门禁、换权重、换窗口、换子集。** 54 个研究脚本以 2026-11-05 为 `END`；46 个以 2022-05-05 为 `START`；54 个使用 `RECENT_START=2025-10-14`。这是同一个已观察样本的重复试验。
- **把 R577A 的 73 个 pair 当作独立发现。** R577A 是对 R576 同一冻结 p 值的 pair-level 门禁修订，不是新样本；R578 也明确披露了 R577A 同一样本限制。
- **把 `catalog_only` 当作“未测因子池”再跑一轮增量筛选。** 24 个财务因子已有历史/自动化研究记录，6 个扩展因子全部已在 R575 的 33 个候选集中；R575 finalists=0、rejected。
- **在 19 个新 K 线上立即宣称“R578 前向验证”。** 成员名单缺 11-05 之后、7 个宏观字段 stale、3 个 idio 因子止于 11-20；静态诊断只有 2 个活跃因子/日，不能代表冻结策略。
- **把 R578 runner 的结果当作可交易/可纸面策略。** R578 的 known limits 和 output policy 已明确：不是独立 OOS、无 active version、无订单、无纸面目标、无生产启用。
- **继续从当前 AkShare 公开接口找北向替代。** 四个端点探测均不可用，当前汇总的 `0.0` 不能当净买额；应保持 blocked。
- **用 v3 相对于 alt_hs300 的差异当作“新数据”。** 差异只是一个字段的 1,123 个浮点末位单元格，行/列/schema 全同。
- **用 `ext_hy_ths` 旧快照做严格 PIT 行业研究。** 数据文件停在 2026-10-16，且缺 `fuyao_api_key`，只能作为当前分类/敏感性 proxy。
- **在 Guardian 还没有 profile 时等待或手动调用。** 当前 `data/user_data/strategy_guardian` 不存在，`data/research/guardian/runs` 为空；先建立可审计 baseline。

### 7.3 需要用户决策的任务

1. **是否允许把 R578 转为前向运行的研究策略草稿/纸面验证。** 这会产生新的 target ledger，但应保持 `active_version=null`、不下单、不生产启用；没有这一决定，R578 只能继续作为历史 runner。
2. **是否允许发布为非 `research_only` 的可见策略。** 现有 `backend/app/api/strategy.py::_get_public_strategy()` 对 `research_only=True` 返回 404；研究草稿即使能通过 worker/脚本运行，也不会出现在普通策略列表/前端。发布名称、是否显示、是否允许用户点击运行都需要产品决策。
3. **是否接受 11-06…12-02 的成员名单按 reconstruction_proxy 方式补齐，还是只从下一个真实采集日开始。** `daily_snapshots.parquet` 止于 11-05；`current_members.json` 是覆盖式当前快照（`backend/app/hs300/current.py::_write_cache()`），不是日度历史。用当前 300 回填 19 天会引入成员回看/幸存者偏差。
4. **是否配置 `fuyao_api_key` 并刷新 THS 行业表。** `ext_hy_ths` / `ext_gn_ths` 配置已启用但因缺凭据报错；`ext_hy_ths` 的 `part.parquet` 仍是 2026-10-16 快照。凭据由用户提供，审计不读取/不索取密钥。
5. **是否为 strict PIT 采购有 release timestamp 的外部数据源。** 当前公开源探针已判定无法达到 strict PIT；若业务需要严格 PIT，需要购买/接入带 historical vintage 的数据，而不是继续在本地打补丁。
6. **是否接受 R578 前向 tracking 先只做纸面、不做订单。** 现有 R578 output policy 已是 paper_target_generated=false；开启 paper tracking 是策略治理决定。

## 8. 证据哈希附录

### 8.1 关键代码

| 文件 | SHA-256 |
| --- | --- |
| `scripts/research_r578_macro_gated_portfolio.py` | `11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3` |
| `backend/app/strategy/research/factor_rank_research.py` | `e193cc66e131be3d771dc938ed4eac52f547966292cd339db00626a790c4116d` |
| `backend/app/strategy/builtin/factor_rank_research.py` | `3eb88af0ba8242811e22ba05ac676053a109c9e2447f4fd1f96ed9e786f4b61e` |
| `backend/app/backtest/guardian.py` | `fde1154faf60c62ced59e8e2b25df1a839c8a81effdc1132e6544f5ab3c2d40d` |
| `backend/app/backtest/strategy.py` | `2e8920c4c87655053eee0cd4cbf7f1f0290300a55cc7546afd9e38dd7cc34b75` |
| `backend/app/backtest/matrix.py` | `ae5a6ff344c8b1471b6db0f112c430e373139f48add6d964de583c2f80543132` |
| `backend/app/factor_research/extended_parameter_data.py` | `c4dad01fa0be23e13947bf46c5d91f775b1f991f5518f4122519167df0dfb819` |
| `backend/app/factors/ext_factors.py` | `1e9ffd97840e1bb9dcd4a84218d9c943aabd32aebdda35851736c9534f6b30c2` |
| `backend/app/services/mining_candidates.py` | `92cd9226260c84e98ed18fa07ec2500cdca08c3baede2c02d518ddc7f8287789` |
| `backend/app/api/strategy.py` | `fcef2e17199644241463bb1b7c354b91298fad918ba3845266b3a3ab2b1ab71c` |
| `backend/app/hs300/current.py` | `c8cde2799993f3aae333cec5145dbed06a9cd9c51b29f6646588aa3eba10b44c` |
| `backend/app/custom/auction_scan/__init__.py` | `9e1e5556a5e395da5d1bfc74aae32eb7537276463bb4c9d7b6573bc5a1b32515` |
| `backend/app/factor_research/policies.py` | `0493ce45a4a5119f17df73e904580c4e19c9cc29cffda50f6ffa71df496f23d8` |
| `backend/app/factor_research/audit.py` | `6317714dd7a633a5c941d5d192f6dba90100a38eae2419dc339956b677b2791e` |
| `scripts/research_factor_set_portfolio.py` | `45fbc6ca5b0a7132a4aa3e5e3f8f3c40bffec6db632ee77116c466405de872cf` |
| `scripts/research_r545_stable7_risk_budget.py` | `501fc04186ad22c9031bef245392895934a6d1d90cdf4cd7c79b6081665c41d8` |
| `scripts/research_r542_recent_failure_attribution.py` | `8e59208be7e04b757a4fbbe98ba260d33f4131cd8178fbbec94b1a399a6b29b2` |
| `scripts/research_r533_core_formal_portfolio.py` | `e07124ad667f36689045506664d873035b78d43c85e2a5460d423f261eba6abd` |
| `scripts/research_r576_macro_conditional_ic.py` | `d18126e811312b1b94774228447e5349551b3f32ba5664e58bcd8616558d77bb` |
| `scripts/research_r577a_pair_level_gate_amendment.py` | `792f1a53d90fdc3a57a2dcdca7a207b07eb4bc1fc6c338af60995015af00f509` |
| `scripts/research_r575_untapped_incremental_screen.py` | `5cb241cc3b619012ecea653eecb1961c9bc8ef5a37d6d3f208936842ab5cd1a4` |
| `scripts/build_factor_library_manifest.py` | `30c369a5601e7d38733fa2e7d98e6397ea98716a90d72c060f2547ce25a42ea8` |
| `scripts/build_research_data_manifest.py` | `c31cc20fc71a9b65fcb1e94ba255942459f90a2b356bd43786a66927f1652b0d` |

### 8.2 关键结果与审计文件

| 文件 | SHA-256 |
| --- | --- |
| `data/factor_research/research/r578_macro_gated_portfolio_preregistration.json` | `4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e` |
| `data/factor_research/research/r578_macro_gated_portfolio_result.json` | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` |
| `data/factor_research/research/r578_macro_gated_portfolio_result.md` | `02413c4853358e5e66725d625eed63ddec16ad515d0010c2cb67790db039e52a` |
| `data/backtest_runs/a3c29c0353.json` | `cf0fe27e6bf67b046a24f5958a0ef0c7aabf51ccfc46f756deb0c4bf7c8f308e` |
| `data/factor_research/research/r577a_pair_level_gate_amendment_result.json` | `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e` |
| `data/factor_research/research/r576_macro_conditional_ic_result.json` | `8dcf0e05f7ceb40d36943abc19d2ea4cfac717be39ff1829f4d81e8147e4aef5` |
| `data/factor_research/research/r575_untapped_incremental_screen_result.json` | `69278c681e2a75d0168377aae0eb2ae3d142a943d4223967a610e6ce2bb7241b` |
| `data/factor_research/research/r568_net_margin_stability_result.json` | `f46523c1f73a11cc24ad9eb7d024b542a04710b7acd15fa62fdcaaf58d46144a` |
| `data/factor_research/research/r569_cash_buffer_improvement_result.json` | `b4da140ff61a9425d3dbec993b8c83c0531c3ee9a86b227cf3fa8db27ea22859` |
| `data/factor_research/research/r570_net_debt_to_equity_improvement_result.json` | `6efa9029a78ec13732e92c7ae5192619835eb21576a693f5a60a2cd6821eef9a` |
| `data/factor_research/research/r571_cash_to_liabilities_result.json` | `1ae5b43b77ab6beadca2df1e332f2b78ffdc611d2bf80ca82ce1780a6d9397be` |
| `data/factor_research/research/r572_roa_ttm_result.json` | `8eb1ab41b9a2656c6d9e16d0269323b86010204650ace326a7e4daefa2405d7e` |
| `data/factor_research/research/r573_ep_latest_result.json` | `53cc2e737a18ebfa3e5fca7805f0ffdf5295ec7f7bcccc8988fa280f4d70a64b` |
| `data/factor_research/research/r574_operating_margin_ttm_result.json` | `f257fb70e0471d551bc7ec5f6aa0989ed04b94fa525d66f0eb61a1bd18cdc449` |
| `data/factor_research/pit/latest.json` | `b06894c62998f871d947126642af495a97263b356ca9f0cd647b7002c2c244de` |
| `data/factor_research/research/pit_source_availability_probe_2026-12-03.json` | `4bee514ef72d29de535b1c6c4a68374a921046edc4d738d15a198b4219e794d3` |
| `data/factor_research/research/research_data_manifest_2026-12-03_v7.json` | `96ecfc55041eefc25951348e65d463fbc5df972fed1ece37154656fb5c951c56` |
| `data/factor_research/catalog/library_manifest_2026-12-03_v2.json` | `3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc` |
| `data/factor_research/research/northbound_source_retirement_2026-12-03.json` | `3b678fd3c3168899a4310a458a4ff10c18871d279b79d700efa2cbddbe6ce8f9` |
| `data/factor_research/audits/latest_ext_auction_scan_summary.json` | `c97956900fba15dc0522b050dc32b3f2681e14791af6080930f9b6cef407bde9` |
| `data/ext_data/ext_auction_scan/config.json` | `7c1474cc0882adb23ea05f0d51de26906a3b2d9f81fc89f25621b7c2d6b6b79b` |
| `data/ext_data/ext_auction_scan/timeseries/date=2026-12-03/part.parquet` | `4fd09f55e8e7c4de586098bb57851b6b05c87c9e1902f130d5bedd1f60ccae55` |
| `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` | `3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d` |
| `data/factor_research/research/r526_unified_pit_bundle_window/industry_history.parquet` | `4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f` |
| `data/hs300/current_members.json`（当前读取时） | `592dbd6961cfce14b8ac1051a25efb629118fd84c5cccde5a431b96392080426` |

### 8.3 扩展表相关哈希

| 文件/目录 | SHA-256 |
| --- | --- |
| `data/ext_data/alt_hs300/config.json` | `a16bf68a0f9399bce68d2c8c5846d1b5d3646bca6136d090b6530b48379ca539` |
| `data/ext_data/alt_hs300/timeseries` tree hash | `f46b2555709f3013be93cbbb047b49bfbd6155e8434c9956b37c4630920a3657` |
| `data/ext_data/alt_hs300_v3_2026_12_02/config.json` | `2e9c49c6348075d5fddcfbeb317e631d8675615ca20069ad2ed755520dce9a77` |
| `data/ext_data/alt_hs300_v3_2026_12_02/timeseries` tree hash | `735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f` |
| `data/ext_data/alt_hs300_v3_2026_12_02/.research_internal` | `5540c828624984629ff5560462e44d87e928cd6f39e779cab22451138bfdcf37` |
| `data/ext_data/ext_hy_ths/config.json` | `55793ee00dd5a5ba90c2b584bd60574d80a4198bb85d6680dbf4b2ce62af6f6f` |
| `data/ext_data/ext_hy_ths/part.parquet` | `702605875a44b978baaef9a6815ad64561bf69c0cc25f803a65875df24dc41f2` |
| `data/ext_data/ext_gn_ths/config.json` | `537feea36b33821bfd8937b0074b642809a20081dd1b8805c5a463f6de5e670b` |

### 8.4 必读规范文件

| 文件 | SHA-256 |
| --- | --- |
| `AGENTS.md` | `f5fa658bd45ae26962d08fcf5ed9c9613a876682b456a629234071d52a574394` |
| `CONTRIBUTING.md` | `5fe00e4e8d3e0c4a44530efe0357024d9004baf74532c3413f693f3703690ad5` |
| `docs/research-standard.md` | `1de1232d32efbb0637d5d08ae96f49db753e51d92988e748d1f98a32e9da57d5` |
| `docs/backtest-evidence.md` | `a0f06965a7740279339d292525e601c955f7864bc803c7f877da55beaa1de79d` |

## 9. 审计边界与未执行项

- 未执行 `scripts/research_r578_macro_gated_portfolio.py`、任何 `research_*.py` runner、任何 pytest、任何回测/优化/guardian run。
- 未执行 `git add`、`git commit`、`git clean`、文件删除或仓库写入。
- 本报告对 R578 的“活跃因子 2/日”是只读数据覆盖诊断，不是新的 R578 收益结果，也不应登记为 research result。
- 需要以实际后续数据补齐后重新运行 R578/Guardian 才能产生“新证据”；本报告不把任何计划中的运行写成已完成。
