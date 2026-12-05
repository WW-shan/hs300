# 第三轮研究设计：恢复历史成分 + 污染隔离机制 + 停更字段重建（2026-12-04）

> 本文由主代理在复核完 R579 全系列证据后撰写。所有「实测」数字均由 `backend/.venv/bin/python` 独立重算，
> 未采信任何子代理或既有文档的断言。所有「文档声称」项已标注来源。
>
> 前置文档：`2026-12-04-next-research-round-design.md`（第二轮，§9 的 P0-A/P1/P2 已完成）。
> 本文是它的续篇，只覆盖**尚未完成且现在有新证据支撑**的部分。

---

## 0. 第二轮收尾状态（已复核）

| 证据 | research_id | 台账 seq | 主代理复核结论 |
| --- | --- | ---: | --- |
| 未测因子筛选 | `R579` | 201 | 7 因子全 `rejected`，`finalists=[]`，`data_gaps=[]` |
| ext 停更字段审计 | `R579B` → `R579B2` | 202 → 206 | 已 supersede |
| 幸存者偏差披露 | `R579-SB` → `R579-SB2` | 203 → 207 | 单调性表述已修正（年度趋势下降 ≠ 逐日单调） |
| 窗口扩展预检 | `R579-WX` → `R579-WX2` | 204 → 208 | 三项限定已补齐；扩展**不能**消除幸存者偏差 |
| K 线完整性审计 | `R579A` → `R579A2` | 200 → 205 | 6 个污染分区已定位 |
| 历史成分恢复可行性 | `R579-RF` | **未绑定** | 10/10 gate 通过；**本轮首要任务之一是绑定** |
| 台账证据审计 | （非 research） | — | `unresolved=0`；seq 133 runner drift 已入 `KNOWN_HISTORICAL_GAPS` |

台账现状：**208 条**，`head.last_sequence=208`，`last_record_hash=sha256:c2de0c30…457ccce`，`ResearchLedger.verify()` OK。
`scripts/audit_research_research_assets.py` 的 `OUTPUT` 常量 = `research_asset_ledger_2026-12-04_v83.json`（与磁盘一致）。

---

## 1. 本轮新增的三个决定性实测（主代理独立重算）

### 1.1 🔴 R578 的 panel 已经自动中和了污染分区 —— P0-B 需重新定位

第二轮 §9 把 P0-B 写成「消除 6 个污染分区对后续所有横截面统计的影响」。**本轮实测表明这个描述过宽**：

`scripts/research_r547_incremental_factor_screen.py:241 _load_price_panel()` 的真实链路：

```
paths = sorted((root/"data"/"kline_daily_enriched").glob("date=*/part.parquet"))
prices = scan_parquet(paths)
          .filter(pl.col("symbol").is_in(sorted(membership["symbol"].unique())))
                 # ↑ 460 个 r526 symbol 白名单
                 & (date >= LOAD_START=2019-01-01) & (date <= END=2026-11-05))
...
return prices.join(membership, on=["symbol","date"], how="inner")
                              # ↑ (symbol,date) 双重 inner join
```

**实测 R578 真实 panel（`r547._load_price_panel(ROOT, membership)`）**：

| date | enriched 分区行数 | 分区 distinct symbol | **R578 panel 行数** | **panel distinct** |
| --- | ---: | ---: | ---: | ---: |
| 2026-10-15 | 1 | 1 | **0** | **0** |
| 2026-10-16 | 5570 | 5570 | **299** | **299** |
| 2026-10-19 | 5563 | 5563 | **300** | **300** |
| 2026-10-20 | 5567 | 5567 | **300** | **300** |
| 2026-10-21 | 5566 | 5566 | **300** | **300** |
| 2026-10-22 | 5567 | 5567 | **300** | **300** |

- `2026-10-15`（非交易日、单行 `002294.SZ`）：r526 在该日 **0 个成员** → inner join 后 **0 行**，自动消失。
- 5 个全市场快照日：`is_in(460)` + inner join 把 5563–5570 行压回 299–300 行。
- `2026-10-16` 只有 299 而非 300：r526 当日成员 `601059.SH` 在该分区**不存在**（其干净 K 线止于 2026-09-14）。

**结论**：R578 与 R579 的**已发布结果不受 6 个污染分区影响**。因此 P0-B 的正确目标不是「修复历史结果」，
而是「**新增 loader 层的显式隔离机制，防止未来任何不 join 名单的 loader 静默吃到全市场快照**」。

### 1.2 🔴 后端默认 loader 确实会吃到污染分区（真实未修复缺陷）

实测 `app.parquet.scan_enriched_parquet(parquet_glob(data/kline_daily_enriched))` 无任何过滤：

| date | rows | distinct symbols |
| --- | ---: | ---: |
| 2026-10-15 | 1 | 1 |
| 2026-10-16 | 5570 | 5570 |
| 2026-10-19 | 5563 | 5563 |
| 2026-10-20 | 5567 | 5567 |
| 2026-10-21 | 5566 | 5566 |
| 2026-10-22 | 5567 | 5567 |

任何**不**做名单 inner join 的下游（`parquet.py:44`、`tickflow/repository.py:206/214/393-397/431`、
`backtest/engine.py:685`、`indicators/pipeline.py:1641/1649/1684/1774/1996`、
`factor_research/financial_pit.py:106`、`backtest/entry_inputs.py:197/237`）都会看到 5570 行的横截面。

### 1.3 🔴 复权因子是恢复历史成分的**第二个**硬约束（第二轮未量化）

R579-RF 补充实测（`data/adj_factor/all.parquet` 当前字节）：

| 项 | 值 |
| --- | ---: |
| adj_factor distinct symbol | 295 |
| 历史成分（160 个）中有复权因子 | **1**（仅 `601059.SH`） |
| 历史成分中缺复权因子 | **159** |
| 当前名单（300）中有复权因子 | 294 |
| 当前名单中缺复权因子 | 6 |

- 上游 `stock_zh_a_daily(adjust="hfq-factor")` 对 10/10 探测目标**全部成功**（含退市股）。
- 因此复权因子**可补**，但它是与价格**独立**的第二条抓取链，工作量与价格链相当。
- 当前名单缺复权因子的 6 个：`000792.SZ 002294.SZ 688047.SH 688506.SH 688521.SH 688981.SH`
  —— 均为 2020 后上市新股 / 科创板，`raw_close == close`（无复权事件），属**正常**，不是缺陷。

---

## 2. 本轮任务（按「能否产生新证据」+「风险」排序）

### T1 — 把 R579-RF 绑定入台账（P0，纯台账，零风险）

R579-RF 已完整落盘（10/10 gate、sidecar 齐备），但 `ledger_registration="deferred_to_supervisor"`。
本轮把它作为 **seq 209** 绑定。

**硬约束（已实测）**：
- `research_id="R579-RF"` 与既有 208 条无 overlap（已确认）。
- `operation` 必须唯一。`automation.py:809 _matching_binding()` 对同 `operation`+同 `research_id` 的多条会 `raise ValueError("multiple ledger bindings")`。
  → 用 `r579_historical_constituent_recovery_feasibility_published`。
- `research_type="attribution"` **必须**提供非空 `source_result_hashes`（否则 pydantic `ValidationError`）。
  → 已实测 `source_result_hashes=["318db40457e341cbb2641abf7b7ebbed1b9b65cc0ca79cba48939299633b9509"]`。
- `evidence_paths` 与既有记录重叠 + 不同 `research_id` 会 `raise ValueError("research evidence already bound to another run")`
  → R579-RF 的两个 evidence 路径是全新的，无重叠（需实测确认）。
- 复用现成 `scripts/bind_r579_deferred_research.py` 的模式（走 `bind_research_evidence` 公共 API，**不手写台账 JSON**，幂等）。

**验收**：`records.jsonl` = 209 行；`head.last_sequence=209`；`ResearchLedger.verify()` OK；
`audit_research_ledger_evidence.py` 对 seq 209 报 `status=ok / disposition=ok`；幂等（重跑 `created=false`）。

---

### T2 — 污染分区显式隔离机制（P1，需改 `backend/**`，**先做只读设计 + 测试，再动代码**）

**目标**：让「默认 loader 不返回 >400 行的分区」成为**可测试的契约**，而不是靠每个调用方自觉 join 名单。

**必须遵守的红线**：
1. **不得静默重写历史分区字节**。6 个分区文件保持原样。
2. **不得**改动已发布研究结果的任何字节。
3. 仓库**当前无任何** quarantine / excluded_partition / blacklist 机制（已全文搜索确认）→ 必须新建。

**设计要求**：
- 新增一个分区清单常量模块（例如 `backend/app/data_quality/kline_partitions.py`），显式列出：
  - `NON_TRADING_DAY_PARTITIONS = ("date=2026-10-15",)`
  - `FULL_MARKET_SNAPSHOT_PARTITIONS = ("date=2026-10-16","date=2026-10-19","date=2026-10-20","date=2026-10-21","date=2026-10-22")`
  - 每项带**理由**与**发现日期**。
- 新增 `safe_partition_glob()` 或等价 helper，在 glob 层排除上述分区。
- 新增 `backend/tests/test_kline_partition_quarantine.py`，断言默认路径不返回 >400 行的分区。
- **注意**：`audit_research_research_assets.py` 只扫 `scripts/research_*.py` 与 `scripts/verify_r*.py`，
  新增 `backend/app/data_quality/*.py` 与 `backend/tests/*.py` **不会**进入研究资产台账，无需 bump `OUTPUT`。

**风险控制**：本任务**分两步交付**——子代理先交「只读诊断 + 设计草案 + 测试骨架（红）」，
主代理复核后再决定是否让第二个子代理落实现。**不得**在同一步同时改 `backend/**` 与跑全量测试。

---

### T3 — 历史成分恢复的**执行方案设计**（P1，纯文档 + 预注册，不抓数据）

R579-RF 已证明「数据可得上游、拦截在仓库侧」。本任务产出一份**可审批的执行方案**，不实际抓取。

**必须包含**：
1. **两处门禁的精确放开方案**：
   - `backend/app/plugins/akshare/provider.py:1041` `share_change`：`requested = sorted(set(requested) & hs300_universe)`
   - `backend/app/plugins/akshare/provider.py:908` `adj_factor`：`candidates = sorted(requested & membership)`
   - `get_daily`（:628）**无** HS300 过滤 —— 这点必须在方案中如实写明（它不是拦截点）。
   - 放开必须是**显式 opt-in 参数**（例如 `universe="hs300_current" | "explicit"`），**不得**改默认值。
2. **akshare 适配器 fallback 方案**：
   - 根因（已定位）：`akshare/stock/stock_zh_a_sina.py:202-204`，`stock_zh_a_daily(adjust="")`
     除价格载荷外还请求 `StockService.getAmountBySymbol`；该接口对退市/无股本记录股返回
     `var KKE_ShareAmount_xxx=(null);` → `txt.find("[") == -1` → `demjson.decode(txt[-1:0])` 抛 `JSONDecodeError`
     → **整只 symbol 的价格行全部丢弃**。
   - fallback 必须在 **provider 层**（自己解 `https://finance.sina.com.cn/realstock/company/{}/hisdata_klc2/klc_kl.js`
     + `py_mini_racer` + `akshare.stock.cons.hk_js_decode`），**不得** monkey-patch 第三方库。
3. **工作量与顺序**：160 symbol / 86,533 symbol-day；价格链与复权因子链独立。
4. **风险与不做**：明确「恢复后需重新跑 R578 等所有历史研究 → 那是新一轮，不是本轮」；
   明确「不得据此宣称 R578 结论变化」。

**研究类型**：`feasibility_probe`（承接 R579-RF）或 `attribution`。产出预注册 + 结果 + MD + sidecar + 台账 seq 210。

---

### T4 — 停更字段的**可重建子集**实测（P2，纯只读，产新证据）

第二轮 §9 的 P3 列出 26 个停更字段。本任务只做**本地可重建**的子集，其余标为「需用户决策」。

**已知（第二轮实测）**：
- `shibor_tightness_z`：`data/research/macro/shibor.parquet` 到 2026-11-13 → **本地可重建**。
- 依赖成员名单的 6 个：`turnover_hhi_z` / `top30_amount_share_z` / `hs300_turnover_z` /
  `hs300_turnover_chg_20d` / `nh_nl_diff_20d` / `nh_nl_diff_z` → 依赖成员名单，**而成员名单正是本轮 T3 要恢复的**。
  → 本任务只**量化**其「当前名单 vs r526 历史名单」两种口径的差异，不重建。
- 需外部重采的 10+ 个：**明确标为 out-of-scope**（`data/research/r194_ah`、`data/research/r178_margin_account` **不存在**）。

**验收**：一份 `feasibility_probe` 证据，逐字段给出「最后有效日 / 重建前置条件 / 是否 out-of-scope」；
台账 seq 211。

---

## 3. 明确不做（本轮）

1. **不**在 2022-05-05…2026-11-05 的同样本上重跑那 7 个因子换门禁（第二轮 §10.1 仍然有效；R579 已全 rejected）。
2. **不**把 R579-RF 的恢复路径当作「R578 结论被推翻」的依据。
3. **不**实际抓取任何历史成分价格/复权因子数据（T3 只出方案）。
4. **不**静默重写 6 个污染分区的字节。
5. **不**修改 `data/kline_daily*` / `data/ext_data` / `data/hs300` / `data/factor_research/research/r526_*` /
   `r578_macro_gated_portfolio_result.json` / `data/research/r387_membership`。
6. **不**自动 `git add` / `commit` / `push` / `merge`（`CONTRIBUTING.md` §13 需用户明确确认）。
7. **不**并行重写图表、指标、因子、回测、存储或数据源框架（`AGENTS.md` 执行纪律）。
8. **不**修改 `scripts/audit_research_research_assets.py` 的 `OUTPUT` 常量，除非新增了 `scripts/research_*.py`
   且确实需要新版本号（若需要，**必须**与磁盘文件一致）。

---

## 4. 子代理任务拆分与并发编排

**并发槽位 4（含主代理）→ 最多 3 个子代理同时。**

| 轮次 | 代理 | 任务 | 触碰范围 | 是否改台账 |
| --- | --- | --- | --- | --- |
| 1 | `t1_bind_rf` | T1 绑定 R579-RF | `scripts/bind_*`、台账 | **是（seq 209）** |
| 1 | `t2_quarantine_design` | T2 只读诊断 + 设计草案 + 测试骨架（**不改 backend 实现**） | 新建文件 | 否 |
| 1 | `t4_stale_field_subset` | T4 停更字段可重建子集实测 | 新建 `scripts/research_*` + 产物 | **是（seq 211）** |
| 2 | `t3_recovery_plan` | T3 恢复执行方案（等 T1 完成，避免台账竞争） | 新建 `scripts/research_*` + 产物 | **是（seq 210）** |

**台账写入冲突规避**：T1/T3/T4 都要写台账。`ResearchLedger` 有 `FileLock` 保证链完整，
但 `audit_research_contract.py` 等审计脚本在别的代理 runner 半落地时会瞬时 fail-closed。
→ **每个代理完成自己的台账写入后，必须自己跑一遍 3 个审计脚本**（串行），
并如实报告是否出现过「别人造成的瞬时失败」。

---

## 5. 全局验收命令（每个代理都要跑，串行）

```bash
cd /Users/ww/Project/hs300
backend/.venv/bin/python scripts/audit_research_contract.py
backend/.venv/bin/python scripts/audit_research_conformance.py
backend/.venv/bin/python scripts/audit_research_research_assets.py
cd backend && uv run --frozen pytest tests/test_research_conformance_contract.py \
    tests/test_research_hygiene.py tests/test_research_contract.py -q
cd /Users/ww/Project/hs300 && git diff --check
```

**macOS 无 `timeout` 命令；`rm -f` 被策略拒绝（用 Python `pathlib.unlink()`）。**
**Python 必须用 `backend/.venv/bin/python`；pytest 必须 `cd backend && uv run --frozen pytest`。**
