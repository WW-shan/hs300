# R578 前向验证数据前提设计（2026-12-04）

> 性质：只读调查结果 + 精确因果链。本文不产生新收益结论，不启用任何策略/因子版本，不生成订单或纸面目标。
> 基线：`main` @ `db76a622`。所有结论均由主代理实测验证，不依赖子代理报告。

---

## 1. 结论：P0 **不可行**（在不引入新外部数据的前提下）

「再等 11 个交易日就能验证 R578」是错误的。R578 的前向验证被**两个独立的数据前提**同时锁死，
且两者都**不能**通过重跑现有脚本解决。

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
| `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet` | 2020-12-31 … **2026-11-05** | 1414 | 300 | git 跟踪，R526 冻结 |
| `data/research/r78_daily_membership/daily_snapshots.parquet` | 2020-12-31 … **2026-10-14** | 1399 | 300 | 更旧 |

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

### 3.2 为什么不能靠重跑构建脚本恢复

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

## 4. R578 剩余的真实选项（仅列出现有代码/数据支持的）

| 选项 | 可行性 | 依据 |
| --- | --- | --- |
| 同样本重跑 R578 | ❌ 无新证据 | `build_score_panel()` 面板 date_max=2026-11-05，之后 0 行 |
| 用 19 个新 K 线分区做 R578 前向复验 | ❌ 不可行 | 锁死点 A：成员名单无 11-05 之后来源；R530 强制每 session 300 symbol |
| 等 30 个新交易日做 guardian 复验 | ❌ 不可行 | 除锁死点 A/B 外，`data/user_data/strategy_guardian/` 不存在，无 R578 baseline/profile |
| 恢复 7 个宏观字段 | ⚠️ 需新外部采集 | 上游缓存 MISSING；需重跑 AkShare 采集脚本（`fetch_r194_ah.py` 等） |
| 新增 11-05 之后的日度成员来源 | ⚠️ 需用户决策 | 无现有实现；需决定来源与 PIT 口径（严格 PIT 已探明不可得） |
| R578 转为可前向运行策略 | ⚠️ 需用户决策 | 评分在 runner 内（`build_score_panel`），`backend/app/strategy` 无 R578 信号实现；`FactorRankResearchMatrixStrategy` 限制 `_MAX_FACTORS=8`（R578 用 13 因子），且其 `build_matrix_score` 是**每日行 min–max 归一化**，与 R578 的**横截面 average percentile + 选择性跳过缺失 + active 因子等权**语义不等价 |

**结论：在当前数据状态下，R578 无法获得任何新的前向证据。**
继续投入研究轮次只会重复历史；正确动作是补数据前提，而补数据前提需要用户决策。

---

## 5. 需要用户决策的三件事

1. **是否引入新的日度 HS300 成员来源**（11-05 之后），以及接受何种 PIT 口径
   —— 严格 PIT 已由 `pit_source_availability_probe_2026-12-03.json` 探明「当前公开源不可得」；
2. **是否重新采集 7 个宏观字段的外部数据**（AkShare 路径），并接受其 `declared`/`reconstruction_proxy` 口径；
3. **是否允许把 R578 转为可前向运行的研究策略**（需要新增策略信号实现，不能复用现有 8 因子上限的 `factor_rank_research`）。

---

## 6. 明确不做

- ❌ 不改写 R526 冻结 bundle 或任何已发布结果字节；
- ❌ 不用 `current_members.json` 当前快照冒充日度历史；
- ❌ 不降低 `load_pit_membership` 的「每 session 300 symbol」校验；
- ❌ 不用 45 天新鲜度上限之外的插值/前向填充复活停更字段（违反 `northbound_source_retirement` 的同类纪律）；
- ❌ 不在 2022-05-05…2026-11-05 样本上再换门禁/权重/窗口。
