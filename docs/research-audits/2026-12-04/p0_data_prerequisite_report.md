# R578 P0 数据前提只读调查报告

- 日期：2026-12-04
- 范围：只读检查代码、冻结研究件与本地数据；未重跑任何 research runner、回测或数据构建。
- 结论口径：不把计划中的 API/机制当成已实现能力；以下每项均给出当前文件、函数与行号，数据日期另附实测命令结果。

## 0. 总裁决

**部分可行；完整 P0 修复不可行。**

| 问题 | 当前事实 | 裁决 |
| --- | --- | --- |
| R578 原冻结窗口 `2022-05-05..2026-11-05` 的成员名单 | R526 已覆盖到 11-05，1093 个交易日、每日 300 只 | 原窗口不缺成员；不应改写 |
| 11-06 之后完整日度名单 | 本地 R387 名单只到 11-20；11-23..12-02 无日度观测来源 | 不可完整补齐 |
| 7 个停更宏观字段 | 由 5 份冻结月度扫描生成，扫描止于 2026-08-31，再经 45 天自然日上限，最后非空恰为 10-16 | 4/7 有本地原始数据可重建到 11-05；3/7 当前仓库无原始缓存，需重新采集 |
| 仅用 19 个新 K 线分区做 R578 前向诊断 | R547 价格读取硬截到 11-05，且与冻结成员名单 inner join；新分区不会进入评分面板 | 不可行 |
| guardian / paper / R387 forward shadow | 均是真实机制，但不是 R578 的载体 | 当前均不可承载 R578 |
| 额外代码级 P0 | `build_score_panel()` 实际把 null 宏观票计为 0，和其声明的“null state is not a vote / non-null denominator”不一致 | 即使补数据，也需新版本修正语义；不能原地改 R578 |

## 1. Q1 成员名单

### 1.1 `_load_membership()` 与 `_load_price_panel()` 的真实行为

调用链：

`scripts/research_r578_macro_gated_portfolio.py::build_score_panel()`（L465-472）
→ `_load_membership()`（L437-439）/ `_load_price_panel()`（L442-444）
→ `scripts/research_r547_incremental_factor_screen.py::_load_membership()`（L236-238）/ `_load_price_panel()`（L241-285）
→ `scripts/research_r530_unified_factor_library_mc.py::load_pit_membership()`（L134-149）。

成员读取行为：

- R547 `_load_membership()` 只委托 `r530.load_pit_membership(root)`，本身没有日期参数：`scripts/research_r547_incremental_factor_screen.py:236-238`。
- R530 固定读取 `r526_unified_pit_bundle_window/daily_snapshots.parquet`，只取 `query_date` 与 `symbol`，将它重命名为 `date`，最后强制每个 date 恰有 300 个 symbol：`scripts/research_r530_unified_factor_library_mc.py:134-149`。
- 因而成员框架是“文件里有的 query_date”，不是从上一次快照向后填充；缺失日期没有生成逻辑。

价格面板行为：

- `_load_price_panel()` 扫描 `data/kline_daily_enriched/date=*/part.parquet`，先按 `date <= END` 过滤；R547 的 `END` 是 `2026-11-05`：`scripts/research_r547_incremental_factor_screen.py:65, 244-253`。
- 它只保留成员文件中出现过的 symbol，计算 5 日 forward return 与流通市值代理，再映射行业：同文件 L243-282。
- 最后执行 `prices.join(membership, on=["symbol", "date"], how="inner")`：同文件 L283-285。因此只要某交易日不在成员文件中，该日全部价格行都会被 inner join 丢弃；不是 left join，也不是成员前向填充。
- R578 的 `build_score_panel()` 以该交集面板为唯一 `symbol/date` 骨架，后续因子和宏观状态都左连接回它：`scripts/research_r578_macro_gated_portfolio.py:469-478, 507`。所以 11-05 之后即使有 K 线，也没有候选行。

### 1.2 `data/hs300/current_members.json` 的真实结构

当前文件结构（实测）：

- 顶层字段：`as_of`、`source`、`fetched_at`、`count`、`members`。
- `members` 仅含 `symbol`、`name`。
- 当前值：`as_of="2026-12-03"`、`source="csindex"`、`fetched_at="2026-12-04T10:07:17+08:00"`、`count=300`：`data/hs300/current_members.json:1-6`。
- 没有逐日数组、没有 query_date、没有历史快照。文件本身被 `.gitignore` 忽略：`.gitignore:178-181`。

### 1.3 写入函数、TTL 与是否存在按日落盘

- TTL 常量是 6 小时：`backend/app/hs300/current.py:33-35`。
- 当前名单拉取：`fetch_current_members()` L212-233；CSIndex 固定 XLS URL 的读取在 `_fetch_csindex_frame()` L98-130；`_members_from_frame()` 按 symbol 去重并把日期最大值记为 `as_of`，不保留历史：L171-209。
- 缓存路径固定为 `data/hs300/current_members.json`：`default_cache_path()` L236-237。
- 读取只接受当前 members 数组；旧版 `source=="snapshot"` 会被拒绝：`_read_cache()` L240-264。
- 写入使用临时文件后 `replace` 同一个 JSON，本次成功结果覆盖上一次：`_write_cache()` L267-277。
- 新鲜度判断只用 `fetched_at` 与 TTL：`_is_fresh()` L280-287。
- 读取流程是“新鲜缓存 → 过期缓存+后台刷新 → 同步拉取 → fail-closed”；后台刷新仍写同一个文件：`load_current_members()` L290-354。全程没有按日落盘历史。

搜索结论：

- `backend/app` 中唯一写 HS300 成员缓存的是 `backend/app/hs300/current.py::_write_cache()`；`financial_pit._member_symbols()` 也只读这个当前 JSON，不写历史：`backend/app/factor_research/financial_pit.py:80-96`。
- `scripts/` 中的相关文件：
  - `fetch_r157_membership.py::main()` 只取 2018-2020 月频，写 `data/research/r157_membership/monthly_snapshots.parquet`，依赖 BaoStock：L16-81。
  - `fetch_r203_turnover_history.py::_fetch_membership()` 只取 2017 月频，依赖 BaoStock：L50-86。
  - `research_r410_historical_membership.py::membership_frame()` 与 `backfill_hs300_history.py::_historical_members()` 只读取既有 r78 日频文件，不生成新名单：`scripts/research_r410_historical_membership.py:32-41`、`scripts/backfill_hs300_history.py:28-37`。
  - `research_r526_unified_pit_input_bundle.py::main()` 只冻结既有文件：L25-40。
- 但仍有一个真实例外存在于仓内研究证据目录，而不是 `scripts/`：`data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/run_r381_pit_data_audit.py::repair_membership()`（L437-476）会按传入 sessions 补齐名单，缺失日用 `_query_baostock_snapshot()`（L422-434）查询 BaoStock，写新的 Parquet。它依赖 `import baostock`（L446）。
- `backend/pyproject.toml:7-52` 的依赖列表没有 BaoStock；当前 `backend/.venv` 也没有该包。因而这条“已有代码”实际上不能在现有锁定环境执行；它属于新外部依赖。

本工作区另有：

- `data/research/r381_membership/daily_snapshots.parquet`：2020-12-31 至 2026-11-05。
- `data/research/r387_membership/daily_snapshots.parquet`：2020-12-31 至 2026-11-20；11-06..11-20 每日 300 行，`update_date` 不晚于 query_date；R387 runner 的 `validate_membership()` 会强制这些约束：`data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/run_r387_forward_shadow_confirmation.py:155-171`。
- r387 文件被 `.gitignore:46` 忽略，不是 git 跟踪文件；其 SHA-256 被 R387 prereg 绑定（`data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r387_preregistration.json` 的 `input_sha256.membership`），但不是 R526。
- 全量搜索 `data/research/*membership*/*.parquet` 后，R387 是本地最新的日度成员文件；没有超过 2026-11-20 的文件。

### 1.4 R526 是生成器还是冻结器

R526 不是日度成员生成器，而是一次性冻结包：

- `scripts/research_r526_unified_pit_input_bundle.py::main()` 在 bundle 不存在时用 `shutil.copy2` 从 prereg 的 inputs 复制，若已存在只检查完整性：L25-40。
- 若 manifest/result 或 sidecar 已存在，直接拒绝：L25-28。
- 冻结后只写一次 manifest/result 及 sidecar：L89-113。
- prereg 的 `inputs.membership` 是 `data/research/r381_membership/daily_snapshots.parquet`；R526 当前成员文件与 R381 的 SHA-256 都是 `3c7bee9c...`，说明只是复制冻结。
- R526 窗口在冻结时已显式限定到 `2022-05-05..2026-11-05`：`scripts/research_r526_unified_pit_input_bundle.py:49-52`；manifest 记录 1093 个交易日、每日 300：`data/factor_research/research/r526_unified_pit_bundle_manifest_2026-11-23.md:6-14`。
- 测试还强制 bundle 为 1093 日、每日 300：`backend/tests/test_r526_unified_pit_input_bundle.py:40-50`。
- 因此 R526 没有增量重生成模式；任何新窗口只能新 bundle/新文件，不能原地追加。

R526 也被 git 明确跟踪：`.gitignore:79-87` 的解释与 `!` 例外；`git ls-files` 确认 `daily_snapshots.parquet` 被跟踪。

### 1.5 能否给 R578 提供 11-06 之后的日度成员

结论分三层：

1. **对 R578 原冻结窗口：不需要扩展。** R526 已经覆盖到 11-05；R578 的 `END` 也是 11-05：`scripts/research_r578_macro_gated_portfolio.py:77-82`。此时说“面板到 11-05 后 0 行”是事实，但不是 R578 原窗口缺少行，而是原窗口按定义结束。
2. **11-06..11-20：本地有真实日度观测，但没有 R578 绑定。** `data/research/r387_membership/daily_snapshots.parquet` 覆盖这 11 个交易日；R387 runner 校验每天 300 行，且 R387 报告已用它跑了自身 A/B/C 策略。它没有写入 R526；R578 的输入哈希只接受 R526（`_input_paths()` L344-358，`_verify_binding()` L419-434）。
3. **11-23..12-02：没有当前可执行的日度来源。** `current_members.json` 只有 12-03 单快照；R387 止于 11-20；AkShare 的 `index_stock_cons_csindex(symbol)` 只返回最新成分，不支持日期；CSIndex 带日期历史 URL 在本仓库既有治理记录中为 404（`docs/superpowers/specs/2026-11-30-platform-governance-status.md:150`）。R381 的按日查询路径依赖未声明的 BaoStock。

因此：

- 若要求“不改冻结文件、不新增外部数据源”且要把 R526 扩到 11-06 之后：**没有完整路径**。
- 可新增一个非 R526 的日度文件，用 R387 的 11-06..11-20 观测，并对 11-23..12-02 只能另找历史源或标明为 reconstruction proxy；这需要新文件、新 loader、新研究版本，不是当前 R578。
- 仅把 11-05 名单复制到 11-06..12-02 会违反 R381 已明确测试的“不得把最后一个快照越过其日期携带”约束：`backend/tests/test_r381_pit_data_audit.py:32-48`。

文件级最小新增需求（仅描述，不写代码）：

- 新成员文件：例如 `data/research/<new_round>_membership/daily_snapshots.parquet`，schema 保持 `query_date/update_date/symbol/name`；不得覆盖 R526。
- 新日期范围的 loader：新的 R578-vNext runner 或该文件独立的 loader；现有 `r530.load_pit_membership()` 固定 R526，不能配置路径。
- 新 preregistration、manifest 与 sidecar：因为 R578 的 runner/input 哈希已冻结；同一 R578 不能合法换输入。
- 若要覆盖 11-23..12-02：必须再加一个真实历史来源或新增从当前日起的 append-only 记录器；当前 `current.py` 没有这个记录器。

## 2. Q2 宏观字段

### 2.1 Polars 实测：最后非空日

使用 `backend/.venv/bin/python` + Polars，扫描 `data/ext_data/alt_hs300_v3_2026_12_02/timeseries/**/*.parquet`，按 hive `date` 分区聚合字段的非空日期。结果：

| 字段（裸名） | 最后非空日 | 该字段非空日期数 / 总日期数 |
| --- | --- | ---: |
| `ah_premium_chg_1m` | 2026-10-16 | 2042 / 2163 |
| `ah_premium_z` | 2026-10-16 | 1829 / 2163 |
| `hs300_turnover_z` | 2026-10-16 | 1887 / 2163 |
| `margin_safety_z` | 2026-10-16 | 2082 / 2163 |
| `nh_nl_diff_20d` | 2026-10-16 | 2060 / 2163 |
| `nh_nl_diff_z` | 2026-10-16 | 1887 / 2163 |
| `shibor_tightness_z` | 2026-10-16 | 2082 / 2163 |

整体分区日期为 `2018-01-02..2026-12-02`，共 2163 个日期；七个字段都停在 `2026-10-16`。这与背景事实完全一致，不再重复跑 research runner。

### 2.2 每个字段的计算函数、证据文件与上游来源

| 字段 | build 函数与行号 | 中间证据（冻结月度扫描） | 上游原始来源 |
| --- | --- | --- | --- |
| `ah_premium_z`、`ah_premium_chg_1m` | `_ah_premium_daily()`：`scripts/build_alt_factor_data.py:1462-1487` | `data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r194_ah_premium_scan.json:3-9, 170-...`，最后月记录 `2026-08-31`（同文件 L1283） | 证据 metadata 写的是 `Tencent stock_zh_ah_daily + BOC HKD/CNY + local enriched A close`；当前 `scripts/fetch_r194_ah.py:28` 使用 AkShare `stock_zh_ah_daily`，`scripts/probe_r194_ah.py:30,47` 也使用 AkShare AH spot/daily。 |
| `margin_safety_z` | `_margin_safety_daily()`：`scripts/build_alt_factor_data.py:1526-1550` | `.../r196_margin_safety_scan.json:3-8, 165-...`，最后月记录 `2026-08-31`（同文件 L1177） | `stock_margin_account_info via AkShare (R178 cache)`：证据 L5；当前 probe 只声明读 `data/research/r178_margin_account/margin_account.parquet`：`scripts/probe_r196_margin_safety.py:15,19-23`。 |
| `nh_nl_diff_z`、`nh_nl_diff_20d` | `_breadth_daily()`：`scripts/build_alt_factor_data.py:1553-1577` | `.../r197_breadth_scan.json:3-8, 165-...`，最后月记录 `2026-08-31`（同文件 L1177） | `kline_daily_enriched + r157/r78 PIT membership`：证据 L5；当前 probe 的高/低点与 20 日均值公式见 `scripts/probe_r197_breadth.py:19-78`。 |
| `shibor_tightness_z` | `_shibor_tightness_daily()`：`scripts/build_alt_factor_data.py:1580-1603` | `.../r198_shibor_scan.json:3-8, 165-...`，最后月记录 `2026-08-31`（同文件 L1177） | `data/research/macro/shibor.parquet (AkShare shibor)`：证据 L5；当前 probe 同样读取该缓存：`scripts/probe_r198_shibor.py:15-26`。 |
| `hs300_turnover_z` | `_turnover_level_daily()`：`scripts/build_alt_factor_data.py:1633-1657` | `.../r201_turnover_scan.json:3-8, 165-...`，最后月记录 `2026-08-31`（同文件 L1177） | `kline_daily_enriched turnover_rate + r157/r78 PIT membership`：证据 L5；公式和当日聚合见 `scripts/probe_r201_turnover.py:19-69`。 |

五个 build 函数都把月记录日期 `+1 day` 作为 `effective_date`，再以 `age` 在 `0..45` 自然日内才保留值。例如 AH 分支在 `scripts/build_alt_factor_data.py:1479-1487`；margin 在 L1543-1550；breadth 在 L1569-1577；shibor 在 L1596-1603；turnover 在 L1649-1657。

算术链因此是：

`扫描最后月记录 2026-08-31` → `effective_date 2026-09-01` → `45 个自然日` → `最后可用日 2026-10-16`。

R578 的宏观状态还先做一个交易日 shift：`scripts/research_r576_macro_conditional_ic.py::state_frame()` 在 L284-317 执行 `shift(1)`。因此七个宏观字段对 R578 的 gate 影响不是从 10-16 起算，而是从随后一次交易日开始；在 R578 的 `10-20..11-05` 区间，七个字段都是 null state。

### 2.3 上游停更还是本地没重跑

结论：**不能把 7 个字段的停更归因于上游全面停披露；现有证据更像“月度扫描冻结 + 原始缓存被删/未刷新”。**

证据：

- 五份 scan evidence 的 `generated_at` 都是 `2026-10-19`，但 `data.end` 都是 `2026-08-31`；例如 `r194_ah_premium_scan.json:3-9`、`r196_margin_safety_scan.json:3-8`、`r197_breadth_scan.json:3-8`、`r198_shibor_scan.json:3-8`、`r201_turnover_scan.json:3-8`。这是“扫描窗口设计为 8-31”，不是上游在 8-31 集体断供。
- `r196_margin_safety_probe.json:3-7, 24-44` 记录 2026-10-19 生成时 R178 原始序列已到 2026-10-16，说明当时来源并未断供。当前 `data/research/r178_margin_account/` 不存在，属于本地原始缓存缺失。
- `r198_shibor_probe.json:3-7` 记录 2026-10-19 时 SHIBOR 原始缓存已到 2026-10-19；现在 `data/research/macro/shibor.parquet` 的实测最大日期是 2026-11-13，行 2405。说明 SHIBOR 源仍在更新，至少不是“停在上游 8-31”。
- `data/kline_daily_enriched` 当前已到 2026-12-02（背景给定的 19 个新分区），为 breadth/turnover 提供了 11-05 之前的本地价量数据。
- `data/research/r387_membership/daily_snapshots.parquet` 已到 11-20，为 11-05 前及 11-06..11-20 提供日度成员观测；R526 到 11-05，足以重建 Sept 月末扫描到 11-05。
- 当前 `scripts/build_alt_factor_data.py` 的五个函数只读取 `monthly_records` JSON；重跑 `build_alt_factor_data_versioned.py` 本身不会重新计算这五个扫描。它仍是“旧 evidence 的广播器”，不是恢复器。
- `scripts/rebuild_macro_caches.py:23-31` 对已存在非空缓存直接 `continue`，不会刷新旧文件；即使重跑，也不会更新现有 `shibor.parquet`。
- `scripts/build_alt_factor_data.py::_write_partitions()` 在写同一 config id 前执行 `shutil.rmtree(out_root)`：L3203-3215；`build_alt_factor_data_versioned.py:29-40` 把 `CONFIG_ID` 直接映射到输出。对 `alt_hs300_v3_2026_12_02` 原地重跑会删除并改写当前冻结扩展树，违反不可改写规则，也会使 R578 的 `extension_timeseries` hash 失配（R578 `_verify_binding()` L431-434）。

分组恢复可行性：

| 字段组 | 到 11-05 所需月记录 | 当前本地可用性 | 判断 |
| --- | --- | --- | --- |
| `shibor_tightness_z` | 2026-09-30 月末即可覆盖到 11-15 | `shibor.parquet` 到 11-13；需新的 scan 版本 | 可由本地数据恢复，需新 runner |
| `nh_nl_diff_z`、`nh_nl_diff_20d` | 2026-09-30 月末 | K 线到 12-02，R526/R387 成员可用；当前 probe 仍读 r78/r157 | 可由本地数据恢复，需新 runner/成员路径 |
| `hs300_turnover_z` | 2026-09-30 月末 | K 线到 12-02，成员可用；当前 probe 仍读 r78/r157 | 可由本地数据恢复，需新 runner/成员路径 |
| `ah_premium_z`、`ah_premium_chg_1m` | 2026-09-30 月末 | `data/research/r194_ah` 不存在；只有冻结扫描 | 无法仅靠现有本地缓存恢复；需 AkShare 重采或其它新数据 |
| `margin_safety_z` | 2026-09-30 月末 | `data/research/r178_margin_account/margin_account.parquet` 不存在；当前 probe 只能读它 | 无法仅靠现有本地缓存恢复；需 AkShare 重采并新增代码 |

注意：AkShare 1.19.1 已是 `backend/pyproject.toml:22` 的现有依赖，且安装态暴露 `stock_zh_ah_daily`、`stock_zh_ah_spot_em`、`currency_boc_safe`、`stock_margin_account_info`；所以“重采”不是新包依赖，但它仍是新外部数据获取。当前仓库没有读取/拉取 `stock_margin_account_info` 的脚本，`r194_ah` 的 fetch 脚本虽在（`scripts/fetch_r194_ah.py`）但其 `pairs.json` 与 `h_history.parquet` 缓存不存在，必须先网络重建。

### 2.4 northbound 是否相关

不相关，且不是这 7 个字段的原因：

- `northbound_net_buy_20d` 是独立字段和独立生成函数：`scripts/build_alt_factor_data.py:88, 1127-1153` 读取 `data/research/macro/northbound.parquet`，计算 20 日滚动净买入并做 30 天新鲜度截断。
- R578 的 18 个宏观确认变量不含 `northbound_net_buy_20d`：R577A 结果 `metrics.confirmed_finalists` 的 macro ids 为 18 个，R578 通过 `load_confirmed_pairs()` 使用它们：`scripts/research_r578_macro_gated_portfolio.py:179-192`；`backend/tests/test_r578_macro_gated_portfolio.py:39-44` 断言 18 个 macro。
- `docs/superpowers/specs/2026-11-30-platform-governance-status.md:151` 明确记录北向净买额源自 2024-08-16 起为空，属于独立退役源；它不能解释 2026-10-16 的 7 字段截止。

### 2.5 额外 P0：null 语义与冻结声明冲突

R578 的设计声明：

- `scripts/research_r578_macro_gated_portfolio.py:269-277` 写的是“null state is not a vote”和“factor support = active confirmed votes / non-null confirmed votes”。
- 结果文件也重复这两个声明：`data/factor_research/research/r578_macro_gated_portfolio_result.json:642, 649`。

实际构建：

- `build_score_panel()` 在 L515-529 对每个 pair 只产生 `1.0 / 0.0 / None`，随后调用 `vote.fill_null(0.0)` 并除以 `len(factor_pairs)`；没有排除 null pair，也没有使用 `support_fraction()`。
- 结果就是 null state 被当作不支持票，而不是“不是一票”。
- `support_fraction()` 本身反而正确忽略 None（L199-215），测试也只测 helper（`backend/tests/test_r578_macro_gated_portfolio.py:58-80`），没有测 `build_score_panel()` 的内联实现。
- 因 7 个字段在 10-20..11-05 为 null，13 个受影响因子中 11 个的支持率会被机械压低；这解释了 docs 中 recent 活跃因子数降到 2–3 的现象（`docs/research-history-and-next-steps.md:79-89`），但它是代码性与数据性叠加，不应只归为“数据没更新”。

这是当前 R578 不能靠“把 null 当前向填充”或“补一列”解决的原因：null 语义必须在新版本中按声明执行，或明确改写声明；不能原地改 R578 并保留原结果声称。

## 3. Q3 现有真实选项

### 3.1 仅用 19 个新 K 线分区做披露式诊断

**不能承载 R578，现有代码路径也没有。**

- `data/kline_daily_enriched` 的新分区在 `_load_price_panel()` 中先被 `date <= END=2026-11-05` 截掉：`scripts/research_r547_incremental_factor_screen.py:65, 249-253`。
- 即使去掉这个截断，R547 仍会用 `inner` join 把价格限制在成员文件的日期上：同文件 L283-285。
- R578 的 `build_score_panel()` 只从 `candidate_panel.select("symbol", "date")` 起算：`scripts/research_r578_macro_gated_portfolio.py:474-478`；后续宏观 join 也是 left join 到这组日期，晚于 11-05 的价格行不会补出来。
- R578 结果自身的 coverage 已记录 `date_max=2026-11-05`、`rows=338017`：`data/factor_research/research/r578_macro_gated_portfolio_result.json:513-521`。
- 所以 19 个新 K 线可以支持一个纯市场级描述（如果另写新脚本），但不能自动变成 R578 的因子/宏观前向诊断；用 11-05 名单去覆盖 11-06 之后还会违反 R381 的“不得携带最后快照”测试：`backend/tests/test_r381_pit_data_audit.py:32-48`。

可做的只有“新的、显式标记为 reconstruction_proxy 的诊断脚本”，并且不能称为 R578 的正式前向证据。当前仓库没有这种 R578 诊断 runner；写入它属于新增研究资产，不是现有机制。

### 3.2 guardian

真实入口与前置条件：

- 运行时：`backend/app/backtest/guardian_runtime.py::run_guardian_runtime()` L94-183；它从 `GuardianStore(data_dir)` 读 profile（L119），过滤 retired（L130-137），逐个 `_check_one()`。
- `_check_one()` 先 `strategy_engine.get(strategy_id)`（L349-355）；取不到就直接 `strategy_unavailable`。
- baseline 必须有 `data_as_of` 与 `metrics.score`（L357-410）；只有 `trailing_reference` 且分数为空时才触发一次尾随标定（L377-397）。
- 新数据窗口受 `MIN_NEW_TRADING_DAYS=30` 约束（`backend/app/backtest/guardian.py:23-24`，`_check_one()` L412-426）；当前只有 19 个新分区，连窗口门槛也没到。
- profile 目录固定为 `data/user_data/strategy_guardian`：`backend/app/services/guardian_store.py:98-102`；本工作区该目录不存在（实测 `test -d` 返回非零）。首次创建 profile 的真实 API 是 `POST /api/backtest/guardian/{strategy_id}/adopt`：`backend/app/api/guardian.py:138-179`，仍需 `engine.get(strategy_id)`（L148-154）并绑定 latest enriched date（L155-172）。

对 R578：R578 不是 `backend/app/strategy` 可加载的策略；其评分在 runner 的 `build_score_panel()` 内，相关事实也记录在 `docs/superpowers/specs/2026-11-30-platform-governance-status.md:156`。所以 guardian 目前连 `strategy_engine.get()` 都拿不到 R578；没有 profile/base，结果只能是 0 checked 或 `strategy_unavailable`，不是前向验证。

### 3.3 paper / paper_execution

真实入口与前置条件：

- 核心模拟账户由 `backend/app/strategy/paper.py` 管理；`create_account()` L159-192、`create_order()` L368、`settle_day()` L950 都是真实账务函数。
- `backend/app/custom/paper_execution/routes.py` 注册 `/api/custom/paper-execution` 的 `/bindings`、`/preview`、`/binding`、`/enabled`（L108-155）；`ExecutionService.bind()` 需要账户 active、无持仓、无待成交委托、无其它来源订单、资金与快照一致（`backend/app/custom/paper_execution/service.py:120-182`）。
- `make_snapshot()` 必须有 strategy id 且通过 `engine.get(sid)`（`backend/app/custom/paper_execution/snapshot.py:119-139`）；它明确拒绝 `research_only`、`composite`、`minute_filter`（L133-139），也拒绝 `regime_filter`/分钟成交等（L150-155）。
- worker 只有在当天日线已更新、收盘快照 final sync 成功时才执行（`service.py:246-304`）；否则只等待，不重放历史。
- 当前 `data/paper` 不存在，`data/user_data/extensions/paper_execution` 只有 runner.sqlite，没有账户/绑定 JSON。

对 R578：R578 是 research runner，不是 strategy id；即使强行转成策略，现有 `FactorRankResearchMatrixStrategy` 最多 8 因子且评分语义与 R578 的 13 因子/动态 active set 不等价（`backend/app/strategy/research/factor_rank_research.py:64, 136-166, 244-245`）。同时 paper README 明确当前不支持市场环境过滤（`backend/app/custom/paper_execution/README.md:21-23`）。所以 paper 不能承载 R578；最多可承载另一条真实注册策略（不是 R578）。

### 3.4 已有 R387 forward shadow

- `run_r387_forward_shadow_confirmation.py` 是专用 runner：策略固定为 `ai_hs300_macro_gate_quality`、`r371_industry_fade_5d_quality_h20_sl20`、`ai_hs300_quality_momentum_broad_h60`，窗口固定 `2026-11-06..11-20`，共 11 个新交易日：L46-73。
- 它先验证输入哈希（L337-420），再用 project backtest chain 计算，输出只报告新窗口：L484-608, 824-876；结论明确为 `shadow_observation_complete_no_decision`，没有统计决策。
- 输出存在时拒绝覆盖：L120-123；当前 R387 结果文件已存在。
- 它使用的是 R387 自己的 `data/research/r387_membership/daily_snapshots.parquet` 和 `data/research/r387_pit_ext/...`：L39-41，不是 R526/R578 输入。

因此 R387 是一个真实的“前向披露式观测”先例，但仅适用于已冻结的 A/B/C 策略和 11 个交易日；没有 R578 的 13 因子/宏观 pair 实现，也没有扩展到 11-23 之后。它不能把 R578 载入。

### 3.5 R578 现在真正剩下的选项

按现有代码/数据，可支持的程度排序：

1. **保留 R578 为 `admitted_for_research` 的冻结历史证据**，只做限制披露，不声称独立 OOS、不生成订单/纸面目标。现有结果与 output policy 就是这么记录的：`data/factor_research/research/r578_macro_gated_portfolio_result.md:3-9, 55-63`；`docs/research-history-and-next-steps.md:144-159` 也明确 P0 未完成前不能把它说成前向证据。
2. **启动新的 R578-vNext 数据准备**：新增扫描版本、新的 v4 extension dataset、新的成员文件、新 prereg/runner。不是原地修复 R578；需要新的研究 ID 和新的不可覆盖输出。当前 repo 没有这条路径的 runner，只有部分原料。
3. **如果允许换目标，改用 R558 cash-safety 的真实策略入口做前向研究**。它与 R578 不共享 7 个停更字段，也不依赖 R526 日度成员；现有 `ai_hs300_cash_safety_v14` 可加载，但仍是 research-only，validation 有负超额，不能称 alpha。依据：`docs/research-history-and-next-steps.md:161-180`；策略文件 `data/strategies/ai/ai_hs300_cash_safety_v14.py` 与 `backend/app/backtest/strategy.py:893-915` 的当前名单机制。这个选项验证的是 R558，不是 R578。
4. **仅做新的静态 universe 诊断**：可以另写 `diagnostic_simulation`/`derived_analysis_only` runner，使用 11-05/11-20/12-03 已观测成员和 19 个新 K 线，明确承认 stale-forward/当期成分幸存者偏差；但这不是现有 R578 代码，也不是严格日度 PIT，不得标为 R578 正式前向证据。

## 4. 结论与建议

- **原 R578 窗口的成员前提：可行且已满足；不需扩展。**
- **把 R578 原样扩展到 11-05 之后：不可行。** R547 的 END、R526 的 11-05 截止和 R578 的冻结输入 hash 是三重锁定；R387 只能提供 11-06..11-20 的局部真实日度名单。
- **7 字段完整恢复到 11-05：部分可行。** 4/7（breadth×2、turnover、shibor）可用本地 K 线与成员重建到 9 月末/11-05；3/7（AH×2、margin safety）缺少当前原始缓存，必须用现有 AkShare 依赖重新采集并新增扫描代码/文件。
- **若“不引入新外部依赖”指连新数据采集也不能做：完整 P0 不可行。** 若只禁止新增包，AkShare 已存在，但 membership 11-23..12-02 仍没有当前可用的历史来源；R381 的 BaoStock 路径是未声明依赖。
- **不得用当前 `current_members.json` 冒充日度历史**：它只有 `as_of=2026-12-03` 的单快照，写入函数每次覆盖；R381 已有禁止把最后快照越过其日期的测试。
- **额外阻塞**：即使把七个字段补齐，R578 `build_score_panel()` 的 null 计票实现仍与 prereg 声明不一致；任何新前向版本都要先明确采用正确的 non-null 计票语义，否则结果不可解释。

## 5. 实际执行的只读核验

- 读取：`AGENTS.md`、`CONTRIBUTING.md`（完整）、`docs/research-standard.md`（完整）。
- 代码搜索：`backend/app`、`scripts`、R526/R381/R387 证据 runner。
- Polars：读取 `data/ext_data/alt_hs300_v3_2026_12_02/timeseries/**/*.parquet`，按 `date` 分区聚合七字段 `is_not_null().any()`；输出见 §2.1。
- 数据核验：R526 与 R381 membership SHA-256 相同；R526 的 1414 个 query_date、截至 11-05；R387 的 1425 个 query_date、截至 11-20；current_members 为 12-03 单快照。
- 未执行：任何 research runner、回测、数据构建、网络重采或数据写入；未修改仓库文件。

报告文件：`/tmp/sdd-reports/2026-12-04/p0_data_prerequisite_report.md`
