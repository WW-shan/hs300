# 实施计划：下一轮研究（2026-12-04）

> 依据设计：`docs/superpowers/specs/2026-12-04-next-research-round-design.md`
> 基线：`main` @ `44960e89`（工作区在设计文档落盘前为干净状态）
> 执行方式：3 个 deepseek 子代理并行，**文件范围强制隔离**；主代理逐个独立实测复核。
> **禁止 commit / push / merge**（`CONTRIBUTING.md` §13 需用户明确确认）。

---

## 任务总览

| 任务 | 归属 | 优先级 | 产出 | 文件范围（互不重叠） |
| --- | --- | --- | --- | --- |
| T1 | 子代理 A | P0-B | K 线污染分区审计报告 + loader 过滤方案 | `scripts/research_r579_kline_integrity_audit.py`、`data/factor_research/research/r579_kline_integrity_audit_*` |
| T2 | 子代理 A | P0-B | ext 26 个停更字段量化报告 | `scripts/research_r579_ext_field_decay_audit.py`、`data/factor_research/research/r579_ext_field_decay_audit_*` |
| T3 | 子代理 B | P1 | 7 个未测纯价量因子的 loader + 预注册 | `scripts/research_r579_untested_price_factor_screen.py`、`data/factor_research/research/r579_untested_price_factor_screen_preregistration.json` |
| T4 | 子代理 B | P1 | 跑通 screen 并发布结果 | `data/factor_research/research/r579_untested_price_factor_screen_result.{json,md,sha256}` |
| T5 | 子代理 C | P0-A | 幸存者偏差披露证据（amendment） | `scripts/research_r579_survivorship_disclosure.py`、`data/factor_research/research/r579_survivorship_disclosure_*` |
| T6 | 子代理 C | P2 | r387 窗口扩展可行性预检 | `scripts/research_r579_window_extension_probe.py`、`data/factor_research/research/r579_window_extension_probe_*` |

**文件范围隔离规则**（违反即回滚）：
- 子代理 A 只允许新建 `scripts/research_r579_kline_integrity_audit.py`、
  `scripts/research_r579_ext_field_decay_audit.py` 及对应 `data/factor_research/research/r579_*` 产物。
- 子代理 B 只允许新建 `scripts/research_r579_untested_price_factor_screen.py` 及对应产物。
- 子代理 C 只允许新建 `scripts/research_r579_survivorship_disclosure.py`、
  `scripts/research_r579_window_extension_probe.py` 及对应产物。
- **任何子代理都不得修改** `data/kline_daily*`、`data/ext_data/*`、`data/hs300/*`、
  `backend/**`、`scripts/research_r5{26,30,47,75,78}*`、`docs/superpowers/specs/**`、
  `data/factor_research/research/r5{26,30,47,75,78}*`（冻结证据）。
- **任何子代理都不得执行** `git add` / `git commit` / `git push` / `git checkout` / `git reset`。

---

## 子代理 A：数据完整性审计（任务 T1 + T2）

### 目标
量化并定位 K 线污染分区与 ext 停更字段，产出**只读审计证据**。**不修改任何数据文件。**

### T1 — K 线污染分区审计

**步骤**

1. 新建 `scripts/research_r579_kline_integrity_audit.py`，
   `research_type="attribution"`（只读审计，不产生收益结论）。
2. 扫描 `data/kline_daily` 与 `data/kline_daily_enriched` 的全部分区：
   - 每个分区的行数、distinct symbol 数、`date` 列的 min/max（校验分区名与 `date` 列一致）；
   - 与 `data/hs300/current_members.json` 的交集大小；
   - 与 `data/kline_index_daily` 的日期存在性对照（判断是否交易日）。
3. 判定规则（写进代码常量，不硬编码在分支里）：
   - `rows > 400` → `full_market_snapshot`；
   - `rows < 200` → `suspicious_partial`；
   - 分区名日期在 `kline_index_daily` 中不存在 → `non_trading_day`。
4. 输出一张逐分区表 + 汇总：
   - 6 个已知异常分区的完整诊断（symbol 样例、与当前名单交集、非 HS300 symbol 数）；
   - `601059.SH` 与 `002294.SZ` 在 2026-10-08…2026-10-16 的逐日存在性；
   - `kline_daily` 与 `kline_daily_enriched` 行数是否逐分区一致。
5. **不得**删除、重写或移动任何分区文件。

**验收**
- 结果 JSON/MD 齐备且有 `.sha256` sidecar；
- 6 个异常分区全部被分类，且分类依据可从输出中读出；
- 报告明确写「本审计未修改任何数据文件」；
- `git status --porcelain` 只出现本任务新建文件。

**必跑校验**
```bash
backend/.venv/bin/python scripts/research_r579_kline_integrity_audit.py --help
git status --porcelain
git diff --check
```

### T2 — ext 停更字段量化

**步骤**

1. 新建 `scripts/research_r579_ext_field_decay_audit.py`，`research_type="attribution"`。
2. 扫描 `data/ext_data/alt_hs300_v3_2026_12_02/timeseries` 全部 2163 个分区：
   - 每分区行数（应为 459）、列集合（应为 110 列，含 `symbol`，**无 `date` 列**）；
   - 逐字段统计：首个全空日、最后一个有非 null 值日、逐日全空字段数的时间序列。
3. 产出：
   - 26 个停更字段的「最后有效日」表；
   - R578 的 13 个 `FACTOR_DIRECTIONS` 因子列在 2026-11-05 与 2026-11-20 的 null 数对照；
   - 重建可行性分级（本地可重建 / 依赖成员名单 / 需外部重采），
     并对「本地可重建」类逐个检查 `data/research/macro/*` 是否真的存在对应文件。
4. 明确记录 `data/research/r194_ah`、`data/research/r178_margin_account` **不存在**这一事实。

**验收**
- 26 个字段的「最后有效日」与设计文档 §4 一致；
- R578 的 13 个因子列 null 数对照表完整；
- 报告列出 `data/research/macro/` 下实际存在的文件名与其日期范围。

**必跑校验**
```bash
backend/.venv/bin/python scripts/research_r579_ext_field_decay_audit.py --help
git status --porcelain
git diff --check
```

---

## 子代理 B：7 个未测纯价量因子 screen（任务 T3 + T4）

### 目标
为 7 个从未被任何研究 JSON 引用的纯价量因子产出**第一份** IC / 覆盖率 / 增量证据。

### T3 — loader + 预注册

**步骤**

1. 新建 `scripts/research_r579_untested_price_factor_screen.py`，
   `research_type="statistical_screen"`（**不得**冒充组合收益结论）。
2. 参数对齐 R575 模板（`scripts/research_r575_untapped_incremental_screen.py`）：
   ```
   HORIZON = 5   MINIMUM_CROSS_SECTION = 30   MINIMUM_COVERAGE = 0.75
   MINIMUM_VALID_DATES = 500   MINIMUM_TRAIN_IC = 0.005
   MAX_INCREMENTAL_P = 0.20   MAX_FDR_Q = 0.20   MAX_STABLE7_CORRELATION = 0.85
   START = 2022-05-05   TRAIN_END = 2024-12-31
   VALIDATION = 2025-01-01…2025-10-13   RECENT_START = 2025-10-14   END = 2026-11-05
   ```
3. 因子加载路径（**已由主代理实测验证可行**）：
   ```python
   # 1) 读 enriched K 线（15 列，无中间指标列）
   base = scan("data/kline_daily_enriched/date=*/part.parquet") \
       .filter(symbol in members & date in [LOAD_START, END]) \
       .select(["symbol","date","open","high","low","close","volume",
                "amount","turnover_rate","consecutive_limit_ups"]) \
       .collect().sort(["symbol","date"])
   # 2) 物化指标依赖闭包
   NEED = {"amplitude","atr_14","momentum_20d","momentum_60d","rsi_14",
           "vol_ma5","vol_ma10","prev_close"}
   ind = compute_indicators(base, needed=NEED)
   # 3) 取表达式
   expr = scoring_value_expr(ind.columns, factor_id)
   out = ind.with_columns(expr.alias(factor_id))
   ```
   依赖闭包（实测）：
   `amplitude_trend_20_60→amplitude` / `atr_14→atr_14` / `mom_accel_20_60→momentum_20d,momentum_60d` /
   `rsi_14_delta_5d→rsi_14` / `vol_regime_5_60→close` / `vol_trend_5_10→vol_ma5,vol_ma10` /
   `vol_trend_5_60→volume`。
4. **必须排除污染分区**：loader 需显式跳过
   `date=2026-10-15`（非交易日，1 行）与 `date=2026-10-16/19/20/21/22`（全市场 5563–5570 行）。
   在代码中用常量 `EXCLUDED_PARTITIONS` 声明，并在结果 JSON 的 `inputs` 中记录被排除的分区列表。
5. 成员名单用 `data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet`
   （本轮**不**切换 r387，见 T6）。
6. 预注册 JSON 必须显式声明：
   - 7 个候选因子 id 与 registry spec（kind / warmup_bars / scale_free / dependencies）；
   - **幸存者偏差披露**：窗口内有效横截面 median 248/300、min 208、max 300、
     637/1093 session 低于 250（引用 `r579_survivorship_disclosure_*` 若已存在，否则引用设计文档 §2）；
   - `atr_14` 的 `scale_free=False` → 需行业+规模中性化，或同时报告 `atr_pct`；
   - `rsi_14_delta_5d` 的 100.0 饱和边界 → 声明 winsorize / clip 口径；
   - 被排除的 6 个污染分区；
   - 判定门槛（上述 8 个常量）。
7. 使用项目组件：`ResearchResultEnvelope` / `publish_research_artifacts` /
   `build_standard_validation_receipt` / `check_standard_validation_constraints` /
   `calculate_rank_ic` / `pairwise_cross_sectional_correlation` / `stats_v2`。

**验收**
- `--help` 可运行；
- 预注册 JSON 存在且包含上述全部声明项；
- 预注册通过 `check_standard_validation_constraints`（若该函数适用于预注册阶段）。

### T4 — 跑通并发布

**步骤**

1. 运行 runner 产出 `data/factor_research/research/r579_untested_price_factor_screen_result.json` + `.md`。
2. 每个因子必须报告：IC（全样本 / train / validation / recent）、覆盖率、有效日期数、
   与 stable7 的最大相关性、增量 IC 与 q 值、判定状态。
3. 未过门槛的因子**留在负知识**，不得硬写成推荐。
4. 写 `.sha256` sidecar；登记 ResearchLedger。

**验收**
- 7 个因子全部有 IC / 覆盖率 / 增量三项；
- 结果 JSON 含 `research_type="statistical_screen"`、`active_version=null`；
- sidecar 校验通过（`sha256sum -c` 等价）；
- `git status --porcelain` 只出现本任务新建文件。

**必跑校验**
```bash
backend/.venv/bin/python scripts/research_r579_untested_price_factor_screen.py --help
python3 scripts/audit_research_conformance.py
python3 scripts/audit_research_research_assets.py
python3 scripts/audit_research_contract.py
cd backend && uv run --frozen pytest tests/test_research_conformance_contract.py \
  tests/test_research_hygiene.py tests/test_research_contract.py -q
cd .. && git diff --check
```

---

## 子代理 C：幸存者偏差披露 + 窗口扩展预检（任务 T5 + T6）

### 目标
把本轮最重要的新发现固化成不可篡改证据，并评估 r387 窗口扩展的真实可行范围。

### T5 — 幸存者偏差披露（最高优先）

**步骤**

1. 新建 `scripts/research_r579_survivorship_disclosure.py`，
   `research_type="attribution"`（解释已冻结结果，**不得**重新选样或晋升版本）。
2. 独立复算（不引用设计文档数字，全部现算）：
   - 排除 6 个污染分区后，干净 K 线全史 distinct symbol 数与具体列表；
   - 与 `data/hs300/current_members.json`（记录其 `as_of` / `source`）的差集；
   - R526 bundle 的 distinct symbol 数、不在当前名单的 symbol 数、
     在干净 K 线中完全无数据的 symbol 数与完整列表；
   - 彻底缺失（连污染分区也无）的 symbol 列表；
   - 仅出现在污染分区的 symbol 数与列表；
   - R578 窗口（2022-05-05…2026-11-05）逐日 `have` / `want` / `missing`：
     min / median / max、`have<200` / `have<250` / `have<30` 的 session 数；
   - 逐日示例（至少 4 个日期）。
3. 引用 R578 结果的 SHA-256：
   `data/factor_research/research/r578_macro_gated_portfolio_result.json` 及其 sidecar。
4. 结论表述必须严格：
   - **只披露偏差幅度与方向**（做多端系统性避开未来输家 → 组合收益被高估）；
   - **不得**宣称 R578 结论被推翻；
   - **不得**改写 `r578_macro_gated_portfolio_result.json` 的任何字节。
5. 输出 `data/factor_research/research/r579_survivorship_disclosure_<date>.json` + `.md` + `.sha256`。

**验收**
- 数字与设计文档 §2 一致（主代理会独立复核）；
- R578 结果 SHA-256 被正确引用；
- 报告含「本证据为 amendment，不修改原结果字节」的明示声明；
- sidecar 校验通过。

### T6 — r387 窗口扩展可行性预检

**步骤**

1. 新建 `scripts/research_r579_window_extension_probe.py`，
   `research_type="feasibility_probe"`（**不得**声明可交易性、收益或生产可用）。
2. 独立复算并报告：
   - r387 与 r526 的 shape / sessions / 每 session symbol 数 / 日期范围 / distinct symbol；
   - 在共同 session 上的 `(query_date, symbol)` 双向 anti-join 行数与 `name` 差异行数；
   - r387 多出的 session 完整列表；
   - r387 是否满足 `load_pit_membership` 的 `counts == [300]` 校验（实际调用该函数验证）。
3. 明确列出**扩展的硬约束**：
   - `alt_hs300_required_fields.parquet` / `five_leg_required_fields.parquet` 的最大日期（应为 2026-11-05）；
   - `industry_history.parquet` 的最大 `effective_date`（应为 2026-10-14）；
   - K 线在 2026-11-06…2026-11-20 的分区行数与 symbol 覆盖。
4. 结论必须写明：
   - 窗口扩展**仅适用于纯价量因子**，不适用于 R578 依赖的必需字段；
   - +11 交易日**远低于**任何独立 OOS 门槛，**不得**当作前向验证。
5. 输出 `data/factor_research/research/r579_window_extension_probe_<date>.json` + `.md` + `.sha256`。

**验收**
- 双向 anti-join 均为 0 行、`name` 差异 0 行（主代理会复核）；
- `load_pit_membership` 实际调用结果被记录；
- 三条硬约束的日期全部被实测并写入；
- 报告含「不得当作前向 OOS」的明示声明。

**必跑校验**
```bash
backend/.venv/bin/python scripts/research_r579_survivorship_disclosure.py --help
backend/.venv/bin/python scripts/research_r579_window_extension_probe.py --help
python3 scripts/audit_research_conformance.py
python3 scripts/audit_research_research_assets.py
python3 scripts/audit_research_contract.py
cd backend && uv run --frozen pytest tests/test_research_conformance_contract.py \
  tests/test_research_hygiene.py tests/test_research_contract.py -q
cd .. && git diff --check
```

---

## 主代理监督流程

每个子代理返回后，主代理**必须独立实测复核**（不采信报告）：

1. `git status --porcelain` — 确认只有该子代理的允许文件，无越界修改。
2. 独立重跑核心数字（污染分区 6 个、ext 26 个停更字段、7 个未测因子、
   r578 窗口 `have` median 248、r387 anti-join 0 行）。
3. sidecar 校验：`sha256sum` 对每个新产物。
4. 跑审计脚本与后端测试（见各任务「必跑校验」）。
5. 若发现越界修改或数字不符 → 立即回滚该子代理的改动并重新分派。

**全部任务完成后**：
- 汇总一份中文报告给用户，明确区分「实测」与「文档声称」；
- **不执行** commit / push，等用户明确确认。
