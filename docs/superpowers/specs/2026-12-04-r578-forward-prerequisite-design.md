# R578 前向验证数据前提设计（2026-12-04）

> 性质：只读调查结果 + 精确因果链。本文不产生新收益结论，不启用任何策略/因子版本，不生成订单或纸面目标。
> 基线：`main` @ `db76a622`。所有结论均由主代理实测验证，不依赖子代理报告。

---

## 1. 结论：R578 的 P0 **不可行**；但 R558 候选线不受影响

「再等 11 个交易日就能验证 R578」是错误的。R578 的前向验证被**两个独立的数据前提**同时锁死（§2、§3），
且 §3B 还发现一个**代码级语义缺陷**（null 宏观票被计为 0，与预注册声明矛盾）。

其中锁死点 B **部分可恢复**（§3C）：7 个停更字段中 4 个可由本地数据重建、3 个需外部重采；
成员名单最多只能补到 2026-11-20（r387），仍不足 30 日门槛。
因此**完整 P0 仍不可行**，但「完全不可恢复」的表述不准确。

**但这不意味着项目完全无法前向验证。** 另一条候选线 R558（cash-safety）是可运行的真实策略，
其数据依赖与 R578 不同：不用那 7 个停更宏观字段，也不依赖日度成员历史（§3A）。
**但它同样不能直接前向运行**——实时数据供给缺 11 列、paper 闸门 2 道拒绝、guardian 静默改仓位
（§3A.8 / §3A.14 / §3A.17）。因此真实状态是**两条线都需新增实现**：

| 候选线 | 前向可运行 | 阻塞原因 |
| --- | --- | --- |
| R578 宏观门控组合 | ❌ | 锁死点 A（成员名单止于 11-05）+ 锁死点 B（7 个宏观字段停更，44% pair 受影响）+ §3B null 票语义缺陷 |
| R558 cash-safety 策略 | ❌ | 实时 enriched 缺 11 列（§3A.14）+ paper 闸门 2 道（§3A.8）+ guardian 静默改仓位且差 11–22 天（§3A.17）；validation 超额 -21.39% |

**唯一区别**：R558 不需要**新外部数据源**即可进入前向设计（只需新增实现 + 补齐实时供给），
而 R578 还需先解决数据前提本身。两者在**历史回测路径**上的能力也不同：R558 完全可运行（§3A.15），
R578 的评分面板则止于 2026-11-05（§3.2）。

---

## 2. 锁死点 A：日度成员名单在结构上止于 2026-11-05

### 2.1 调用链（精确到文件与函数）

```
scripts/research_r578_macro_gated_portfolio.py::build_score_panel()
  → _load_membership()                                    # R578 L437
      → research_r547_incremental_factor_screen._load_membership()   # R547 L236
          → research_r530_unified_factor_library_mc.load_pit_membership()  # R530 L134
              → 读取 data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet
```

### 2.2 硬约束（`load_pit_membership` 实测）

```python
counts = out.group_by("date").len()["len"].unique().to_list()
if counts != [300]:
    raise RuntimeError(f"R526 membership must contain 300 symbols per session: {counts}")
```

- 只读取 `["query_date", "symbol"]` 两列，**没有任何外部补充路径**；
- 校验每个 session 必须恰好 300 个 symbol，因此无法用部分名单或当前快照拼接；
- R530 常量 `END = date(2026, 11, 5)`（L37），与 bundle 的 `query_date` 最大值一致。

### 2.3 现有日度成员来源全部止于 11-05

| 来源 | query_date 范围 | sessions | 每 session 数 | 状态 |
| --- | --- | ---: | ---: | --- |
| `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` | 2020-12-31 … **2026-11-05** | 1414 | 300 | git 跟踪，R526 冻结（R578 绑定其哈希） |
| `data/research/r387_membership/daily_snapshots.parquet` | 2020-12-31 … **2026-11-20** | 1425 | 300 | 多 11 个交易日，见 §3C.1 |
| `data/research/r78_daily_membership/daily_snapshots.parquet` | 2020-12-31 … **2026-10-14** | 1399 | 300 | 更旧 |
| `data/research/r157_membership/monthly_snapshots.parquet` | 2018-01-01 … 2020-12-01 | 月度 | — | 不覆盖目标区间 |

**注意**：即使改用 r387（多 11 个交易日），也只到 2026-11-20，
仍不足 guardian 的 30 日门槛；11-23…12-02 无任何日度成员来源。
且 R578 预注册绑定了 R526 的精确哈希（`input_hashes.membership = 3c7bee9c…`），
换输入就不再是 R578，只能作为新研究版本。

### 2.4 `current_members.json` 不能替代

`data/hs300/current_members.json` 实测结构：

```json
{"as_of": "2026-12-03", "source": "csindex", "fetched_at": "2026-12-04T10:07:17+08:00",
 "count": 300, "members": [{"symbol": "000001.SZ", "name": "平安银行"}, ...]}
```

- 只有**当前 300 个成员**，`as_of` 是单日；
- `backend/app/hs300/current.py::_write_cache()`（L267）**每次覆盖**，不留日度历史；
- `CACHE_TTL_SECONDS = 6 * 60 * 60`（L34）是缓存新鲜度，不是历史留存；
- 全仓搜索 `daily_snapshots` 确认：**不存在任何写入 11-05 之后日度成员的实现**。

### 2.5 R526 bundle 不可重生成

`scripts/research_r526_unified_pit_input_bundle.py` L28：

```python
raise RuntimeError(f"R526 output exists; refusing overwrite: {path.name}")
```

该 bundle 被 `.gitignore` 显式豁免（`!data/factor_research/research/r526_unified_pit_bundle_window/*.parquet`），
属冻结研究输入。按 `docs/research-standard.md` §4，禁止改写。

### 2.6 锁死点 A 的结论

**在不改写冻结文件、不引入新外部数据源的前提下，无法为 R578 提供 2026-11-06 之后的日度成员名单。**
唯一真实路径是新增一个**新的**（非 R526）日度成员来源，而这需要先决定数据来源与 PIT 口径（见 §4）。

---

## 3. 锁死点 B：7 个宏观字段的停更是设计性结果，不是构建失败

### 3.1 完整因果链（实测算术完全吻合）

7 个字段全部由 `scripts/build_alt_factor_data.py` 从**一次性归档的月度扫描证据**计算：

| 字段 | 生成函数 | 证据文件 | 最后月记录 | generated_at |
| --- | --- | --- | --- | --- |
| `ah_premium_z` / `ah_premium_chg_1m` | `_ah_premium_daily()` | `r194_ah_premium_scan.json` | **2026-08-31** | 2026-10-19T21:18 |
| `margin_safety_z` | `_margin_safety_daily()` | `r196_margin_safety_scan.json` | **2026-08-31** | 2026-10-19T21:32 |
| `nh_nl_diff_z` / `nh_nl_diff_20d` | `_breadth_daily()` | `r197_breadth_scan.json` | **2026-08-31** | 2026-10-19T21:44 |
| `shibor_tightness_z` | `_shibor_tightness_daily()` | `r198_shibor_scan.json` | **2026-08-31** | 2026-10-19T21:53 |

每个函数都执行同一逻辑：

```python
signal = signal.with_columns((pl.col("date") + pl.duration(days=1)).alias("effective_date"))
# ... join_asof backward ...
pl.when(pl.col("_age").is_between(0, 45, closed="both")).then(value).otherwise(None)
```

**算术验证**：最后月记录 `2026-08-31` → `effective_date = 2026-09-01` → 45 天新鲜度上限
→ **最后可用日 = 2026-10-16**。这与实测的「7 个字段最后非空日 = 2026-10-16」**精确一致**。

### 3.2 为什么不能靠重跑构建脚本恢复（§3C 给出逐字段细化）

- 上游缓存**已不存在**：`data/research/r194_ah`（MISSING）、`data/research/r178_margin_account/margin_account.parquet`（MISSING）；
- 采集脚本仍在（`fetch_r194_ah.py`、`probe_r196_margin_safety.py`、`probe_r197_breadth.py`、`probe_r198_shibor.py`），
  但它们依赖 AkShare 外部接口与已删除的本地缓存；
- 因此恢复需要**重新采集外部数据**，属于新数据引入，不是本地重跑。

### 3.3 影响量化（已写入 `docs/research-history-and-next-steps.md` §3.1）

- 73 个确认 pair 中 **32 个（44%）** 依赖这 7 个字段；
- 13 个因子中 **11 个** 受影响（`lhb_event_count_20d_low` 100%、`vol_of_vol_60d_low` 80%）；
- 活跃因子数：train 均值 7.02 / 中位 7.0 → validation **3.07 / 2.0** → recent **4.10 / 3.0**；
- 最后一次 `n>=6` = 2026-09-09，最后一次 `n>=4` = 2026-09-23。

---

## 3A. 关键发现：R558 候选线不受上述两个锁死点影响

P0 锁死点只适用于 **R578 的研究 runner**。另一条候选线 **R558（cash-safety）已经是一个可运行的真实策略**，
其数据依赖与 R578 完全不同。

### 3A.1 R558 是真实策略文件，不是 runner 内部评分

`data/strategies/ai/ai_hs300_cash_safety_v14.py` 实测内容（节选）：

    from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy

    META = {"research_only": True, "id": "ai_hs300_cash_safety_v14", ...}
    EXECUTION_BACKEND = "matrix_native"
    STOP_LOSS = -0.12
    MAX_HOLD_DAYS = 60

    MATRIX_STRATEGY = FactorRankResearchMatrixStrategy(
        scoring={"uf_r550_cash_safety_rank": 1.0},
        directions={"uf_r550_cash_safety_rank": "high"},
    )

- 只用**单个复合因子** `uf_r550_cash_safety_rank`，因此**不触及** `factor_rank_research` 的
  `_MAX_FACTORS = 8` 上限（R578 需要 13 个因子，无法复用该策略类）；
- 参数已由 R558 冻结到运行时 override（`entry_score=80`、`top_rank=30`、`max_industry_positions=2`）；
- `research_only = True` 保持不变。

### 3A.2 R558 的底层数据依赖在 11-05 之后全部可用

`uf_r550_cash_safety_rank` 的 9 个成分（实测 `data/user_data/custom_factors/*.json`）：

| 成分 | 类型 | 公式 / 成员 | 11-05 后可用 |
| --- | --- | --- | --- |
| `uf_r550_dividend_q70` | custom | `rank(ext_alt_hs300_dividend_yield) >= 0.7` | ✅ 2026-12-02（5301 行） |
| `uf_r550_fund_holding_n005` | custom | `ext_alt_hs300_fund_holding_ratio_low >= -0.05` | ✅ 2026-12-02（3610 行） |
| `ext_alt_hs300_vol_of_vol_20d_low` | 扩展字段 | 直接读取 | ✅ 2026-12-02（5681 行） |
| `cf_r550_cash_quality` | composite | `ocf_ni` 0.3 / `ocf_to_revenue_ttm` 0.2 / `fcf_proxy_to_revenue_ttm` 0.2 / `accrual` -0.3 | ✅ 财务 PIT verified |
| `cf_r550_value_quality_safety` | composite | `pb_latest` -0.25 / `debt_ratio_latest` -0.25 / `ocf_debt` 0.25 / `accrual` -0.25 | ✅ 财务 PIT verified |
| `uf_r550_amount_120` | custom | `ts_mean(amount, 120)` | ✅ 纯价量 |
| `uf_r550_turnover_120` | custom | `ts_mean(turnover_rate, 120)` | ✅ 纯价量 |
| `uf_r550_max_return_60` | custom | `ts_max(close/ts_delay(close,1)-1, 60)` | ✅ 纯价量 |
| `uf_r550_boll_width_10` | custom | `4*ts_std(close,10)/ts_mean(close,10)` | ✅ 纯价量 |

**R558 完全不依赖那 7 个停更宏观字段**（`ah_premium_*`、`hs300_turnover_z`、`margin_safety_z`、
`nh_nl_diff_*`、`shibor_tightness_z`），也不依赖 R578 的 73 个宏观 pair。

### 3A.3 实时引擎不需要日度成员历史

`backend/app/backtest/strategy.py::_hs300_membership_frame()`（L893）实测行为：

- `effective_date` 统一设为 `date(1900, 1, 1)`，对所有交易日生效；
- `_hs300_member_sets()` 对每个交易日返回同一份名单，名单由 `load_current_members()` 动态解析（6 小时缓存）；
- 因此**不依赖 11-05 之后的日度历史**，直接绕开锁死点 A；
- 代价是**整段回测使用当前成分，存在幸存者偏差**（函数 docstring 与 GUI 已明确提示）。

### 3A.4 R558 的研究 runner 仍被锁死（但这不阻塞前向运行）

`scripts/research_r557_ready_cash_safety_confirmation.py::_ready_panel()`（L260）通过
`base._score_panel(root)` 构建面板，`scripts/research_r558_ready_parameter_mc.py` 使用 `hs300=False`。
因此**研究 runner 路径同样止于 2026-11-05**。注意：这**不**意味着策略可通过实时引擎前向运行——
实时链路的数据供给与 paper 闸门另有阻塞，见 §3A.8（paper 闸门）、§3A.14（实时 enriched 缺 11 列）、§3A.17（guardian 静默改仓位）。

### 3A.5 R558 候选线的真实状态（不得夸大）

- R558 原始结论 `watch_only`；2026-12-03 的 excess gate amendment 在核心+防御口径下通过，
  但 **validation 超额为 -21.39%**（`r558_excess_gate_amendment_2026-12-03.json`）；
- R559（同一策略的 T-1 门控）因 recent 为负被 `rejected`；
- R558 是 post-R557 的参数搜索，**不是独立样本**；
- 因此 R558 提供的是「一条**数据前提齐备、但现有前向链路无法承载**的研究候选」，
  **不是已验证 alpha，也不是生产策略**。前向阻塞见 §3A.8（paper 拒绝 `research_only` 与 `position_policy`）、
  §3A.14（实时 enriched 仅 15 列，缺 7 财务 + 3 扩展 + `total_shares`）、
  §3A.17（guardian 不传 `position_policy`，会静默跑成 `equal` 仓位）。
  **R558 在历史回测路径上完全可运行**（§3A.15），但「可历史回测」不等于「可前向运行」（§3A.16）。

### 3A.6 R558 策略可加载性与参数解析的实测验证（2026-12-04）

主代理通过真实 `StrategyEngine` 实测（非静态阅读）：

| 检查项 | 实测结果 |
| --- | --- |
| `StrategyEngine(strategy_dirs=[data/strategies/ai])` 加载 | `load_errors()` = **NONE** |
| `eng.has("ai_hs300_cash_safety_v14")` | **True** |
| `eng.get(...)` 返回 | `StrategyDef`（非异常） |
| `meta.research_only` | **True**（保持研究态） |
| `execution_backend` | `matrix_native` |
| `stop_loss` / `max_hold_days` | `-0.12` / `60` |
| `matrix_strategy` | `FactorRankResearchMatrixStrategy` 实例 |
| `matrix_strategy._scoring` | `{"uf_r550_cash_safety_rank": 1.0}`（单因子，不触 8 因子上限） |
| `matrix_strategy._directions` | `{"uf_r550_cash_safety_rank": "high"}` |
| `required_warmup_bars({})` | `60` |
| `required_fields()` | `amount, close, high, low, open, turnover_rate, volume` |
| `required_fields_for_params({})` | `uf_r550_cash_safety_rank` |
| `load_override()` 读取 R558 冻结 override | `{"params": {"entry_score": 80.0, "top_rank": 30, "max_industry_positions": 2}}` |
| `StrategyEngine.resolve_params(defn, None, override)` | `{"entry_score": 80.0, "exit_score": 40.0, "top_rank": 30, "max_industry_positions": 2}` |

**结论**：R558 策略可被真实策略引擎加载，R558 冻结参数正确生效（`exit_score=40` 保持默认未改），
因子依赖单一且可解析。**「可加载」不等于「已验证」**——它只证明前向运行的技术前提成立，
不构成任何收益确认或生产授权。

> 本节只验证**策略可被引擎加载、参数正确解析、因子依赖单一可解析**，
> **不**代表前向链路可运行——前向阻塞见 §3A.8 / §3A.14 / §3A.17。

### 3A.7 财务成分的可用性机制（精确化，避免误读）

`cf_r550_cash_quality` / `cf_r550_value_quality_safety` 的 7 个财务成员
（`ocf_ni`、`ocf_to_revenue_ttm`、`fcf_proxy_to_revenue_ttm`、`accrual`、
`pb_latest`、`debt_ratio_latest`、`ocf_debt`）由
`backend/app/factor_research/financial_pit.py::_expected_factor_panel()`（L125）计算，机制为：

    right = _latest_effective_snapshot(snapshot, announce_column, [source_column]) \
        .select(["symbol", announce_column, source_column, "_effective"])
    joined = panel.join_asof(right, left_on="date", right_on="_effective",
                             by="symbol", strategy="backward", check_sortedness=False)
    announced = pl.col(announce_column).is_not_null() & (pl.col("date") > pl.col(announce_column))

**关键点**：`strategy="backward"` 表示财务值在公告日之后**持续有效**，
`announced` 只要求 `date > announce_column`，不要求「当日有新公告」。

实测财务表边界（`data/financials/*/part.parquet`）：

| 表 | announce_date 最大值 | > 2026-11-05 的行数 | period_end 最大值 |
| --- | --- | ---: | --- |
| income | 2026-11-06 | 1 | — |
| cash_flow | 2026-11-06 | 1 | — |
| balance_sheet | 2026-11-06 | 1 | — |
| metrics | 2026-11-06 | 1 | 2026-09-30 |
| shares | 2026-10-17 | 0 | — |

- `metrics` 中 632 个标的的 `announce_date >= 2026-10-31`（三季报批次），
  `period_end` 最新为 2026-09-30；
- 因此 2026-11-05 之后**没有新财报公告是正常的季度频率现象，不是数据缺失**；
- 结论：R558 的财务成分在 11-05 之后**有值**（沿用最近一次有效公告），
  但**不会更新**——前向验证期间财务腿是「冻结在三季报」，这一点必须在任何前向结论中披露。

### 3A.8 重大修正：R558 无法通过现有 paper 链路（实测 5 道闸门）

`backend/app/custom/paper_execution/snapshot.py::make_snapshot()`（L119）对策略有 5 道硬闸门。
主代理用真实 `StrategyEngine` 加载 R558 后逐条实测：

| # | 闸门（代码位置） | R558 实测 | 结果 |
| --- | --- | --- | --- |
| 1 | `s.meta.get("research_only")`（L134） | `True` | ❌ **拒绝** |
| 2 | `raw.get("position_policy")`（L158） | R558 用 `position_sizing="policy"` + `position_policy="up_vol_target_14"` | ❌ **拒绝** |
| 3 | `s.execution_backend in {"composite","minute_filter"}`（L134） | `matrix_native` | ✅ 通过 |
| 4 | `"stock" in asset_types` 且 `"1d" in timeframes`（L135-137） | `['stock']` / `['1d']` | ✅ 通过 |
| 5 | `matching/entry_fill/exit_fill` 必须全为 `open_t+1`（L160） | `open_t+1` | ✅ 通过 |

拒绝信息的原文（L134）：

    if s.meta.get("research_only") or s.execution_backend in {"composite", "minute_filter"}:
        raise ValueError("当前跟单支持正式日线独立策略，暂不支持叠加、研究模板或分钟策略")

以及 L158：

    if raw.get("position_sizing", "equal") not in {"equal", "score_weight"} or raw.get("position_policy"):
        raise ValueError("暂不支持自定义仓位策略")

### 3A.9 结论修正（必须覆盖 §3A 的「可前向运行」表述）

**R558 具备数据前提，但不具备现有 paper 链路的运行前提。**

关键点：**即使把 `research_only` 翻转为 `false`，闸门 2 仍会拒绝它**，
因为 R558 的收益结论依赖 `up_vol_target_14` 波动目标仓位策略，而 paper 只支持
`equal` / `score_weight`。若强行改成 `equal`，得到的是**另一个策略**（R558 的
`design.fixed` 与 `policy_id=up_vol_target_14` 是其结论的组成部分），不是 R558 的前向验证。

因此「R558 可前向运行」必须修正为：

| 层次 | 状态 |
| --- | --- |
| 数据前提（9 个成分、实时名单、参数解析） | ✅ 齐备（§3A.2–3A.6） |
| 现有 paper 链路运行前提 | ❌ 被 2 道闸门拒绝（§3A.8） |
| guardian 链路 | ❌ `data/user_data/strategy_guardian/` 不存在，`guardian/runs` 为空；`plan_new_data_window()` 对基线 2026-11-05 与 2026-11-20 均返回 `None`（分别差 11 天与 22 天） |

**结论：启动 R558 前向验证需要新增实现（不是配置开关），因此属于需用户决策的事项。**
具体需要：新增一条能承载 `research_only` + 波动目标仓位的研究用前向链路，
或接受「把 R558 改成 equal 仓位」作为**新研究版本**（不得声称是 R558 的验证）。

### 3A.10 publish 翻转的真实语义（实测，排除「publish 即可前向」的假设）

`backend/app/api/strategy.py::publish_ai_strategy()`（L1365）把 `research_only` 从 true 翻转为 false，
实现是**直接改写磁盘策略文件**：

    if s.source != "ai":
        raise HTTPException(status_code=400, detail="仅 AI 策略可经发布端点上线")
    if not s.meta.get("research_only"):
        raise HTTPException(status_code=400, detail="该策略已是公开状态")
    previous_code = path.read_text(encoding="utf-8")
    path.write_text(_set_meta_bool_field(previous_code, "research_only", False), encoding="utf-8")
    try:
        engine.reload()
        loaded = engine.get(sid)
        if loaded.meta.get("research_only"):
            raise ValueError("发布后策略仍为草稿态")
    except Exception as e:
        _restore_strategy_file(path, previous_code)   # 失败回滚
        engine.reload()

主代理实测 R558 的资格：

| 检查 | 值 | 结论 |
| --- | --- | --- |
| `s.source` | `'ai'` | ✅ 满足 |
| `s.meta["research_only"]` | `True` | ✅ 满足（需为 true 才能发布） |
| `s.file_path` | `data/strategies/ai/ai_hs300_cash_safety_v14.py` | ✅ 可改写 |
| **是否可 publish** | — | ✅ 技术上可以 |

**但 publish 不解决 R558 的前向问题**，因为：

1. **paper 闸门 2 与 `research_only` 无关**：L158 拒绝任何 `position_policy`，
   而 R558 的结论依赖 `position_policy="up_vol_target_14"`；
2. publish 会**改写磁盘上的策略文件**，这会改变 `data/strategies/ai/` 下被 git 跟踪的策略定义，
   并使该策略进入公开列表、可 run、可监控 —— 这是**生产可见性变更**，不是研究动作；
3. 因此「先 publish 再前向验证」不是可行路径：它既有副作用，又仍然被闸门 2 拒绝。

**结论**：R558 前向验证**必须新增实现**（承载 `research_only` + 波动目标仓位的研究用前向链路），
或接受「改成 equal 仓位」作为**新研究版本**（不得声称是 R558 的验证）。
两者都需要用户决策，不应由代理自行执行。

### 3A.11 R558 因子链在真实 DSL 下的可解析性（实测）

`backend/app/factors/dsl.py::compile_formula()` 的语义是 **fail-closed**：
docstring 明确「编译公式文本; 永不抛异常, 失败以 errors 表达」。
因此**只看到不抛异常不能判定成功**，必须检查返回的 `CompiledFormula.ok` 与 `errors`。

主代理实测（`input_columns` = 9 个 `BASE_COLUMNS` + 214 个 `registry.all_factors()` + 全部 `user_data/custom_factors/*.json`，共 266 个 id）：

| 因子 | ok | errors | warmup_bars | cross_sectional |
| --- | --- | ---: | ---: | --- |
| `uf_r550_dividend_q70` | ✅ True | 0 | 1 | True |
| `uf_r550_fund_holding_n005` | ✅ True | 0 | 1 | False |
| `uf_r550_amount_120` | ✅ True | 0 | **121** | False |
| `uf_r550_turnover_120` | ✅ True | 0 | **121** | False |
| `uf_r550_max_return_60` | ✅ True | 0 | 62 | False |
| `uf_r550_boll_width_10` | ✅ True | 0 | 11 | False |
| `uf_r550_cash_safety_rank`（顶层） | ✅ True | 0 | 1 | True |

两个 `cf_*` 复合的 8 个财务成员全部在已知集合中：
`ocf_ni`、`ocf_to_revenue_ttm`、`fcf_proxy_to_revenue_ttm`、`accrual`、
`pb_latest`、`debt_ratio_latest`、`ocf_debt`。

**注意事项**：

1. 若**不传** `input_columns`，`uf_r550_cash_safety_rank` 会得到 `ok=False` 与 9 个
   `E001 未知标识符` 错误（引用了 9 个自定义/扩展因子）。这说明该因子**必须**在
   完整因子上下文中编译，单独编译会失败 —— 这是 DSL 的正常 fail-closed 行为，不是缺陷。
2. `uf_r550_amount_120` / `uf_r550_turnover_120` 的 `warmup_bars=121`，
   远超 `FactorRankResearchMatrixStrategy.required_warmup_bars()` 返回的 **60**。
   两者口径不一致，需在实际前向链路上确认 warmup 取值（取 121 更保守）。
3. 结论：**R558 的因子在实时链路上可以算出**（依赖链完整可解析），
   这与 §3A.8 的 paper 闸门拒绝是两个独立层面 —— 因子可算 ≠ 链路可跑。

### 3A.12 R558 与 R578 的独立性（实测，修正子代理的「3 个重合」）

把 `uf_r550_cash_safety_rank` 的 9 个成分递归展开（两个 `cf_*` 复合再展开到成员）后，
与 R578 的 13 个因子求交集：

| 集合 | 数量 | 内容 |
| --- | ---: | --- |
| R578 因子 | 13 | `cs_spread_60d`、`dividend_yield`、`fund_holding_ratio_low`、`holder_top10_share_chg_qoq/yoy`、`idio_vol_20d/40d/60d_low`、`lhb_event_count_20d_low`、`lhb_inst_net_buy_ratio_20d`、`short_ratio_low`、`vol_of_vol_20d/60d_low` |
| R558 展开后 | 14 | `accrual`、`debt_ratio_latest`、`fcf_proxy_to_revenue_ttm`、`ocf_debt`、`ocf_ni`、`ocf_to_revenue_ttm`、`pb_latest`、`uf_r550_amount_120`、`uf_r550_boll_width_10`、`uf_r550_dividend_q70`、`uf_r550_fund_holding_n005`、`uf_r550_max_return_60`、`uf_r550_turnover_120`、`ext_alt_hs300_vol_of_vol_20d_low` |
| **字面 ID 交集** | **1** | 仅 `ext_alt_hs300_vol_of_vol_20d_low`（R558 复合直接引用该扩展字段） |

**两个口径必须区分（此前一份审计报告称「3 个重合」，用的是经济口径，不是错，但需说明）：**

| 口径 | 重合数 | 含义 |
| --- | ---: | --- |
| **字面因子 ID** | **1** | R558 复合公式直接引用的 R578 因子 id 只有 `vol_of_vol_20d_low` |
| **经济来源** | **3** | 另有两个是**派生关系**而非同一 id：`ext_alt_hs300_dividend_yield`（R578）→ `uf_r550_dividend_q70 = if_else(rank(dividend_yield) >= 0.7, 1, 0)`；`ext_alt_hs300_fund_holding_ratio_low`（R578）→ `uf_r550_fund_holding_n005 = if_else(fund_holding_ratio_low >= -0.05, 1, 0)` |

**结论：无论按哪个口径，两条候选线都高度独立**（字面 1/13、经济 3/13）。
因此它们的前向验证**互不替代** —— R558 跑通不代表 R578 得到验证，反之亦然。
派生关系也说明：即使 `dividend_yield` / `fund_holding_ratio_low` 数据停更，
影响的是 R558 的**阈值化派生腿**，而 R578 是直接使用原始字段，两者对同一数据源退化的敏感度不同。

### 3A.13 R558 不受 R578 的 null 票缺陷影响

R558 路径（`scripts/research_r557_ready_cash_safety_confirmation.py`）只用单一复合因子：

    FACTOR_ID = "uf_r550_cash_safety_rank"
    panel = scoring.materialize_scoring_columns(panel, {FACTOR_ID: 1.0})

全路径**没有宏观状态门控、没有 support/vote 计算、没有 null 票处理**。
因此 §3B 的 null 票语义缺陷是 **R578 独有**（来自 `build_score_panel()` 的 73-pair 多数投票），
不影响 R558 的因子计算。

### 3A.14 实时链路数据供给缺口（实测，修正 §3A.11 的「因子可算」表述）

§3A.11 证明 R558 的因子链在 DSL 层可解析。但**实时链路的 panel 不提供这些列**，
因此实时矩阵会在 `matrix_feature()` 抛错。

#### 链路（精确到函数）

    backend/app/services/screener.py::_build_context()          # 实时 panel 来源
      → self._load_enriched_for_date(as_of) / _load_enriched_history()
        → data/kline_daily_enriched/date=*/part.parquet
    backend/app/strategy/engine.py::prepare_realtime_matrix()    # L847
      → field_columns = self._matrix_field_columns(strategy, ...)  # L884
      → RealtimeMarketDataMatrix(panel, field_columns=field_columns)
        → build_market_data_matrix(panel, field_columns=...)      # matrix.py L2652

`matrix_feature()`（`matrix.py` L4092）第一分支：

    if name in {"open","high","low","close","volume"} or name in market.fields:
        return market.field(name)

即：只有 **panel 里真实存在的列** 才能被 `market.field(name)` 返回；
否则落到 `supported` 判定，`base` kind 的财务因子既不在 `_MATRIX_COMPUTED_FEATURES`
也不匹配 `ma_/ema_/rsi_/momentum_` 模式，最终 `raise ValueError(f"unsupported matrix feature: {name}")`。

#### 实测：enriched 分区只有 15 列

`data/kline_daily_enriched/date=2026-12-02/part.parquet` 的全部列：
`amount, close, consecutive_limit_downs, consecutive_limit_ups, date, high, low, open, quote_ts, raw_close, raw_high, raw_low, symbol, turnover_rate, volume`

R558 实时字段集（19 个，`load_runtime_registry` 后实测）与 enriched 的交集：

| 字段 | 在 enriched | 说明 |
| --- | --- | --- |
| `open/high/low/close/volume/amount/turnover_rate/raw_close` | ✅ | 纯价量 |
| `accrual` | ❌ | 财务 base |
| `ocf_ni` / `ocf_to_revenue_ttm` / `fcf_proxy_to_revenue_ttm` | ❌ | 财务 base |
| `pb_latest` / `debt_ratio_latest` / `ocf_debt` | ❌ | 财务 base |
| `ext_alt_hs300_dividend_yield` | ❌ | 扩展表 |
| `ext_alt_hs300_fund_holding_ratio_low` | ❌ | 扩展表 |
| `ext_alt_hs300_vol_of_vol_20d_low` | ❌ | 扩展表 |
| `total_shares` | ❌ | 需 basic_filter 触发 |

**11 个字段缺失（7 财务 + 3 扩展 + total_shares）。**

#### 研究路径为何能跑通

研究 runner 走的是**另一条注入路径**：
`scripts/research_factor_increment_p5.py::_extend_prepared_with_panel()`（L939）把因子值
从研究面板直接写进 `market.fields`：

    fields = dict(market.fields)
    for factor_id in available:
        array = aligned[factor_id].cast(pl.Float32).to_numpy()
        ...
        fields[factor_id] = array

它要求 `factor_id in panel.columns`，否则 `raise ValueError(f"prepared matrix cannot attach missing factors: {missing}")`。
研究面板（`build_score_panel` / `r557._ready_panel`）确实含这些列，所以研究路径成立；
实时 enriched 不含，所以实时路径不成立。

#### 一个必须纠正的误判

若用 `app.factors.store.load_into_registry()` 而非 `load_runtime_registry()`，
`uf_r550_cash_safety_rank` 等 4 个因子会**注册失败**：

    custom factor 注册失败 uf_r550_cash_safety_rank: 公式无效 [E001]: 未知标识符: ext_alt_hs300_vol_of_vol_20d_low

原因是 `load_into_registry()` 的 docstring 明确要求「扩展因子必须先同步」，
正确入口是 `load_runtime_registry(data_dir)`（先 `ensure_synced(data_dir)` 再加载）。
用正确入口后 44 个因子全部注册成功，依赖递归展开为 13 个底层依赖。

**因此「因子注册失败」是错误入口导致的假象，不是系统缺陷**；
但「实时 enriched 缺 11 列」是真实的数据供给缺口。

#### 结论（覆盖 §3A.11 的表述）

| 层次 | 状态 | 依据 |
| --- | --- | --- |
| DSL 公式可解析 | ✅ | §3A.11（需用 `load_runtime_registry`） |
| 依赖递归展开 | ✅ | 展开为 13 个底层依赖 |
| 研究路径可注入 | ✅ | `_extend_prepared_with_panel` 写 `market.fields` |
| **实时 enriched 提供这些列** | ❌ | 15 列，缺 11 个 |
| 实时矩阵可算出 R558 因子 | ❌ | `matrix_feature` 会抛 `unsupported matrix feature: accrual` |

**因此 R558 的前向验证需要新增的不只是「paper 闸门豁免」，还包括
实时/前向数据供给链必须提供 7 个财务列 + 3 个扩展列 + `total_shares`。**

### 3A.15 重要修正：回测路径完全覆盖 R558 依赖（覆盖 §3A.14 的表述）

§3A.14 说「实时 enriched 缺 11 列」，这是**实时链路**的事实。
**历史回测路径完全不同 —— 它完全覆盖 R558 的全部依赖。**

`backend/app/backtest/strategy.py::StrategyDependencyResolver._resolve_matrix_native()`（L337）
实测对 R558 返回的 `ResolvedFeaturePlan`：

| 计划字段 | 数量 | 内容 |
| --- | ---: | --- |
| `base_columns` | 12 | `amount, close, date, high, low, open, raw_close, raw_high, raw_low, symbol, turnover_rate, volume` |
| **`fundamental_columns`** | **7** | `accrual, debt_ratio_latest, fcf_proxy_to_revenue_ttm, ocf_debt, ocf_ni, ocf_to_revenue_ttm, pb_latest` |
| **`ext_columns`** | **3** | `ext_alt_hs300_dividend_yield, ext_alt_hs300_fund_holding_ratio_low, ext_alt_hs300_vol_of_vol_20d_low` |
| `instrument_columns` | 2 | `name, total_shares` |
| `matrix_columns` | 19 | base ∪ ext ∪ instrument ∪ signal_limit_up/down |
| `warmup_bars` | **121** | 与 §3A.11 的 DSL warmup 一致（`max(60, required_warmup_bars, scoring_warmup_bars)`） |
| `full_feature_fallback` | `False` | 不走全特征兜底 |

**7 个财务成员全部在 `fundamental_columns` 中**（不在 `matrix_columns`，因为它们由财务 PIT 通道
按 (日期, 标的) 对齐注入，而非 enriched 分区列）。

代码依据（L374-381 注释）：

    # 叠加条件字段并入矩阵列: 基础指标列来自 enriched 分区; ext_* 时序数值列
    # 由引擎在矩阵加载后按 (日期, 标的) 对齐注入, 供入场掩码按 (时间, 标的) 评估。

### 3A.16 两条路径的准确对比（最终结论）

| 能力 | 历史回测路径 | 实时/前向路径 |
| --- | --- | --- |
| R558 全部依赖列 | ✅ 7 财务 + 3 扩展 + `total_shares` 全部覆盖 | ❌ enriched 仅 15 列，缺 11 个 |
| `research_only` 策略 | ✅ `api/backtest.py::strategy_run()` 可跑 | ❌ paper `snapshot.py:134` 拒绝 |
| `position_policy` | ✅ 支持 `up_vol_target_14` | ❌ paper `snapshot.py:158` 拒绝 |
| 产生纸面目标/订单 | ❌ 不产生 | ❌ 不产生（且被闸门拒绝） |

**因此准确的结论是：**

1. **R558 在历史回测路径上完全可运行**（含 `research_only` 与波动目标仓位）——
   这正是 R557C/R558/R559 研究结果的实际执行路径；
2. **R558 在前向/纸面路径上不可运行**，卡在三处：
   - paper 闸门 L134（`research_only`）与 L158（`position_policy`）；
   - 实时 enriched 缺 11 列；
   - guardian 无档案且新交易日不足 30 天。
3. 所以「R558 可前向运行」与「R558 可历史回测」必须严格区分。
   现有研究结论全部来自历史回测路径，不构成任何前向证据。

### 3A.17 guardian 与 paper 闸门 2 有同一根本问题（实测补充）

§3A.8 指出 paper 闸门 L158 拒绝 `position_policy`。**guardian 路径虽然不拒绝，
但它根本不传 `position_policy`，因此会静默地跑成另一个策略。**

`backend/app/backtest/guardian_runtime.py::_evaluate_windows()`（L530-544）构造配置：

    def _config(start: date, end: date) -> Any:
        return StrategyBacktestConfig(
            strategy_id=strategy_id,
            symbols=None,
            start=start,
            end=end,
            params=dict(params),
            overrides=overrides,
            asset_type=asset_type,
        )

**没有 `position_sizing` / `position_policy` / `position_policy_params`。**
`StrategyBacktestConfig` 的默认值（实测）：

| 字段 | 默认值 |
| --- | --- |
| `position_sizing` | `'equal'` |
| `position_policy` | `None` |
| `position_policy_params` | `None` |
| `max_exposure_pct` | `1.0` |

**因此即使 guardian 的 30 日数据门槛满足，R558 在 guardian 下也会以 `equal` 仓位运行，
而不是 R558 结论所依赖的 `up_vol_target_14` 波动目标仓位。**

这与 paper 闸门 2 是同一个根本问题的两种表现：

| 路径 | 表现 | 后果 |
| --- | --- | --- |
| paper | L158 **显式拒绝** `position_policy` | 无法运行 |
| guardian | **静默忽略**，用默认 `equal` | 能运行，但跑的不是 R558 |
| `walkforward_stream` / `optimize_robust_stream` | `_OPT_BT_FIELDS`（`api/backtest.py` L1019）含 `position_sizing` 但**不含** `position_policy` | 同上 |

**结论（强化 §3A.8/3A.9）**：R558 前向验证的阻塞不只是「闸门豁免」，
而是**所有非历史回测路径都无法承载 `up_vol_target_14`**。
任何用 `equal` 仓位跑出的前向结果都**不能**称为 R558 的验证，
必须作为新研究版本（不同仓位口径）单独预注册。

### 3A.18 唯一同时接受两者的入口（实测确认）

`backend/app/api/backtest.py::strategy_run()`（L428-496）是唯一同时接受
`research_only` 与 `position_policy` 的入口（`position_sizing="policy"` 校验 L443-451、
配置透传 L470-472），但它是**历史回测**：写 `data/backtest_runs/<run_id>.json`，
不产生纸面目标或订单，**不能替代前向验证**。

其余入口全部不满足（实测逐个核对）：
- `api/screener.py` L488-490 / L568-569 / L1037 / L1049：显式过滤或拒绝 `research_only`；
- `api/strategy.py::run_strategy()` L383 → `_get_public_strategy()` L56-63：`research_only` 返回 404；
- `api/mining.py::_validate_selected_strategies()` L847-856：显式拒绝 `research_only`；
- `strategy/paper_auto.py`、`paper_watch.py`、`strategy/monitor.py`、`services/quote_service.py`：
  不检查 `research_only`，但仓位只有 `fixed_amount` / `pct_equity`，无波动目标；
- 未发现名为 `shadow` 的执行引擎；`research_windows.py` 的 "forward" 只是标签/收益计算。

---

## 3B. 代码级缺陷：`build_score_panel()` 的 null 票语义与声明不一致

### 3B.1 缺陷（实测代码对比）

`scripts/research_r578_macro_gated_portfolio.py` 中存在两套不一致的语义：

**声明语义**（`support_fraction()` L199）—— null 不计票，分母只算非 null：

    for state, direction in zip(states, directions, strict=True):
        if state is None:
            continue
        votes.append(...)

**实际执行**（`build_score_panel()` L527）—— null 票被 `fill_null(0.0)` 后计入分母：

    votes.append(
        pl.when(active).then(1.0)
        .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
    )
    support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / float(
        len(factor_pairs)          # <- 分母含 null 票
    )

R578 预注册 `state_rule` 明确写「null state is not a vote」，与实际执行矛盾。

### 3B.2 实测影响量化（主代理复算）

| 项目 | 数值 |
| --- | ---: |
| 存在 null 宏观的交易日 | **17**（2020-12-31、2021-01-04/05 各 1 个 null；2026-10-16 1 个；2026-10-20…2026-11-05 共 13 天 7 个全 null） |
| 声明语义与实际语义 support 不同的 factor-day | **124** |
| 其中 active 状态会翻转的 factor-day | **38** |
| 活跃因子数不同的交易日 | **15** |
| train 窗口差异天数 | **0**（均值 7.0247 完全一致） |
| validation 窗口差异天数 | **0**（均值 3.0699 完全一致） |
| recent 窗口差异天数 | **12**（声明语义均值 **4.2248** vs 实际 **4.0969**） |

最近 12 个交易日的实际差异（声明 vs 实际）：

| 日期 | 声明语义 | 实际 |
| --- | ---: | ---: |
| 2026-10-21 … 2026-10-30 | 5 | 3 |
| 2026-11-02 | 5 | 3 |
| 2026-11-03 | 6 | 3 |
| 2026-11-04 | 11 | 3 |
| 2026-11-05 | 6 | 2 |

### 3B.3 处置

- 这是**代码级语义缺陷**，不能用 amendment 修复（amendment 只能记录，不能改代码或重跑）；
- 已发布的 R578 结果字节保持不变，其 `recent` 段活跃因子数（4.0969）与声明语义（4.2248）不同，
  但 train/validation 完全一致；
- 若要按声明语义重算，必须作为**新研究版本**（新 runner、新预注册、新结果），
  且需重新走完整门禁与标准验证；不得原地修改 R578。

---

## 3C. 数据恢复路径的实测细化（修正 §3.2 的「全部不可恢复」表述）

子代理调查 + 主代理实测，7 个停更字段的可恢复性**并不相同**：

| 字段 | 上游 | 本地源状态 | 可恢复性 |
| --- | --- | --- | --- |
| `shibor_tightness_z` | `data/research/macro/shibor.parquet` | **存在**（2405 行，含 3M-定价） | ✅ 可本地重建 |
| `nh_nl_diff_z` / `nh_nl_diff_20d` | `kline_daily_enriched` + `r78_daily_membership` | K 线到 2026-12-02；成员到 2026-10-14 | ⚠️ 可重建，但受成员名单限制 |
| `hs300_turnover_z` | 同上（HS300 换手） | 同上 | ⚠️ 可重建，但受成员名单限制 |
| `margin_safety_z` | `data/research/r178_margin_account/margin_account.parquet` | **MISSING** | ❌ 需 AkShare 重采 |
| `ah_premium_z` / `ah_premium_chg_1m` | `data/research/r194_ah/`（pairs.json + H 股历史） | **MISSING** | ❌ 需 AkShare 重采 |

### 3C.1 额外发现：r387 日度成员比 R526 多 11 个交易日

| 来源 | query_date 范围 | sessions |
| --- | --- | ---: |
| R526 冻结 bundle | 2020-12-31 … 2026-11-05 | 1414 |
| `data/research/r387_membership/daily_snapshots.parquet` | 2020-12-31 … **2026-11-20** | 1425 |

`data/research/r157_membership/monthly_snapshots.parquet` 只到 2020-12-01（10800 行），不覆盖目标区间。

**注意**：即使使用 r387，也只能把可用窗口从 11-05 推到 **11-20**（11 个交易日），
距离 guardian 的 30 日门槛仍不足，且 11-23…12-02 无任何日度成员来源。
更关键的是：**R578 的预注册绑定 R526 精确哈希**（`input_hashes.membership` =
`3c7bee9c…`），换输入就不再是 R578，只能作为新研究版本。

### 3C.2 修正后的 P0 结论

- 7 个字段**不是全部不可恢复**：4/7 可由本地数据重建（SHIBOR 完全可重建；breadth/turnover 受成员名单限制），
  3/7（AH×2、margin safety）需外部重采；
- 成员名单最多只能补到 2026-11-20，仍不足 30 日门槛；
- 因此**完整 P0 仍不可行**，但「完全不可恢复」的表述需修正为「部分可恢复、但不足以跨过门槛」。

---

## 4. R578 剩余的真实选项（仅列出现有代码/数据支持的）

| 选项 | 可行性 | 依据 |
| --- | --- | --- |
| 同样本重跑 R578 | ❌ 无新证据 | `build_score_panel()` 面板 date_max=2026-11-05，之后 0 行 |
| 用 19 个新 K 线分区做 R578 前向复验 | ❌ 不可行 | 锁死点 A：成员名单无 11-05 之后来源；R530 强制每 session 300 symbol |
| 等 30 个新交易日做 guardian 复验 | ❌ 不可行 | 除锁死点 A/B 外，`data/user_data/strategy_guardian/` 不存在，无 R578 baseline/profile |
| 恢复 7 个宏观字段 | ⚠️ 需新外部采集 | 上游缓存 MISSING；需重跑 AkShare 采集脚本（`fetch_r194_ah.py` 等） |
| 新增 11-05 之后的日度成员来源 | ⚠️ 需用户决策 | 无现有实现；需决定来源与 PIT 口径（严格 PIT 已探明不可得） |
| R578 转为可前向运行策略 | ⚠️ 需用户决策 | 评分在 runner 内（`build_score_panel`），`backend/app/strategy` 无 R578 信号实现；`FactorRankResearchMatrixStrategy` 限制 `_MAX_FACTORS=8`（R578 用 13 因子），且其 `build_matrix_score` 是**每日行 min–max 归一化**并对任一非有限字段整行归零（`score[~universe | ~all_finite] = 0.0`），与 R578 的**横截面 average percentile + 选择性跳过缺失 + active 因子等权**语义不等价 |
| **R558 cash-safety 策略前向验证** | ⚠️ 需新增实现（非配置开关） | `data/strategies/ai/ai_hs300_cash_safety_v14.py` 是真实策略（单复合因子，不触 8 因子上限）；9 个成分在**研究面板/历史回测**中可用，且不依赖那 7 个停更宏观字段；实时引擎用当前名单（`effective_date=1900-01-01`），不依赖日度历史。**但前向链路被三处阻塞**：实时 enriched 缺 11 列（§3A.14）、paper 闸门 2 道拒绝（§3A.8）、guardian 静默改仓位且差 11–22 天（§3A.17）。**R558 在历史回测路径完全可运行**（§3A.15），但「可历史回测」不等于「可前向运行」（§3A.16）。代价：整段用当前成分有幸存者偏差，validation 超额 -21.39%，非独立样本，仍为 `research_only` |

**结论：在当前数据状态下，R578 与 R558 都无法通过现有链路获得新的前向证据。**
继续投入研究轮次只会重复历史；正确动作是补数据前提（R578）或新增前向实现（R558），两者都需要用户决策。

---

## 5. 需要用户决策的四件事

1. **是否引入新的日度 HS300 成员来源**（11-05 之后），以及接受何种 PIT 口径
   —— 严格 PIT 已由 `pit_source_availability_probe_2026-12-03.json` 探明「当前公开源不可得」；
2. **是否重新采集 7 个宏观字段的外部数据**（AkShare 路径），并接受其 `declared`/`reconstruction_proxy` 口径；
3. **是否允许把 R578 转为可前向运行的研究策略**（需要新增策略信号实现，不能复用现有 8 因子上限的 `factor_rank_research`）。
4. **是否为 R558 cash-safety 新增一条研究用前向链路**——R558 是当前**唯一不需要新外部数据源**
   就能进入前向设计的候选线，但它**并非「数据前提已具备即可运行」**：
   - 实时/前向数据供给缺 11 列（`kline_daily_enriched` 仅 15 列，缺 7 财务 + 3 扩展 + `total_shares`，见 §3A.14）；
   - paper 闸门拒绝 `research_only`（L134）与 `position_policy`（L158），见 §3A.8；
   - guardian 不传 `position_policy`，会静默跑成 `equal` 仓位，见 §3A.17；
   - guardian 新交易日不足 30 天门槛（基线 2026-11-05 差 11 天、2026-11-20 差 22 天），且无 baseline 档案。

   因此启动 R558 前向验证需要**新增实现**（承载 `research_only` + 波动目标仓位的研究用前向链路，
   并补齐实时数据供给的 11 列），不是配置开关。需明确接受：整段使用当前 HS300 成分（幸存者偏差）、
   validation 超额为 -21.39%、R558 非独立样本、且仍为 `research_only`。
   注意 R558 在**历史回测路径上完全可运行**（§3A.15），但「可历史回测」不等于「可前向运行」（§3A.16）。

---

## 6. 明确不做

- ❌ 不改写 R526 冻结 bundle 或任何已发布结果字节；
- ❌ 不用 `current_members.json` 当前快照冒充日度历史；
- ❌ 不降低 `load_pit_membership` 的「每 session 300 symbol」校验；
- ❌ 不用 45 天新鲜度上限之外的插值/前向填充复活停更字段（违反 `northbound_source_retirement` 的同类纪律）；
- ❌ 不在 2022-05-05…2026-11-05 样本上再换门禁/权重/窗口。
