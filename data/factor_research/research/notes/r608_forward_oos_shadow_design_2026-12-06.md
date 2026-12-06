# R608 前向 OOS 影子监控设计预研

> 性质：只读预研笔记。未创建 runner、未发布 ledger、未写任何数据文件（本 notes 除外）、未执行同步或交易。
> 日期：2026-12-06；cwd=`/Users/ww/Project/hs300`。
> 结论上限：R608 是冻结 R578 规则的前向 shadow observation 设计；不生成订单、纸面目标、active_version 或生产配置。

## 0. 结论摘要

| 问题 | 结论 |
| --- | --- |
| 现有 paper 基础设施能否固定一个策略配置做每日影子运行 | 不能直接用于 R578。`paper` 是模拟盘账户/订单/成交/持仓域，不是研究影子观察；`paper_execution` 扩展能冻结普通策略配置并按日评估，但最终仍调用 `paper.create_order` 生成模拟订单。R578 不是已注册策略，且 R578 的 73-pair 宏观门控评分不在任何策略定义中。 |
| 能否记录每日选股/净值/成交约束而不生成真实订单 | `paper` 能记录模拟成交、持仓和定版 NAV，但记录方式是订单→成交→持仓→NAV；它不保存完整每日候选评分、落选原因和宏观可得时点。即使不接券商，paper 订单/账户本身仍是 R607 所说的“纸面目标”。 |
| 现有 paper 模式是否满足 R607 | **不满足。** R578 预注册 `output_policy.paper_target_generated=false`，`paper` 账户、模拟订单、成交和模拟持仓都属于 paper target；`paper_execution` 还显式调用 `paper.create_order`。R607 要求的是 research shadow observation，不是 paper trading strategy。 |
| PIT 成分每日可得性 | 官方 csindex 当前名单在 `backend/app/hs300/current.py`，6h TTL，官方失败可回退东方财富；但 `daily_pipeline` 不调用它，`data/hs300/current_members.json` 只保留最新名单，不自动形成每日历史快照。R526 PIT bundle 到 `2026-11-05`，R387 日快照到 `2026-11-20`；R387 只是 r526 的逐行一致超集，且 R578 所需字段只到 `2026-11-05`。 |
| 宏观 v5 是否每日自动更新 | **否。** `alt_hs300_v5_2026_12_06` 是一次性构建的静态数据集，2,162 个分区，`2018-01-02..2026-12-02`，112 列；`daily_pipeline` 没有宏观 scan 阶段；R600 repair 脚本是一次性、硬编码月份的修复，不是每日任务；`rebuild_macro_caches.py` 只补缺失文件、不刷新已有文件；`build_alt_factor_data.py` 是全量删除并重写 timeseries，不是增量构建。 |
| 官方 000300.SH benchmark 每日同步 | **是，代码路径在 `daily_pipeline` Step 2.3**：`index_sync.sync_and_persist_index_daily` 在工作日 15:35 盘后同步指数日K，默认 `pipeline_pull_index=true`；本地 `kline_index_daily` 的 `000300.SH` 现有 2,164 行，`2018-01-02..2026-12-04`。但本地缺 `2026-10-15` 一个交易日分区，R591/R592 的“覆盖到结束日”检查没有发现中间缺口，R608 必须逐交易日校验。 |
| 80% power 需要多少交易日 | 取决于日超额波动率。用 R578 全样本日超额标准差 0.747%/日，80% power 约 **1,900 个交易日（7.5 年）**；用 R578 recent（2025-10-14..2026-11-05）日超额标准差 1.130%/日，约 **4,300 个交易日（17.2 年）**；用 2026-11-06..12-02 的 19 日增量估计 0.888%/日，约 **2,675 个交易日（10.6 年）**。60/120/250 日窗口在 recent 口径下的 power 仅约 9%/11%/15%，远低于 80%。 |
| 推荐实现路径 | **新建独立 `scripts/research_r608_forward_oos_shadow.py`**，复用 R578 的 `_prepare`/`_run_window`/`build_score_panel` 与项目 `StrategyBacktestService.run_with_evidence`，不经过 `paper`/`paper_execution` 的订单路径。paper 只作为反向对照与纯函数参考。 |

一句话结论：R608 的“标准实现”不是给 paper 增加一个 shadow 开关，而是把 R578 的历史回测代码路径原样复用到每日前向数据上，并用独立的 append-only 研究观察账本记录 PIT 成分、宏观可得时点、选股、成交约束和 shadow NAV。

## 1. 现有 paper / shadow / monitor 基础设施盘点

### 1.1 代码清单

| 模块 | 能力 | 对 R608 的意义 |
| --- | --- | --- |
| `backend/app/strategy/paper.py` | 多账户虚拟资金；账户/订单/成交/持仓/NAV；`create_order`、`settle_day`、`daily_nav`、`overview`、`stats`；T+1、百股取整、涨跌停、滑点、佣金、印花税、除权、停牌顺延。 | 能模拟 paper trading，但会写 `data/paper/accounts/*` 的订单与成交台账；不是无订单的 research shadow。其纯函数（`apply_slippage`、`buy_fee`、`sell_fee`、`limit_prices`、`normalize_qty`）只能作为交叉校验，R578 的 2x/3x 成本参数与 paper 默认费用不同。 |
| `backend/app/strategy/paper_auto.py` | 监控/策略事件 → `paper.create_order` 自动跟单；支持 `match_kind=strategy/rule`、`side=auto`、固定金额/权益比例、cooldown、max_positions。 | 事件驱动、面向模拟盘订单；没有 R578 的 73-pair 评分、行业上限、持有期和止损状态机；不能作为 R578 shadow。 |
| `backend/app/strategy/paper_watch.py` | 把账户绑定的策略注入监控引擎为合成规则；合成事件只喂 paper，不进 SSE/告警/留痕。 | 证明“策略绑定”存在，但绑定对象是注册策略；R578 不是注册策略。合成事件不保存每日候选评分。 |
| `backend/app/custom/paper_execution/` | 官方模拟仓策略执行扩展；`snapshot.py` 冻结 META、参数、过滤、评分、买卖点、风控、股票池、仓位和费用；`service.py` 每日收盘确认后调用策略并 `paper.create_order`，支持 next_open。 | 最接近“固定配置每日执行”的现有能力，但它是 paper trading 策略扩展；生成模拟订单，且只支持已注册日线策略；不适用于 R578，也不满足 R607 的“不生成订单/纸面目标”。 |
| `backend/app/api/paper.py` | `/api/paper/*` 账户、下单、撤单、成交、持仓、NAV、统计、自动规则。 | 面向用户的模拟盘接口，不适合研究 shadow 的每日自动记录；R608 不应暴露交易接口。 |
| `backend/app/jobs/daily_pipeline.py` Step 2.8 | 每日 `paper_settle`：pending 订单撮合、除权、定版 NAV、`benchmark_close=000300.SH` 写入 `nav/daily.jsonl`。 | 证明 paper 有每日结算和 benchmark close，但其对象是 paper 账户，不是研究观察。 |
| `backend/app/services/quote_service.py` | 盘中监控 tick 中调用 `paper.evaluate_intraday`、`paper_auto.on_rule_events`，产生 paper 成交/自动订单事件并广播。 | 盘中实时 paper 路径；R608 是盘后日频 shadow，不需要且不应触发该路径。 |
| `backend/app/strategy/monitor.py` | 通用监控规则引擎（价格/信号/策略事件、告警）。 | 是通知/监控引擎，不是研究 shadow；R608 不复用其告警与推送语义。 |

注：`backend/app/services` 目录没有独立的 `paper.py`/`shadow.py`/`monitor.py` 研究服务；paper 域在 `backend/app/strategy`。与 paper 相关的 service 级接线仅有 `quote_service.py` 的盘中 paper 钩子、`stock_analyzer.py` 的 paper 持仓上下文注入和 `api_gateway.py` 的 `/api/paper` scope。`docs/paper-trading-plan.md` 顶部仍写“设计稿（未实现）”，但当前仓库实际已实现 `paper.py`、`paper_auto.py`、`paper_api` 和 `paper_execution`；应以代码和测试为准，不能按旧文档误判能力。

### 1.2 能否固定策略配置做每日影子运行

- `paper_execution` 可以冻结一个**已注册策略**的 META/params/filter/scoring/signals/risk/pool/sizing/fees，并每日在收盘确认后评估；其 `make_snapshot`/`check_revision` 思路可以作为 R608 的“冻结配置”参考。
- 但它不能冻结 R578：R578 不是 `data/strategies/` 中的策略，而是一个研究 panel + `StrategyBacktestService` 的组合回测；`paper_auto`/`paper_execution` 只匹配策略 ID 或监控规则 ID。
- `paper_execution` 仍生成 `paper.create_order` 的 `next_open` 模拟订单；即使账户没有真实券商通道，这也是 R607 明确排除的 paper target。

### 1.3 能否记录每日选股/净值/成交约束而不生成真实订单

现有 paper 的能力边界：

- 能记录：账户现金、订单状态、成交台账、持仓、定版 NAV、`benchmark_close`（000300.SH）、回合统计、最大回撤。
- 不能记录：每日全横截面候选评分、因子 support/active factor count、未入选原因、行业上限约束的完整决策树、宏观字段的 `effective_date/observed_at/age_days`、PIT 成分快照哈希、每日 shadow 选股与目标持仓的对应关系。
- 会生成：`data/paper/accounts/{account_id}/orders/*.json`、`fills.jsonl`、`positions.json`、`nav/daily.jsonl`。这些是模拟盘状态，不是研究观察记录。
- `paper.stats()` 只基于 NAV 和 FIFO 回合，没有官方 000300.SH 的日超额序列、tracking error 或 R578 的 cost-axis 比较；`paper.settle_day` 只是把 `benchmark_close` 放进 NAV 行，未计算超额统计。

### 1.4 “研究影子观察”与“paper trading 策略”的边界

| 维度 | Research shadow observation | Paper trading strategy |
| --- | --- | --- |
| 目的 | 冻结规则的独立前向 OOS 观察与证据积累 | 验证“是否敢按信号操作”的模拟交易 |
| 状态 | append-only 每日观察记录；无账户、无订单生命周期 | 虚拟账户、订单、成交、持仓、现金 |
| 订单 | 不生成任何订单；只记录 hypothetical fill / constraint | 生成 paper orders，撮合成 fills |
| 副作用 | 只写 R608 自己的研究目录；无 SSE/告警/webhook/UI | 可能触发告警、webhook、账户页面与自动跟单 |
| 输出 | 每日记录 + shadow NAV + 决策/约束证据 | paper NAV、持仓、回合统计、订单流水 |
| R607 兼容 | 可以，前提是隔离且不写 `data/paper` | 不兼容，属于 paper target |

结论：R608 必须采用左侧形态。`paper` 的纯函数与 `paper_execution` 的快照校验可以借鉴，但 R608 不得调用 `paper.create_order`、`paper._fill_order`、`paper.settle_day`、`paper.save_account` 或 `paper._write_nav_line`。

## 2. PIT 成分与宏观可得时点

### 2.1 官方 HS300 当前成分

代码路径：`backend/app/hs300/current.py`。

- 唯一来源：中证指数官方 `000300cons.xls`（csindex）；官方失败后降级东方财富 `push2.eastmoney.com`；两者都失败且无缓存时 `CurrentMembersError`，不回退历史快照。
- 代码没有直接调用 AkShare `index_stock_cons_csindex`；为避免 AkShare 的 requests 无 timeout，`_fetch_csindex_frame()` 直接下载同一官方 XLS 并自行映射列。数据源语义等价，但 R608 应把“直接 XLS”作为实现事实记录，不要假定中间层是 AkShare 函数。
- 校验：默认 `HS300_MEMBER_COUNT=300`；解析后必须为 300 只，否则视为失败。
- 缓存：`data/hs300/current_members.json`；`CACHE_TTL_SECONDS=6*60*60`（6 小时）。
- 关键缓存语义（R608 必须显式处理）：
  1. 6 小时内缓存直接返回；
  2. 缓存过期时，`load_current_members(refresh=False)` 会先返回旧缓存并在后台刷新；
  3. 即使 `refresh=True`，如果同步 fetch 失败且存在旧缓存，函数仍会返回旧缓存；
  4. 只有在“没有缓存且 fetch 失败”时才抛 `CurrentMembersError`。
  因此“6h TTL fail-closed”只对无缓存成立；R608 不能仅依赖 `load_current_members()` 的返回值，必须自己校验 `fetched_at` 的年龄、`as_of`、`source`、成员数和名单哈希。
- 当前缓存实测：`as_of=2026-12-04`，`fetched_at=2026-12-06T20:29:49+08:00`，`count=300`，`source=csindex`。
- `daily_pipeline` **不调用** `load_current_members()`；`current_members.json` 只保存最新名单，`_write_cache` 是覆盖写。R608 需要每日把完整名单（或完整名单 + SHA-256）复制到自己的 `snapshots/membership/YYYY-MM-DD.json`，否则无法证明当日的 PIT 成分。

历史 PIT 边界：

| 文件 | 覆盖 | 用途/限制 |
| --- | --- | --- |
| `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` | `2020-12-31..2026-11-05`，424,200 行 | R578 使用的历史 PIT research bundle；R578 训练/验证/近期的历史成员边界。 |
| `data/research/r387_membership/daily_snapshots.parquet` | `2020-12-31..2026-11-20`，427,500 行 | 与 r526 在共同 session 逐行一致，是 r526 的超集；但 R579-WX2 明确指出其 R578 所需字段只到 2026-11-05，不能当成独立的更长 PIT 窗口。 |
| `data/hs300/current_members.json` | 只有最新一日 | 不是历史 PIT；不能在首次运行前回填到 2026-11-06..2026-12-04。 |
| `data/factor_research/research/r526_unified_pit_bundle_window/industry_history.parquet` | `1990-01-01..2026-10-14` | 行业 PIT 历史只到 2026-10-14；之后只能用冻结的当前行业映射作 proxy，并记录“非 PIT 行业快照”。 |

R608 的规则建议：

- 观察日 `T` 的成员名单必须在 `T` 收盘后重新获取（`refresh=True` 或直接 `fetch_current_members()`），并记录 `as_of/fetched_at/source/count/members_sha256`。
- `fetched_at` 年龄超过 6 小时、`count != 300`、`source` 不在 `{csindex, em}`、名单哈希与 `_read_cache` 不一致，任何一项即 `data_gap`，该日不计入有效观察窗口。
- 禁止把 `data/hs300/current_members.json` 的最新名单回填到过去的观察日；每日从 `T` 起向前记录，不追溯。
- 历史回放（`shadow_start` 之前）继续用 r526 的 `daily_snapshots.parquet`，不要用 `current_members.json` 替换历史成员；`shadow_start` 之后用每日官方快照。这个拼接点必须写入预注册和每日记录。

### 2.2 宏观数据 v5 与可得时点

`data/ext_data/alt_hs300_v5_2026_12_06/` 是由 R600 一次性构建的研究数据集：

- 2,162 个分区；`2018-01-02..2026-12-02`；每分区 459 行；112 列；tree SHA-256 `0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952`。
- `config.json` SHA-256 `64c2c5cada130bebdd4750f43e9d1a70294413557c13980ce5032e6049f53617`。
- v5 修复 6 个字段：`hs300_turnover_z`、`margin_safety_z`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`shibor_tightness_z`、`hsi_rel_hs300_20d`。
- 仍有已知缺口：
  - `ah_premium_z`、`ah_premium_chg_1m`：v5 尾部 33/33 天为 null，最后有效日 `2026-10-16`；R577A 中这两组字段涉及 17 个 confirmed pair。
  - `shibor_3m`、`shibor_3m_chg_20d`：raw cache 到 `2026-11-13`，之后在 v5 尾部恒定；`shibor_3m` 涉及 2 个 confirmed pair，属于“非空但陈旧”的隐性污染，不能只看 null。
  - `hsi_mom_20d`、`hsciei_mom_20d`、`hsi_rel_hs300_20d` 在 v5 中已随 R600 的 HK cache 刷新；但 HSI/HSCEI 没有标准 `daily_pipeline`/service 入口，只有 R600 的 research fetch 脚本。
  - `hs300_turnover_z_ext2017`、`hs300_turnover_chg_20d_ext2017` 不在 R578 的 18 个宏观变量内，但 v5 有 1 天缺口（2026-12-02），若未来研究使用需另判。
- R600 构建语义：`build_alt_factor_data.py` 对多数月度 scan 使用 `record_date + 1 day` 作为 `effective_date`，并只保留 `age 0..45 days`；因此月度值并非月末当天可得，且 45 天后会变为 null。这里的“可得时点”是数据集内推断出的最早可用日，不是原始公告/采集时间。
- `scripts/audit_macro_gate_point_in_time.py` 的审计结论是 `point_in_time_not_proven`：数据分区日期是 as-of/构建日期，provider collection time 和原始 publication timestamp 没有记录。R608 只能从**当前运行时刻起**记录 `observed_at`，不能把历史 v5 分区伪装成严格 PIT。

R600 repair 脚本的性质：

| 脚本 | 性质 | 能否每日重跑 |
| --- | --- | --- |
| `scripts/repair_r600_build_local_scans.py` | 硬编码 `NEW_MONTHS=[2026-09-30, 2026-10-30]`，重建 r197/r201/r198 daily cache，以 2026-08-31 为锚点 append-only 生成 scan。 | 否；不是每日增量任务。重复运行仍只处理这两个月，并覆盖 `data/research/r600_repair` 下的修复产物。 |
| `scripts/repair_r600_fetch_margin.py` | 调 `ak.stock_margin_account_info()` 全量写 margin cache。 | 技术上可重抓，但没有调度、没有增量/幂等契约；不是 daily pipeline 组件。 |
| `scripts/repair_r600_fetch_hk.py` | 调 `ak.stock_hk_index_daily_sina` 刷新 HSI/HSCEI，覆盖旧 cache。 | 同上；无调度，且需人工核对 11-04 后变化。 |
| `scripts/repair_r600_fetch_ah.py` | AH 外部抓取入口；当前 `stock_zh_ah_spot_em` 返回 ProxyError，输入缺失时 fail-closed。 | 否；当前环境 blocked，不能作为每日 feed。 |
| `scripts/repair_r600_build_external_scans.py` | 从 margin cache 生成 r196 append-only scan；AH 输入缺失记录 blocked。 | 否；硬编码旧 scan 锚点与两个新月份，不是每日任务。 |
| `scripts/repair_r600_verify_v5.py` | 固定 v5 tree hash/分区/字段验证。 | 只验证固定 v5，不生成新数据。 |
| `scripts/rebuild_macro_caches.py` | 只对缺失文件抓取，已存在文件直接 `continue`。 | 否；不会刷新已有 cache。 |
| `scripts/build_alt_factor_data.py` | `_write_partitions()` 先 `shutil.rmtree(out_root)` 再全量重写所有分区；末尾 `ext_factors.ensure_synced`。 | 否；不是增量构建，不能与正在运行的 shadow 共享同一 directory 原地重建。 |

宏观每日可得性结论：

- `daily_pipeline` 没有 macro stage；只有 Step 2.6 的 `regime_builder.compute_regime_incremental`（本地价格聚合，默认 `pipeline_regime_enabled=false`，当前 preferences 为 true）和 Step 2.7 的 mainline；它们不是 R578 的 18 个宏观 scan 字段。
- `alt_hs300_v5_2026_12_06` 停在 `2026-12-02`，不会自动推进到下一个交易日。
- R608 若直接使用 v5，只能对 `<=2026-12-02` 的日期做历史回放；`2026-12-03` 之后必须由新的增量宏观/因子构建任务生成，否则标记 `data_gap`，不能把 v5 最后值向前 carry-forward。
- 宏观字段的 `effective_date`、`observed_at`、`age_days`、`source_sha256`、`scan_generated_at` 必须逐字段写入每日记录。尤其要记录：
  - `record_date`：scan 的月度/日度记录日；
  - `effective_date`：`record_date+1`（按 builder 语义）；
  - `observed_at`：R608 实际读取/抓取的时间；
  - `age_days = observation_date - effective_date`；
  - `stale = age_days > 45`（月度 scan 的 pre-registered cap）。
- 如果 18 个宏观变量中任何一个在当日为 null 或超过 age cap，R578 的实际 `build_score_panel()` 会用 `fill_null(0.0)` + 固定分母把该 pair 当作“未激活”，而不是报错；这会把数据缺口静默转化为策略降权。R608 必须把这种日期标成 `macro_degraded`，并在确认窗口中排除；不能把“null-as-zero”的降级结果当作严格 R578 OOS。

### 2.3 其他数据源的每日可得性

| 数据 | 当前状态 | R608 结论 |
| --- | --- | --- |
| 个股日K / enriched | `daily_pipeline` 工作日 15:35，本地 `kline_daily_enriched` 当前到 `2026-12-02`；下一次正常运行会补 12-03/12-04/12-07 | 可作为每日 shadow 主价格源；必须检查 `latest_date == observation_date`。 |
| 000300.SH 指数日K | `daily_pipeline` Step 2.3 已覆盖，默认 `pipeline_pull_index=true`；本地到 `2026-12-04` | 可用；但需逐交易日校验，当前缺 `2026-10-15`。 |
| 财务数据 | `FinancialScheduler` 是独立调度器；`main.py` 以 `auto_schedule=False` 启动，默认只支持手动同步；`financial_sync_times` 当前五张表均为 `2026-10-16` 左右 | `daily_pipeline` **不覆盖**财务数据；“日K/指数/财务”不能视为同一条每日管线。R608 需要为财务字段记录 `latest_sync_at` 和可用滞后，缺失时标 degraded。 |
| 行业分类 | `industry_history.parquet` 到 `2026-10-14`；`runtime["industries"]` 是当前映射 | 只能冻结当前行业映射作 proxy；记录 `industry_snapshot_sha256` 与非 PIT 限制。行业上限 3 的判定必须用这一冻结映射。 |
| HS300 成分 | 见 2.1 | 需新增每日快照；不能依赖 `daily_pipeline`。 |
| 宏观 scan | 见 2.2 | 需新增增量构建/抓取；v5 不是每日 feed。 |

## 3. 官方 benchmark：000300.SH

### 3.1 代码路径

`backend/app/jobs/daily_pipeline.py` Step 2.3：

- `pull_index = preferences.get_pipeline_pull_index()`；默认 `True`（`backend/app/services/preferences.py:460-462`）。
- 调用 `index_sync.sync_index_instruments(repo, pull_index=True, pull_etf=False)` 同步指数维表。
- 调用 `index_sync.sync_and_persist_index_daily(...)`，从本地 `kline_index_enriched` 最新日期补到 `cn_today()`；`sync_and_persist_index_daily` 会读取 `repo.get_index_instruments()` 并过滤 `asset_type != etf`。
- 本地 `data/instruments_index/instruments_index.parquet` 含 `000300.SH`；`data/kline_index_daily` 的 `000300.SH` 共 2,164 行，`2018-01-02..2026-12-04`。
- 调度默认：工作日 15:35，`misfire_grace_time=3600`；如果进程未运行或任务被跳过，当日不会自动补。

### 3.2 R591/R592 的 benchmark 结论

- R591 的 `data_gap` 是运行时 `000300.SH` 只到 `2026-11-20`，不是 `daily_pipeline` 缺少指数同步步骤；R592 手动同步到 `2026-12-02` 后解决。
- R592 `benchmark_coverage` 只检查 `end >= required_end`，没有检查中间 session 是否缺失；本地实际缺 `2026-10-15` 的 `kline_index_daily` 分区。R608 必须做**逐交易日**覆盖检查（以 `kline_daily_enriched` 的交易日历为准），任何缺失日 `data_gap`，不得用等权 HS300 代理替代官方基准。

### 3.3 R608 benchmark 记录

- 每日记录 `benchmark.symbol="000300.SH"`、`close`、`date`、`source="kline_index_daily"`、`partition_path`、`sha256`。
- 以 shadow 首日为基准净值 1.0；`benchmark_nav_t = close_t / close_first`。
- 如果 `close_t` 缺失或 `date != observation_date`，该日 `data_gap`；若连续缺失超过 1 个交易日，触发 `monitoring_invalid` 停止（见 4.4）。
- 不使用 `kline_index_enriched` 的复权字段（指数不复权）；只用 raw close。

## 4. 最短观察窗与停止条件

### 4.1 统计口径

单侧 t 检验，`H0: 日均超额 = 0`，`H1: 日均超额 > 0`，`α=0.05`，`power=0.80`。近似公式：

```text
N = ceil( ((z_0.95 + z_0.80) * σ_daily_excess / (μ_annual / 252))^2 )
z_0.95 + z_0.80 = 1.6449 + 0.8416 = 2.4865
```

其中 `σ_daily_excess` 为日超额收益（策略日收益 - 000300.SH 日收益）的样本标准差；`μ_annual` 为待检测的年化超额。最终检验建议用与 R578 `_excess_p_value` 一致的 **Newey-West lag=20 单侧 t**，上述 iid 公式只用于预注册样本量估算；若日超额有正自相关，所需 N 会更大。

### 4.2 只读复算的日超额统计

为获得真实日超额波动率，本报告用当前 R578 runner 的 `R578._prepare`、`R533.build_formal_config`、`StrategyBacktestService.run` 在内存中复现 2x 曲线（关闭 `backtest_matrix_disk_cache_enabled`，`include_curves=True`，未调用 `run_with_evidence`、未写任何研究数据）。复现结果与已发布结果一致：

- full 2x：annual_return `0.1262`、total_return `0.6754`、MDD `-0.1638`、n_trades `204`，与 R578 发布值一致；
- recent 2x：annual_return `0.0161`、total_return `0.0165`、MDD `-0.1227`、n_trades `56`，与 R578 发布值一致；
- extended recent 2x：annual_return `0.0182`、total_return `0.0201`、MDD `-0.1227`、n_trades `60`，与 R592 发布值一致；
- validation 2x：annual_return `0.2263`、total_return `0.1625`、MDD `-0.0739`、n_trades `38`，与 R578 发布值一致。

因此下表是诊断性只读复算，不是新的正式结果：

| 窗口 | 有效交集交易日 | 日超额均值 | 日超额标准差 | 年化超额波动率 | 80% power N（μ=10.76%/年） | 250 日 power |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| full：2022-05-05..2026-11-05 | 1,092 | +0.0432% | 0.7470% | 11.86% | 1,892 | 22.9% |
| recent：2025-10-14..2026-11-05 | 257 | +0.0415% | 1.1301% | 17.94% | 4,331 | 14.7% |
| extended recent：2025-10-14..2026-12-02 | 276 | +0.0431% | 1.1132% | 17.67% | 4,203 | 15.0% |
| validation：2025-01-01..2025-10-13 | 185 | -0.0189% | 0.5249% | 8.33% | 934 | 36.0% |

补充：

- 2026-11-06..2026-12-02 的 19 日增量：日均 `7.30224e-05`，日标准差 `0.8882%`，年化 `14.10%`；按 μ=10.76% 得到 N≈2,675 日。
- 本地 benchmark 缺 `2026-10-15`，full 交集少 1 个交易日；该日不补值，R608 应按缺失日记录 `data_gap`。
- R578 的 published `excess_sharpe` 是“年化超额 / 策略年化收益/Sharpe 代理”，不是日跟踪误差 Sharpe；R608 的预注册统计应直接使用日超额收益序列，不能把 published `excess_sharpe` 当作 tracking-error Sharpe。

### 4.3 最短观察窗建议

关键结论：**60/120/250 个交易日都不可能达到 80% power**。即使使用最低的 validation 日超额波动率 0.525%/日，250 日 power 也只有 36%；使用 recent 1.130%/日只有约 15%。因此：

- **最短运行观察窗（operational minimum）**：**250 个有效交易日**。它只用于验证数据完整性、PIT 快照、成交约束记录和风险停止，不得用于宣称“前向 OOS 成功”或“超额显著”。
- **统计确认窗（confirmatory window）**：
  - 按 recent 日超额标准差 1.130%/日、μ=10.76%/年：**4,300 个有效交易日（约 17.2 年）**；
  - 按 full 日超额标准差 0.747%/日、μ=10.76%/年：**1,900 个有效交易日（约 7.5 年）**；
  - 若按 R578 的 8% 年化超额门槛（更符合“目标不得由近期表现驱动”）：full 口径约 3,423 日（13.6 年），recent 口径约 7,835 日（31.1 年）。
- 推荐预注册写法：**运行窗 250 日 + 确认窗下限 1,900 日、上限 4,400 日**；在 250 日结束时用实际日超额标准差按上述公式重新计算 `N_final`，并预注册 `N_final = max(1900, ceil(...))`，最多 4,400 日。如果在 250 日时实际 σ 已超过 1.0%/日，则直接按 4,400 日上限执行。这个“样本量重估”必须在预注册中固定为公式，不能根据中间收益方向调整。
- 预注册的**成功门槛**建议采用 R578 的 8% 年化超额（最小经济效应），而不是近期的 10.76%；10.76% 只用于上述功率示例。采用 8% 时 N 更大（full 口径约 3,423 日、recent 口径约 7,835 日），250 日更不可能达到 80% power。
- 如果治理上只能接受 250 日，则只能写“运行验证通过/未通过”，不能写“80% power 前向 OOS 通过”；否则是统计误导。

### 4.4 预注册停止条件

以下阈值用 **2x 主口径**；3x 作为压力口径同时记录，阈值适当放宽。

**A. 绩效硬停止（任意时点，盘后判定）**

| 条件 | 2x | 3x | 校准依据 |
| --- | ---: | ---: | --- |
| 累计超额（相对 NAV：策略 NAV / 000300 NAV - 1）从 shadow 首日起 ≤ | **-30%** | **-35%** | R578 full 2x 超额最大回撤约 -25.0%，recent 约 -20.7%；-30% 留出 5pp 误差缓冲。 |
| 滚动 60 日累计超额 ≤ 且连续有效交易日 ≥ 10 日 | **-20%** | **-25%** | R578 full 最差滚动 60 日约 -16.6%，recent 约 -15.1%；-20% 不触发历史正常回撤。 |
| 连续 4 个不重叠 60 日块累计超额均 < 0 | 停止 | 停止 | R578 full 历史最多连续 3 个负块；4 块表示持续衰减，不是单次回撤。 |

**B. 数据完整性停止（先 suspended，后 terminated）**

- 连续 5 个交易日出现 `data_gap` → `suspended`，暂停计入窗口；连续 20 个交易日无法恢复 → `terminated_data_invalid`。
- 任一 `daily_pipeline` 的 `latest_daily_date != observation_date` 或 `kline_daily_enriched` 未到当日 → 当日 `data_gap`，不能拿旧日期冒充当日。
- HS300：`fetched_at` 距观察时点 > 6h、`count != 300`、`source` 不在 `{csindex, em}`、名单哈希与当日快照不一致 → `data_gap`；连续 5 日 → suspended。
- benchmark：`000300.SH` 任一交易日缺失 → `data_gap`；连续超过 1 个交易日 → `terminated_benchmark_invalid`，不得用等权 HS300 或 carry-forward 替代。
- macro：18 个变量中任一变量当日 null、age > 45 天、source hash 与冻结 v5 不符、v5 tree hash 与预注册不符 → `data_gap`；不得把 null-as-zero 降级结果计入确认窗。
- 因子覆盖：当日 score 非空成员 < 90%×300 或有效横截面 < 30 → `data_gap`；连续 5 日 → suspended。
- 任何 `spec_sha256`、`prev_record_sha256`、`record_sha256` 链校验失败 → 立即 `terminated_integrity`。

**C. 时间停止**

- 在 `N_final` 个有效交易日结束时，若 Newey-West lag=20 单侧 t ≤ 1.645，或年化超额 ≤ 0：结论 `forward_oos_failed`，停止 R578 扩展，不再用新参数救援。
- 若 t > 1.645 且年化超额 > 0：结论 `forward_oos_passed_research_only`；R578 仍保持 `admitted_for_research`，不得自动升级 active/production；需要另开治理流程。
- `N_final` 到达前不因“看起来显著”提前宣布成功；只允许因上述硬停止/数据无效停止。

**D. 禁止条款**

- 停止后不得在同一 R608 观察期内改因子、改宏观阈值、改参数、改成本轴、改 benchmark 或重设起点。
- 任何规则变化必须新建研究 ID（如 R608A）并重新预注册；R578 历史结果、R577A pair 集和 v5 tree 不得改写。
- 5x 成本只作 warning，不进入硬停止；2x/3x 是预注册成本轴。
- 如果 AH 源短期无法修复、但项目仍希望开始记录，只能另立 `R608D_macro_degraded` 观察（明确 18 字段不完整、不能与 R608 主结果合并）；R608 主观察必须等 18 个宏观字段满足可得性规则后再启动。

## 5. 实现路径推荐

### 5.1 结论：新建独立 runner，不在 paper 上加 shadow 模式

推荐新建 `scripts/research_r608_forward_oos_shadow.py`（本报告不创建）。理由：

1. R578 不是已注册策略，`paper_auto`/`paper_execution` 的 strategy-id 绑定无法表达 73-pair 宏观门控评分。
2. paper 的订单/成交/持仓域天然产生 paper target，违反 R607。
3. paper 不记录每日候选评分、support/active factor count、落选原因和宏观可得时点；这些是 R608 的核心证据。
4. paper 的费用默认值与 R578 的 2x/3x 成本模型不同（paper 默认 commission 0.00025、stamp 0.001、slippage 5bps；R578 2x 为 0.0004/0.0005/10bps）；paper 的涨跌停是简化口径，R578 使用矩阵里的 `limit_up_locked/limit_down_locked/tradable`。
5. 独立 runner 可以 append-only、headless、可重复、可按日校验哈希链，不触发 UI/告警/webhook/自动跟单。

### 5.2 推荐的每日运行架构：复用 R578 代码路径，而非重写组合模拟

核心思路：**每天从固定 shadow_start 重新运行冻结 R578 的完整回测路径到当日 T**，用同一 `R578._prepare` + `R578._run_window` 产生曲线和 trades；只取最后一天作为 shadow 观察，不重写 paper 订单/账户。

补充一个必须正视的事实：R578 `public()` 只发布 stats/trade_count/formal_evidence，已发布 JSON 明确丢弃 `curve`/`trades`；`data/backtest_runs` 的 `outputs={}` 且只存 `result_summary` 六项。因此 R608 不能从 R578 冻结结果反推每日持仓或重建曲线，只能从原始数据按同一代码路径重跑。

- 复用 `R578.build_score_panel`：通过类似 R591 `_PatchedR578Data` 的 forward data adapter 注入：
  - `_load_membership`：r526 历史 PIT + 每日官方快照；
  - `_load_price_panel`：`kline_daily_enriched` 到 T；
  - `_load_factor_frame`：v5 历史 + 每日 forward factor extension；
  - `_load_macro_frame`：v5 历史 + 每日 forward macro snapshot。
- 复用 `R578._prepare(runtime, service, panel, shadow_start, T)` 和 `R578._run_window(..., cost_label="2x"/"3x", score_field="score", sizing="equal")`；`_run_window` 内部调用 `service.run_with_evidence`，满足 `docs/research-standard.md` 的 project chain、persistence、lookahead、execution_timing 要求。
- 不要调用 `paper.create_order`/`paper._fill_order`/`paper.settle_day`；运行结果只写 R608 observation 目录和正常 `data/backtest_runs` formal evidence manifests（由 `run_with_evidence` 产生，作为证据引用）。
- 如果每日全量 replay 在窗口变长后变慢，可后续增加“从 shadow_start 起的增量状态缓存”，但第一版优先正确性和可审计性；本报告不实现。

### 5.3 每日输入 / 输出 / 存储

输入：

1. `spec/frozen_r578.json`（R608 冻结 spec，含 5.4 的全部哈希和规则）；
2. `kline_daily_enriched` 最新分区（T）；
3. `kline_index_daily` 的 `000300.SH`（T）；
4. `data/hs300/current_members.json` 当日 `fetch_current_members()` 结果；
5. v5 `timeseries` 与 forward macro/factor extension（T）；
6. 财务/股东/基金/龙虎榜/两融等因子源（含 `latest_available_at`）；
7. 前一日 R608 记录与 `manifest.json`（哈希链）。

输出（建议目录）：

```text
data/factor_research/research/r608_forward_oos_shadow/
  preregistration.json
  preregistration.json.sha256
  spec/frozen_r578.json
  spec/frozen_r578.json.sha256
  daily/YYYY-MM-DD.json             # 每日权威记录（含 membership/macro/selection/nav）
  daily/YYYY-MM-DD.json.sha256
  scores/YYYY-MM-DD.parquet         # 全 300 只候选的 score/core_score/active_factor_count/rank
  scores/YYYY-MM-DD.parquet.sha256
  snapshots/membership/YYYY-MM-DD.json
  snapshots/macro/YYYY-MM-DD.json
  ledger.jsonl                     # append-only 每日记录路径+record_sha256
  manifest.json                    # 最新 head、有效天数、data_gap 天数、停止状态
```

不要创建：`data/paper/`、`orders/`、`fills.jsonl`、`positions.json`、`active_version`、`production` 配置。

每日记录至少包含：

```json
{
  "schema_version": "r608.shadow.v1",
  "research_id": "R608",
  "observation_date": "YYYY-MM-DD",
  "signal_date": "YYYY-MM-DD",
  "fill_date": "YYYY-MM-DD",
  "run_at": "ISO8601",
  "status": "ok|data_gap|suspended|terminated",
  "spec_sha256": "...",
  "preregistration_sha256": "...",
  "prev_record_sha256": "...",
  "record_sha256": "...",
  "membership": {"as_of": "...", "fetched_at": "...", "source": "...", "count": 300, "sha256": "..."},
  "macro": {"dataset_id": "alt_hs300_v5_2026_12_06", "data_asof": "...", "tree_sha256": "...", "fields": {}, "missing_fields": [], "stale_fields": []},
  "scores": {"file": "scores/YYYY-MM-DD.parquet", "sha256": "...", "rows": 300},
  "selection": {"targets": [], "buys": [], "sells": [], "blocked": [{"symbol": "...", "reason": "..."}]},
  "execution": {"matching": "open_t+1", "shadow_fills": [], "constraints": {}},
  "portfolio": {"cash": 0.0, "market_value": 0.0, "nav": 0.0, "positions": []},
  "benchmark": {"symbol": "000300.SH", "close": 0.0, "nav": 1.0},
  "metrics": {"daily_return": 0.0, "daily_excess": 0.0, "cumulative_excess": 0.0, "rolling_60d_excess": 0.0},
  "stop": {"status": "none|triggered", "trigger": null, "details": {}},
  "limitations": []
}
```

### 5.4 预注册冻结项

R608 预注册必须冻结：

- 研究 ID/type：`R608`；每日 shadow 记录按 `diagnostic_simulation` 处理，不发布 research conclusion。只有在预注册确认窗结束、且通过 `docs/research-standard.md` 的 GBM/标准验证后，才可由单独流程提交一个 `project_formal` 最终结果；在未完成标准验证前不得宣称 formal。
- 规则来源：R578 result/prereg/runner 哈希；R577A result/prereg/runner 哈希；73 confirmed pairs canonical hash `913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`。
- 13 个因子及方向：
  - high：`dividend_yield`、`fund_holding_ratio_low`、`holder_top10_share_chg_qoq`、`holder_top10_share_chg_yoy`、`lhb_event_count_20d_low`、`lhb_inst_net_buy_ratio_20d`、`short_ratio_low`、`idio_vol_20d_low`、`idio_vol_40d_low`、`idio_vol_60d_low`、`vol_of_vol_20d_low`、`vol_of_vol_60d_low`；
  - low：`cs_spread_60d`。
- 18 个宏观变量：`ah_premium_chg_1m`、`ah_premium_z`、`cpi_yoy`、`hs300_turnover_z`、`hsciei_mom_20d`、`hsi_mom_20d`、`hsi_rel_hs300_20d`、`m1_m2_scissors`、`m2_yoy`、`margin_safety_z`、`market_breadth_above_ma20`、`market_trend_score`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`pmi`、`qvix_z_252`、`shibor_3m`、`shibor_tightness_z`。
- 评分语义：实际 `R578.build_score_panel()` 的 null-as-zero + 固定分母（不是预注册文字里的 non-null 分母）；`MIN_ACTIVE_FACTORS=2`；`support>=0.5`；`MIN_CROSS_SECTION=30`；`SIGNAL_HORIZON=5`。R599 已审计这一差异；R608 要复现实际 R578 代码，不擅自改成 null-aware。
- 执行参数：`MAX_POSITIONS=10`、`MAX_HOLD_DAYS=60`、`INDUSTRY_CAP=3`、`STOP_LOSS=-0.12`、`trailing_stop=None`、`entry_score=70`、`exit_score=40`、`top_rank=20`、`max_new_positions_per_day=None`、`position_sizing=equal`、`max_exposure_pct=1.0`、no leverage。
- 成本轴：2x `fees_pct=0.0004, commission_pct=0.0004, stamp_tax_pct=0.0005, slippage_bps=10`；3x `0.0006/0.0006/0.0005/15`；5x 只作 warning `0.001/0.001/0.0005/25`。
- 数据版本：v5 tree hash `0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952`；v5 config hash `64c2c5cada130bebdd4750f43e9d1a70294413557c13980ce5032e6049f53617`；v5 verification hash `3ea870a7e514600af39a6f36110987aa33a56dd5df3cc2ce7798978e6815bbd2`。
- 数据可得时点：成员 6h TTL + 每日快照；macro record+1/45-day cap；benchmark 逐交易日；financial `latest_sync_at`；industry proxy snapshot。
- 观察窗：250 日 operational minimum；确认窗按 4.3 的公式与 1,900/4,400 日上下限。
- 停止条件：4.4 全部阈值。
- 输出策略：`orders_generated=false`、`paper_target_generated=false`、`active_version=null`、`production_enabled=false`。
- 台账策略：R608 每日 observation 不是 ResearchLedger entry；不得调用 `TrialRegistry`、`ResearchLedger` 或 `publish_research_artifacts` 发布每日记录；窗口结束后的正式研究结果由单独的研究合同流程处理。

### 5.5 与 R578 的哈希绑定

当前可用的冻结哈希：

| 对象 | SHA-256 |
| --- | --- |
| R578 result | `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb` |
| R578 preregistration | `4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e` |
| R578 runner | `11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3` |
| R577A result | `21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e` |
| R577A preregistration | `5f9d6c44fccf0a4dfbbad53157e71bfbfc396f6a43ccc6ab977ef1cf1baed3c0` |
| R577A runner | `792f1a53d90fdc3a57a2dcdca7a207b07eb4bc1fc6c338af60995015af00f509` |
| R577A confirmed pairs canonical | `913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c` |
| v5 timeseries tree | `0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952` |
| v5 config | `64c2c5cada130bebdd4750f43e9d1a70294413557c13980ce5032e6049f53617` |
| v5 verification | `3ea870a7e514600af39a6f36110987aa33a56dd5df3cc2ce7798978e6815bbd2` |
| `backend/app/hs300/current.py` | `c8cde2799993f3aae333cec5145dbed06a9cd9c51b29f6646588aa3eba10b44c` |
| `backend/app/jobs/daily_pipeline.py` | `9433b96d5051fcce0d8710f96f48e1bfb88da3cf58b151b752b4c4ac64a5328b` |
| `backend/app/services/index_sync.py` | `a56b55cf271468ed42c37fc4c11ecdfcfebf46c06682202986789b905d343b80` |
| R526 daily_snapshots.parquet | `3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d` |
| R526 industry_history.parquet | `4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f` |
| `data/hs300/current_members.json`（动态文件，不静态绑定） | `d56a6c4f6b9d204a37499e72eb01029380fa6b77300ae0de22fb8ca9acd03308`（仅当前快照示例） |

预注册文件本身需要：

- 写 `runner_sha256`（R608 脚本自身）；
- 写 `spec_sha256 = sha256(canonical_json({source_hashes, rule_constants, observation_policy, stop_rules}))`；
- 每日记录写 `spec_sha256`、`prev_record_sha256`、`record_sha256`；
- 任何源 hash 变化即拒绝运行，不自动更新预注册；
- 任何数据 revision 导致历史记录不同的，写新 revision/amendment，不覆盖旧记录。

### 5.6 每日执行步骤（建议实现顺序）

0. **定义 shadow_start**：`shadow_start` 必须是预注册冻结完成后的第一个交易日，不得把冻结前已经可见的 2026-12-03/12-04 或其他历史日期回填进前向窗口。
1. **Preflight**：验证 `preregistration.json` 与 `.sha256`；验证 R578/R577A/v5 tree/config/verification/runner hash；验证前一日 `manifest.json` 与链 head。
2. **Data readiness**：读取 `kline_daily_enriched` 最新日期、`kline_index_daily` 000300.SH 最新日期和交易日历；要求 `latest_daily == observation_date`、`benchmark_close` 存在；否则 `data_gap`。
3. **Membership snapshot**：调用 `fetch_current_members()`（或 `load_current_members(refresh=True)` 并自行严格校验）；记录 `as_of/fetched_at/source/count`；写完整名单 + SHA-256 到 `snapshots/membership/`。
4. **Macro snapshot**：读取 v5/forward macro；逐字段记录 `record_date/effective_date/observed_at/age_days/source_sha256`；执行 18 字段完整性/45 天 freshness gate；任何缺失写 `data_gap`。
5. **Forward factor extension**：生成/读取 T 日的 13 因子值；记录每个因子的源文件 hash、`latest_available_at`、覆盖率；若因子覆盖不足，`data_gap`。
6. **Score panel**：用 R578 `build_score_panel()` 逻辑（forward adapter）生成全历史 score；取 T 日全横截面；写 `scores/YYYY-MM-DD.parquet`；记录 `score_non_null`、`active_factor_mean`、`min_cross_section`。
7. **Shadow replay**：调用 `R578._prepare` + `R578._run_window`（2x 和 3x；`score_field=score`，`sizing=equal`，区间 `shadow_start..T`）；`run_with_evidence` 产生 formal evidence；读取 `curve`/`trades`；计算 T 日 NAV、cash、positions、exposure、trades、excess。
8. **Selection/constraint audit**：用 T 日 scores 与 replay trades 比对，记录 `targets`、`buys`、`sells`、`blocked` 及原因（score < entry/exit、top rank、max positions、industry cap、max hold、stop loss、limit locked、suspended、T+1、lot size、cash）。
9. **Write record**：生成 canonical JSON、`record_sha256`，原子写 `daily/YYYY-MM-DD.json` 和 sidecar；append `ledger.jsonl`；更新 `manifest.json`。
10. **Stop evaluation**：先算 `cumulative_excess`、`rolling_60d_excess`、数据完整性计数；按 4.4 更新 `status`；把停止结果写入当日记录和 manifest。
11. **No side effects**：确认未触碰 `data/paper/`、订单/成交/active_version/生产配置；如检测到任何 paper 文件变化，立即 fail closed。

### 5.7 实现前必须补齐的数据工程（blocking）

R608 的 runner 本身不复杂，真正的阻塞是数据：

1. **每日 HS300 成员快照**：新增 `hs300_membership_daily` 归档（完整名单 + hash + as_of/fetched_at）；`daily_pipeline` 不承担此职责。
2. **宏观增量 feed**：将 R600 的一次性 repair 改造成按月/按日的增量扫描/抓取任务；至少覆盖 18 个宏观变量；AH 源 blocked 时必须显式 `data_gap`，不能 carry-forward 或 null-as-zero 后当作完整。
3. **13 因子增量扩展**：`build_alt_factor_data.py` 全量 `rmtree` 重建不能每日运行；需要新增“只生成 T 日/最近窗口 partitions”的版本化扩展 builder，且与 v5 历史拼接时保持旧分区字节不变。
4. **财务数据 refresh**：`FinancialScheduler` 默认 `auto_schedule=False`；R608 需记录每张财务表 `latest_sync_at`，并预注册季度/事件驱动的可接受滞后。
5. **行业映射冻结**：`industry_history` 到 `2026-10-14`；只能把当前 industry map 的 hash 冻结进 spec，并标注“非 PIT 行业 proxy”。
6. **benchmark session coverage**：每日检查 `000300.SH` 每个交易日，不能只检查 end date；本地 `2026-10-15` 缺失需要记录并对该日 `data_gap`。

### 5.8 验证与验收（未来 runner 的最低测试）

- **R578 parity test**：用 R608 的 forward adapter 在 `2022-05-05..2026-11-05` 与 `2025-10-14..2026-11-05` 上重放，必须分别复现 R578 发布值 `annual=0.1262/0.0161`、`MDD=-0.1638/-0.1227`、`trades=204/56`（允许浮点 round 误差），否则不得启动 shadow。
- **R592 parity test**：扩展 recent 到 `2026-12-02` 必须复现 `annual=0.0182`、`total_return=0.0201`、`MDD=-0.1227`、`trades=60`。
- **Execution tests**：T+1、open_t+1、涨跌停 locked、停牌、max_positions=10、industry_cap=3、hold 60、stop -12%、equal sizing、无杠杆/最大敞口 100%。
- **Data-gap tests**：membership 6h stale、count != 300、macro null/45d stale、benchmark missing、factor coverage <90%、v5 tree mismatch；每种都必须 `data_gap` 且不推进有效窗口。
- **Idempotence/hash-chain tests**：同一 day 重跑同输入产生完全相同 record；不同输入产生 revision/amendment，不覆盖；链断即拒绝。
- **No-side-effect test**：运行后 `data/paper/` 不存在/不变，`data/strategies` 不变，无 SSE/webhook/alert 事件，无 active_version/生产配置。
- **Dry-run**：先连续 20 个交易日只记录不判定；再进入 250 日 operational window；确认 250 日数据完整后才进入确认窗口。

## 6. 结论与一句话建议

- 现有 paper 基础设施可以实现 paper trading，但不能实现 R607 的“无订单/无纸面目标”的前向 OOS shadow；R578 也不是 paper 可绑定的注册策略。
- PIT 成分和宏观数据的每日可得性是 R608 的主要阻塞：官方成员源存在但未归档，v5 是静态数据集且有两个 AH 字段 blocked、Shibor 尾部 stale，R600 repair 是一次性脚本，`daily_pipeline` 没有 macro scan 增量阶段。
- 000300.SH benchmark 的每日同步已在 `daily_pipeline` Step 2.3，默认开启；R591/R592 的缺口是运行时数据覆盖问题，不是缺少代码路径；但 R608 必须逐 session 检查并处理 `2026-10-15` 类缺口。
- 80% power 的现实结论：60/120/250 日远不足；recent 日超额 σ=1.130%/日下需要约 4,300 个有效交易日（约 17.2 年），full 口径 1,900 日（约 7.5 年）。250 日只能作为运行/数据质量观察窗，不能作为“前向 OOS 成功”判据。
- 推荐实现：**新建独立 `scripts/research_r608_forward_oos_shadow.py`，复用 R578 的 `_prepare`/`_run_window`/`build_score_panel` 与 `StrategyBacktestService.run_with_evidence`，建立独立 append-only 每日 observation 账本；不碰 paper 订单路径。** 在数据工程上先补每日 HS300 成员快照、宏观增量 feed、13 因子增量扩展、财务 freshness 和行业 proxy 记录，再启动 250 日运行窗。
