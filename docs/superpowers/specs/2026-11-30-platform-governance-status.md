# 研究平台治理现状（2026-12-03）

> 状态：2026-12-03 研究平台治理基线。
> 边界：本文只记录当前可复现事实，不产生新收益结论，不启用任何策略或因子版本。
> 本轮更新：R575–R577A、超额门禁 defensive profile 与 R558 参数冻结，详见 §3.1。

## 1. 结论摘要

- 因子目录已重建为 258 个因子，来源完整；公共扩展因子命名空间不再混入版本化内部数据集。
- `alt_hs300` 扩展表审计从 109 个因子得到 108 个 `pass`、1 个 `unknown`；唯一未知项是已停止披露的北向净买额。
- 竞价扫描已完成首次真实采集：2026-12-03 09:25 写入 19 行；5 个数值字段已纳入显式 taxonomy，但当前只有 1/40 个有效审计日，P6 仍按 `audit_failed` 阻断，不能晋升。
- P6 自动准入当前为 191 个 `scan_ready`、191 个 `portfolio_ready`、0 个未分类、5 个阻断任务；阻断任务全部是竞价扫描数值字段。
- 数据清单 v7 已刷新至 2026-12-03，纳入 `alt_hs300_v3_2026_12_02`、当前 HS300 名单快照、首次竞价扫描配置与分区，以及研究实际使用的 THS 行业快照；当前仍是 0 个严格 PIT 资产，10 个重建代理、7 个声明级资产。
- 试验注册表已建立 `2026-11-30` epoch：历史结果保持探索性，当前 FDR 只覆盖该 epoch 之后登记并关闭的 family。
- stable7 五日最小复跑结论为 `rejected`：raw、size-neutral 和增量验证 IC 均为负，增量 q 值 0.2481，未进入正式组合。
- 超额收益门禁已落地：`backend/app/research/gate_policy_excess.py`（`excess-v1`，策略 SHA-256 `9db2aa54...`），并增加 `capture_profile="defensive"`；R555B/R557C/R558 在核心+防御口径下通过，但三者 validation 超额均为负，只能作为 conditional/regime 候选。
- R575（未测扩展因子增量筛选）为 `rejected`：33 个股票级因子完成筛选、42 个市场级因子转入 R576、5 个竞价因子等待 40 日审计窗；0 个 finalist。
- R576（宏观条件 IC）为 `admitted_for_research`：13 个候选因子 × 27 个宏观状态共 351 对，116 对通过 pair+macro 双重 FDR；R577 块置换双重门禁为 `rejected`（0 confirmed），R577A pair-level 修订确认 73/116，结论 `admitted_for_research`，只允许进入组合构建，不是独立 OOS。
- 试验注册表当前 144 条 trial 记录、4 个已关闭 family；R576/R577A 只用于研究筛选，所有结果仍 `active_version=null`。
- 两个既有因子集仍为 `watch`，`active_version=null`；无订单、无纸面目标、无杠杆、无生产启用。

## 2. 当前不可变指针

| 项目 | 当前值 |
| --- | --- |
| Catalog snapshot | `sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83` |
| `alt_hs300` 扩展表审计 | `sha256:fc77718e35b2bc630104d287bc02b9884a5aa0d5cca8984c8752c163fab55fc8` |
| `ext_auction_scan` 扩展表审计 | `sha256:087ef2b360dd23523ac8415b2f124c37e860ac18df252037f93e09e501b9c8dd` |
| P6 自动准入 | `sha256:ba1046f6b3b56f1f4a123584e377d5b86a5ee55d25fedca5eef34101495ee77e` |
| 因子库清单 v2 | `data/factor_research/catalog/library_manifest_2026-12-03_v2.json`；258 因子、118 有研究证据、11 增量通过 |
| 数据清单 v7 | `data/factor_research/research/research_data_manifest_2026-12-03_v7.json`；文件 SHA-256 `96ecfc55041eefc25951348e65d463fbc5df972fed1ece37154656fb5c951c56`；资产聚合 `02c71e141d8e44947aba99a5009bb222371c2d1aba279dd84e428855782cf82e` |
| 历史正式结果 manifest amendment | `data/factor_research/research/legacy_formal_manifest_binding_amendment_2026-12-03.json`；19 条；SHA-256 `f5e3dbe6c2fea958482e5bc701b25ad19f29cb6fbfd46c3a82fdbe6c467637ff` |
| 北向不可用 negative knowledge | `data/factor_research/research/northbound_source_retirement_2026-12-03.json`；SHA-256 `3b678fd3c3168899a4310a458a4ff10c18871d279b79d700efa2cbddbe6ce8f9` |
| 严格 PIT 源可用性探针 | `data/factor_research/research/pit_source_availability_probe_2026-12-03.json`；SHA-256 `4bee514ef72d29de535b1c6c4a68374a921046edc4d738d15a198b4219e794d3` |
| 试验注册表 epoch | `2026-11-30` |
| 合同审计 | `data/factor_research/research/research_contract_audit_2026-11-24.json`：0 errors，211 grandfathered，55 contract-valid，2 failed attempts，4 closed trial families |
| 超额收益门禁 | `backend/app/research/gate_policy_excess.py`；`excess-v1`；策略 SHA-256 `9db2aa54d6245b46ea13b4fc9c15abc0f31ed997967c0eb6bbd21daf5313a7cf`；支持 `symmetric` / `defensive` capture profile |
| R575 结果 | `data/factor_research/research/r575_untapped_incremental_screen_result.json`；rejected；33 evaluated / 42 market-level deferred / 5 auction deferred；0 finalists |
| R576 结果 | `data/factor_research/research/r576_macro_conditional_ic_result.json`；admitted_for_research；116/351 finalists |
| R577 结果 | `data/factor_research/research/r577_macro_conditional_confirmation_result.json`；rejected；0 confirmed under dual gate |
| R577A 修订 | `data/factor_research/research/r577a_pair_level_gate_amendment_result.json`；admitted_for_research；73/116 pair-level confirmed；引用 R577 冻结 p 值 |
| 超额门禁设计 | `docs/superpowers/specs/2026-12-03-relative-return-gate-and-research-continuation-design.md` |
| 本轮实施计划 | `docs/superpowers/plans/2026-12-03-relative-return-gate-and-research-continuation.md` |

数据清单 v1 的日期错误通过 `research_data_manifest_v1_date_amendment_2026-11-30.json` 记录；v2→v3、v3→v4、v4→v5 均通过 amendment 记录，v7 是当前指针。旧文件字节均未改写。

## 3. 因子目录与准入

当前 catalog 共 258 个因子：

| 来源 | 数量 |
| --- | ---: |
| builtin | 100 |
| extension | 114 |
| custom | 26 |
| composite | 18 |

PIT 证据分布：`verified=34`、`declared=86`、`unknown=42`、`not_applicable=96`；未来数据状态为 `clear=198`、`unknown=60`。P7 最新财务审计通过 34 个财务因子，但行业历史与成员历史仍没有可证明的发布时间，只能作为重建代理。

P6 当前 191 个因子同时达到扫描与组合准入；剩余阻断任务只有 5 个竞价扫描因子：`auction_price`、`auction_vol_ratio`、`auction_volume`、`open_gap_pct`、`prev_close`。它们已经有 2026-12-03 首日数据，审计状态为 `audit_failed`，原因是 `valid_cross_sections_below_recent_minimum` 与 `event_valid_dates_below_minimum`，不是缺表或伪造空成功。北向字段因分类 blocked 单独保留，不计入自动任务。

扩展表唯一剩余的 unknown 字段是北向净买额：源数据从 2024-08 起净买额字段为空。CPI/PMI/PPI 已通过替代 AkShare 序列刷新；主线条目已改用 T-1 生效并增加“每日仅 1 只龙头”的单标的横截面审计规则。LHB、分析师、质押、大宗交易、内部人、融资融券和宏观价格字段均已通过重新审计。

### 3.1 本轮新增研究（R575–R577A）

- **R575（statistical_screen，rejected）**：对 80 个从未做过增量检验的扩展因子做分类——33 个股票级因子进入增量 IC 筛选，42 个市场级因子转入 R576，5 个竞价字段等待 40 个有效审计日。33 个受检因子无一通过冻结的增量/FDR 门禁；高 raw IC 的 `idio_vol_60d_low`、`idio_vol_20d_low`、`cs_spread_60d` 与 stable7 相关性 0.64–0.79，未提供独立增量。`holder_net_buy_count_90d` 与 `holder_net_buy_ratio_90d` 显著反增量（q=0.0021/0.0202），记为负知识；11 个候选因覆盖率不足列为数据缺口。结果只代表这 33 个候选在该样本上的统计结论，不是“因子库已无新因子”。
- **R576（statistical_screen，admitted_for_research）**：13 个候选因子 × 27 个宏观/市场状态因子共 351 对；116 对通过 pair 级与 macro 级双重 BH-FDR（q≤0.20）。最强交互包括 `ah_premium_chg_1m × dividend_yield`（IC diff +0.102）、`ah_premium_chg_1m × idio_vol_60d_low`（+0.095）、`shibor_tightness_z × dividend_yield`（+0.064）。R576 的独立置换检验在序列相关下偏反保守，因此只作为筛选证据。
- **R577（statistical_screen，rejected）**：对 R576 的 116 对使用 block permutation（block=5，1000 次）复核；pair+macro 双重门禁下 0 个 confirmed，保留为保守负知识。
- **R577A（derived_analysis_only，admitted_for_research）**：读取 R577 冻结 p 值、不重算；以 pair-level BH 为主门禁、macro-level FDR 仅诊断，确认 73/116。该修订是对同一数据的派生分析，不是独立 OOS；只允许进入组合构建，仍需前向验证。
- **R558 参数冻结**：本地运行态 `data/user_data/strategy_overrides/ai_hs300_cash_safety_v14.json` 已写入 R558 选中参数 `entry_score=80`、`top_rank=30`、`max_industry_positions=2`；策略仍为 `research_only=true`，未激活、未生成订单或纸面目标。该文件属于 `data/` 运行时资产，按仓库规则不入库。

## 4. 数据清单与版本化扩展表

数据清单 v7 覆盖 17 个资产：

| PIT 等级 | 数量 |
| --- | ---: |
| `reconstruction_proxy` | 10 |
| `declared` | 7 |
| `strict_pit` | 0 |

当前 HS300 名称快照为 `as_of=2026-12-02`、`count=300`；v3 manifest 记录该快照的 query/effective/available 日期。历史 r526 成员和行业仍标记为重建代理，v1/v2 均未改写。

`alt_hs300_v3_2026_12_02` 为当前内部研究数据集，包含 109 个字段、2,163 个分区，最后分区为 `date=2026-12-02`；v2 保留为历史快照。`.research_internal` 标记使其不出现在公共 `load_all()` 的扩展因子命名空间中，但显式 `get()` 仍可供研究加载器使用。公共扩展配置只有 `alt_hs300`、`ext_auction_scan`、`ext_gn_ths`、`ext_hy_ths`。

v6 额外登记 `ext_auction_scan_config` 与 `ext_auction_scan_timeseries`，均为 `declared`：它们是项目在 09:25 采集的过滤事件表，不是供应商历史版本，也没有可用发布时间，因此不能标为严格 PIT。v7 再纳入 `ext_hy_ths_industry_snapshot`（`reconstruction_proxy`）和其 config（`declared`）；前者是 2026-10-16 的当前行业快照，仅用于行业敏感性/当前分类，不能当作历史 PIT。竞价首日目录哈希已进入清单，后续新增分区会改变目录哈希并触发重新审计。

## 5. 审计新鲜度

P6 自动化现在同时校验：

- 扩展配置 `config_sha256`；
- 审计记录的 `timeseries_path` 与当前共享研究加载器选择的数据路径；
- 实时 `partition_count` 与 `last_partition`；
- 任一不一致 → `audit_stale`；缺少数据集状态 → `audit_unverifiable`。
- P6 按扩展表 `config_id` 分别选择最新审计；不同扩展表可以并存，不再由最后一份审计覆盖其他 config 的上下文。

因此“配置未变、v2 数据却新增/删除分区”不会再被误判为审计有效。该检查在 `load_audit()` 读取审计时生成实时数据集状态，测试覆盖了分区新增导致 stale 的场景。`audit_stale` 现在也会生成 blocked 的 `factor_audit` 任务，不会被静默遗漏。

扩展表默认审计路径统一记录为 `ext_data/<config_id>/timeseries`；本次修复了竞价表首次审计只记录 `<config_id>/timeseries`、导致 P6 误判 `partition_count=0` 的问题。

## 6. 试验注册与 FDR

`TrialRegistry` 已增加不可变 `registry.json`（含 sidecar）：

- `registry_epoch=2026-11-30`；
- 当前 scope 包含 `stable7_minimum_5d_rerun`、`stable7_minimum_5d_rerun_v4` 及所有未来登记试验；
- 政策：2026-11-30 之前发布的历史结果保持探索性，不进入当前 family 的 BH-FDR scope。

当前注册表有 144 条 trial 记录、4 个已关闭 family（`stable7_minimum_5d_rerun`、`stable7_minimum_5d_rerun_v4`、`r576_macro_conditional_ic_v1`、`r577_macro_conditional_confirmation_v1`）。关闭 family 的 q 值与 scope hash 可由合同审计重算。

## 7. stable7 最小复跑

`stable7_minimum_5d_rerun_v4` 的结论为 `rejected`：

| 口径 | validation IC |
| --- | ---: |
| stable7 raw | -0.03085665 |
| stable7 size-neutral | -0.02811667 |
| incremental vs control | -0.01562953 |

增量试验的 NW p 为 0.2481085904，未通过显著性；全局 FDR q 同为 0.2481085904，超过 0.20 门槛。训练期正 IC 和 recent 正 IC 不能改变验证期失败结论，结果保留为负知识。

## 8. 研究证据总览

当前 `data/factor_research/research/*result*.json` 共 56 个：

| 类型 | 数量 |
| --- | ---: |
| `project_formal` | 19 |
| `statistical_screen` | 31 |
| `synthetic_market_stress` | 3 |
| `derived_analysis_only` | 3 |

结论分布为 `rejected=43`、`watch_only=6`、`diagnostic_only=3`、`admitted_for_research=4`；所有结果的 `active_version` 均为 `null`。本轮新增 R575、R576、R577、R577A 四个结果文件；其中 R576 与 R577A 为 `admitted_for_research`，R575/R577 为 `rejected`。另有 56 个 Markdown 结果和 28 张 PNG 研究图，均按研究资产 sidecar 规范登记。`admitted_for_research` 只表示可继续研究，不等于组合准入或生产启用。

## 9. 证据、集合与安全边界

- 211 个 legacy runner 哈希被冻结在 grandfather manifest；其中 P6 是非结果自动化发布器，hash 随治理改动刷新但不产生研究结论。55 个 runner 满足当前研究合同，0 个合同无效，2 个失败尝试有独立证据。
- R577A 是对 R577 冻结 p 值的派生修订，引用 R577 源结果哈希；它不是独立样本，也不改变 R577 的保守 `rejected` 证据。
- 19 个历史 `project_formal` 结果文件早于 manifest-hash 绑定合同，仍保留原字节；本轮 amendment 已逐个绑定实际 `data/backtest_runs/<run_id>.json` 的 SHA-256，但它们仍不能冒充新合同的 schema v2 正式证据。
- `core_v1` 与 `multi_dimension_v1` 均处于 `watch`，没有 active 版本。
- 所有自动化报告明确 `active_version=null`、`orders_generated=false`；不使用杠杆，不生成订单、纸面目标或生产启用。

## 10. 尚存缺口

1. **严格 PIT 尚未达成**：成员、行业、财务和扩展表均为重建代理或声明级；CSIndex 当前静态样本可用，但带日期历史 URL 返回 404，BaoStock/本地成员、申万行业和财务公告均缺少发布时点或重述版本。没有 `available_at` 的字段不能升级为严格 PIT，详见 `pit_source_availability_probe_2026-12-03.json`。
2. **北向净买额源已退役**：北向净买额源值自 2024-08-16 起为空；实测历史接口、分时接口、资金汇总接口和个股接口均无可替代序列。因子保持 blocked，并记录 negative knowledge，不使用 0 值或前向填充。
3. **竞价扫描样本不足**：`ext_auction_scan` 首日写入 19 行，5 个数值字段已按 `event_sparse` 审计；当前只有 1 个有效日，门槛为 40 个有效日，P6 保持 5 个 blocked。采集器按交易日 09:25 继续积累，禁止回填或伪造历史。
4. **历史正式结果合同版本仍为 v1**：19 个旧 `project_formal` 结果已通过 amendment 绑定实际 manifest SHA-256，但原结果仍是 schema v1，不能追溯升级为新合同结果。
5. **无 active alpha 结论**：stable7 复跑为负知识；R576/R577A 只达到 `admitted_for_research`，R577A 仍是同一数据的派生修订，不是独立 OOS；当前没有 active set、没有组合收益发布、没有策略启用。
6. **多扩展表审计已支持**：P6 按 `config_id` 分别加载最新审计；`alt_hs300` 与未来 `ext_auction_scan` 等审计可以并存。
7. **latest 指针 sidecar 已自动维护**：catalog 发布、P6 latest 发布和 `bind_research_evidence` 均会自动写 sidecar；hygiene 审计仍会 fail-closed 检查。
8. **可选 THS 快照凭据缺失**：`ext_gn_ths`、`ext_hy_ths` 已配置 Fuyao 鉴权但没有 `fuyao_api_key`；因此 `ext_hy_ths` 当前 `part.parquet` 仍是 2026-10-16 的旧快照，已按 `reconstruction_proxy` 纳入 v7 清单，不能当作历史 PIT。可在设置页配置 Key 后重新拉取；否则该行业快照只用于当前分类/敏感性。

### 10.1 扩展表审计缺口明细

以下日期来自 `fc77718e...` 审计的 `metrics.json`；这是当前更新的唯一未知字段。

| 因子 | 最后信息日 | 滞后交易日 | 非空覆盖率 | 原因 |
| --- | --- | ---: | ---: | --- |
| `ext_alt_hs300_northbound_net_buy_20d` | 2024-08-16 | 554 | 0.7439 | latest_value_is_stale；上游净买额字段不再提供 |

### 10.2 竞价扫描首日事实

2026-12-03 09:25 扫描 3,331 只 A 股快照，命中 19 只，写入 `date=2026-12-03` 分区。命中行覆盖 `open_gap_pct`、`auction_vol_ratio`、`auction_price`、`prev_close`、`auction_volume` 五个数值字段，均为 `event_sparse`、`pit_hint=declared`、`future_data_status=clear`，并按单日至少 3 只的稀疏事件门槛审计。

首日审计仍为 `unknown`：有效日期 1/40，低于 `event_min_valid_dates=40`；这是有意的 fail-closed，不应通过降低门槛或复制首日数据来解除。达到门槛后重新运行竞价审计和 P6，届时才允许讨论研究准入。


## 11. 本次验证

- 后端全量（本轮研究改造前的基线）：`uv run --frozen pytest tests -q` → 6844 passed，7 skipped，1 xfailed。
- 本轮新增研究定向回归：R575/R576/R577/R577A + research contract/hygiene/conformance → 429 passed（77.77s）。
- 超额门禁与 defensive profile：`excess-v1` 策略 SHA `9db2aa54...`；R555B/R557C/R558 在核心+防御口径下均通过，但 validation 超额均为负（-16.2% / -24.7% / -21.4%）。
- 合同审计（本轮）：0 errors；211 grandfathered，55 contract-valid，0 contract-invalid，2 failed attempts，4 closed trial families。
- 资产清单 v79：valid=343，keep=547，keep_as_negative_knowledge=13；sidecar 缺失/不匹配修复为 0。
- 增量后端测试：taxonomy、audit、automation、catalog、factor library manifest → 54 passed。
- Research data manifest v7：17 assets，文件 SHA-256 `96ecfc55...`，aggregate `02c71e14...`，verify 通过。
- 历史正式结果 amendment：19/19 结果均可验证 `run_id` 与实际 manifest hash；北向源退役证据已写入 negative knowledge。
- P7 财务 PIT：34/34 因子 verified，research ID 未变化。
- 合同审计：0 errors；211 grandfathered，55 contract-valid，0 contract-invalid，2 failed attempts，4 closed trial families。
- conformance、research asset audit、hygiene：均通过；资产清单 `valid=343`，`keep=547`，`keep_as_negative_knowledge=13`，sidecar 缺失/不匹配修复均为 0。
- 09:25 竞价采集：`last_status=success`，`last_rows=19`，分区 `date=2026-12-03`。
- 前端：`pnpm build` → 通过（仅 Vite 大 chunk 提示，无构建错误）。
- `git diff --check`：通过。

## 12. 复现命令

```bash
cd backend
uv run --frozen pytest tests -q
uv run --frozen pytest tests/test_r575_untapped_incremental_screen.py tests/test_r576_macro_conditional_ic.py tests/test_r577_macro_conditional_confirmation.py tests/test_r577a_pair_level_gate_amendment.py tests/test_relative_gate_reaudit.py -q
uv run --frozen python ../scripts/audit_research_contract.py
uv run --frozen python ../scripts/audit_research_conformance.py
uv run --frozen python ../scripts/audit_research_research_assets.py
uv run --frozen python ../scripts/audit_factor_research.py \
  --ext-data ext_auction_scan --factor-prefix ext_auction_scan \
  --latest-summary /Users/ww/Project/hs300/data/factor_research/audits/latest_ext_auction_scan_summary.json
uv run --frozen python ../scripts/research_factor_automation_p6.py

cd ..
python3 scripts/audit_research_conformance.py   # 如需单独刷新静态分类
python3 scripts/audit_research_research_assets.py
git diff --check
```
