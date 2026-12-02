# 研究平台治理现状（2026-11-30）

> 状态：2026-11-30 研究平台治理基线。
> 边界：本文只记录当前可复现事实，不产生新收益结论，不启用任何策略或因子版本。

## 1. 结论摘要

- 因子目录已重建为 258 个因子，来源完整；公共扩展因子命名空间不再混入版本化内部数据集。
- 扩展表审计从 109 个因子得到 105 个 `pass`、4 个 `unknown`；未知项是真实数据缺口，不是除名候选。
- P6 自动准入当前为 188 个 `scan_ready`、188 个 `portfolio_ready`、0 个未分类、8 个阻断任务。
- 数据清单 v4 已刷新至 2026-12-02，纳入 `alt_hs300_v3_2026_12_02` 和当前 HS300 名单快照；当前仍是 0 个严格 PIT 资产，9 个重建代理、4 个声明级资产。
- 试验注册表已建立 `2026-11-30` epoch：历史结果保持探索性，当前 FDR 只覆盖该 epoch 之后登记并关闭的 family。
- stable7 五日最小复跑结论为 `rejected`：raw、size-neutral 和增量验证 IC 均为负，增量 q 值 0.2481，未进入正式组合。
- 两个既有因子集均为 `watch`，`active_version=null`；无订单、无纸面目标、无杠杆、无生产启用。

## 2. 当前不可变指针

| 项目 | 当前值 |
| --- | --- |
| Catalog snapshot | `sha256:b06d101aa0796bec99459a0f062bb7a95e947972d9103dc0c95920ccc421d034` |
| 扩展表审计 | `sha256:51d67d1bf5f3206db30e43b1e97069438c35da084054591f3a2e8231f5187808` |
| P6 自动准入 | `sha256:d827a6f1f4745692e88020464bb163c28503a996e49b116963333f7165084834` |
| 数据清单 v4 | `data/factor_research/research/research_data_manifest_2026-12-02_v4.json`；文件 SHA-256 `e65ba1e3d063db225652cd935eab4668493aaebcfe0567ded6bc08005b584b0e`；资产聚合 `6fa1ba59ed4cd1656ddb4945359852d76b5293a7562258ee2dd347e892ca0c24` |
| 试验注册表 epoch | `2026-11-30` |
| 合同审计 | `data/factor_research/research/research_contract_audit_2026-11-24.json`：0 errors，211 grandfathered，50 contract-valid，2 failed attempts，2 closed trial families |

数据清单 v1 的日期错误通过 `research_data_manifest_v1_date_amendment_2026-11-30.json` 记录；v2→v3 和 v3→v4 均通过 amendment 记录，v4 是当前指针。旧文件字节均未改写。

## 3. 因子目录与准入

当前 catalog 共 258 个因子：

| 来源 | 数量 |
| --- | ---: |
| builtin | 100 |
| extension | 114 |
| custom | 26 |
| composite | 18 |

PIT 证据分布：`verified=34`、`declared=78`、`unknown=50`、`not_applicable=96`；未来数据状态为 `clear=190`、`unknown=68`。P7 最新财务审计通过 34 个财务因子，但行业历史与成员历史仍没有可证明的发布时间，只能作为重建代理。

P6 当前 188 个因子同时达到扫描与组合准入；8 个阻断任务包括 5 个拍卖扫描因子（`auction_price`、`auction_vol_ratio`、`auction_volume`、`open_gap_pct`、`prev_close`，`audit_missing`）和 3 个主线条目（`mainline_top1_flag`、`mainline_strength`、`mainline_leader_flag`，`audit_failed`）。北向字段因分类 blocked 单独保留。

扩展表仍有 4 个未知字段：北向资金和 3 个主线条目；CPI/PMI/PPI 已通过替代 AkShare 序列刷新，主线字段最新值已刷新到 2026-11-30，但因 PIT 证据和单日横截面宽度不足仍 fail-closed。LHB、分析师、质押、大宗交易、内部人、融资融券和宏观价格字段已通过刷新真实缓存和重新审计。自动化保留数据缺口为负知识，不用 deselect、改阈值或改方向掩盖。

## 4. 数据清单与版本化扩展表

数据清单 v4 覆盖 13 个资产：

| PIT 等级 | 数量 |
| --- | ---: |
| `reconstruction_proxy` | 9 |
| `declared` | 4 |
| `strict_pit` | 0 |

当前 HS300 名称快照为 `as_of=2026-12-02`、`count=300`；v3 manifest 记录该快照的 query/effective/available 日期。历史 r526 成员和行业仍标记为重建代理，v1/v2 均未改写。

`alt_hs300_v3_2026_12_02` 为当前内部研究数据集，包含 109 个字段、2,163 个分区，最后分区为 `date=2026-12-02`；v2 保留为历史快照。`.research_internal` 标记使其不出现在公共 `load_all()` 的扩展因子命名空间中，但显式 `get()` 仍可供研究加载器使用。公共扩展配置只有 `alt_hs300`、`ext_auction_scan`、`ext_gn_ths`、`ext_hy_ths`。

## 5. 审计新鲜度

P6 自动化现在同时校验：

- 扩展配置 `config_sha256`；
- 审计记录的 `timeseries_path` 与当前共享研究加载器选择的数据路径；
- 实时 `partition_count` 与 `last_partition`；
- 任一不一致 → `audit_stale`；缺少数据集状态 → `audit_unverifiable`。
- P6 按扩展表 `config_id` 分别选择最新审计；不同扩展表可以并存，不再由最后一份审计覆盖其他 config 的上下文。

因此“配置未变、v2 数据却新增/删除分区”不会再被误判为审计有效。该检查在 `load_audit()` 读取审计时生成实时数据集状态，测试覆盖了分区新增导致 stale 的场景。

## 6. 试验注册与 FDR

`TrialRegistry` 已增加不可变 `registry.json`（含 sidecar）：

- `registry_epoch=2026-11-30`；
- 当前 scope 包含 `stable7_minimum_5d_rerun`、`stable7_minimum_5d_rerun_v4` 及所有未来登记试验；
- 政策：2026-11-30 之前发布的历史结果保持探索性，不进入当前 family 的 BH-FDR scope。

当前注册表有 34 条 trial 记录、2 个已关闭 family。关闭 family 的 q 值与 scope hash 可由合同审计重算。

## 7. stable7 最小复跑

`stable7_minimum_5d_rerun_v4` 的结论为 `rejected`：

| 口径 | validation IC |
| --- | ---: |
| stable7 raw | -0.03085665 |
| stable7 size-neutral | -0.02811667 |
| incremental vs control | -0.01562953 |

增量试验的 NW p 为 0.2481085904，未通过显著性；全局 FDR q 同为 0.2481085904，超过 0.20 门槛。训练期正 IC 和 recent 正 IC 不能改变验证期失败结论，结果保留为负知识。

## 8. 研究证据总览

当前 `data/factor_research/research/*result*.json` 共 51 个：

| 类型 | 数量 |
| --- | ---: |
| `project_formal` | 19 |
| `statistical_screen` | 28 |
| `synthetic_market_stress` | 3 |
| `derived_analysis_only` | 1 |

结论分布为 `rejected=41`、`watch_only=5`、`diagnostic_only=3`、`admitted_for_research=2`；所有结果的 `active_version` 均为 `null`。另有 51 个 Markdown 结果和 28 张 PNG 研究图，均按研究资产 sidecar 规范登记。`admitted_for_research` 只表示可继续研究，不等于组合准入或生产启用。

## 9. 证据、集合与安全边界

- 211 个 legacy runner 哈希被冻结在 grandfather manifest；其中 P6 是非结果自动化发布器，hash 随治理改动刷新但不产生研究结论。50 个 runner 满足当前研究合同，0 个合同无效，2 个失败尝试有独立证据。
- 19 个历史 `project_formal` 结果文件早于 manifest-hash 绑定合同，仍保留原字节；它们不能冒充新合同的正式证据。
- `core_v1` 与 `multi_dimension_v1` 均处于 `watch`，没有 active 版本。
- 所有自动化报告明确 `active_version=null`、`orders_generated=false`；不使用杠杆，不生成订单、纸面目标或生产启用。

## 10. 尚存缺口

1. **严格 PIT 尚未达成**：成员、行业、财务和扩展表均为重建代理或声明级；没有 `available_at` 的字段不能升级为严格 PIT。
2. **扩展表 4 个字段未知**：北向资金和 3 个主线条目；北向资金源值自 2024-08 起为空，主线条目缺 PIT/横截面宽度证据。
3. **主线 3 个字段 fail-closed**：最新值已到 2026-11-30，但 PIT 证据和单日横截面宽度（龙头每日仅 1 只）仍不足。
4. **拍卖扫描 5 个因子未审计**：`ext_auction_scan` 当前没有 `timeseries` 数据，不能把“未审计”误报为“审计通过”；需要先恢复采集器并积累历史。
4. **历史正式结果未绑定 manifest SHA-256**：19 个旧 `project_formal` 结果不满足新合同；只有新结果才要求 `schema_version=2` 的 `manifest_path` 与 `manifest_sha256`。
5. **无新 alpha 结论**：stable7 复跑为负知识；当前没有 active set、没有组合收益发布、没有策略启用。
6. **多扩展表审计已支持**：P6 按 `config_id` 分别加载最新审计；`alt_hs300` 与未来 `ext_auction_scan` 等审计可以并存。
7. **latest 指针 sidecar 已自动维护**：catalog 发布、P6 latest 发布和 `bind_research_evidence` 均会自动写 sidecar；hygiene 审计仍会 fail-closed 检查。

### 10.1 扩展表审计缺口明细

以下日期来自 `51d67d1b...` 审计的 `metrics.json`；`staleness` 按审计面板交易日计算，不是自然日。

| 因子 | 最后信息日 | 滞后交易日 | 非空覆盖率 | 原因 |
| --- | --- | ---: | ---: | --- |
| `ext_alt_hs300_northbound_net_buy_20d` | 2024-08-16 | 554 | 0.7439 | latest_value_is_stale |
| `ext_alt_hs300_mainline_top1_flag` | 2026-11-30 | 2 | 1.0000 | pit_status_unknown |
| `ext_alt_hs300_mainline_strength` | 2026-11-30 | 2 | 1.0000 | pit_status_unknown |
| `ext_alt_hs300_mainline_leader_flag` | 2026-11-30 | 2 | 1.0000 | pit_status_unknown; insufficient_cross_section_width |


## 11. 本次验证

- 后端：`uv run --frozen pytest tests -q` → 6840 passed，7 skipped，1 xfailed。
- 前端：`pnpm build` → 通过（仅 Vite 大 chunk 提示，无构建错误）。
- 合同审计：0 errors；conformance 与 research asset audit 均通过。
- `git diff --check`：通过。

## 12. 复现命令

```bash
cd backend
uv run --frozen pytest tests -q
uv run --frozen python ../scripts/audit_research_contract.py
uv run --frozen python ../scripts/audit_research_conformance.py
uv run --frozen python ../scripts/audit_research_research_assets.py

cd ..
python3 scripts/audit_research_conformance.py   # 如需单独刷新静态分类
python3 scripts/audit_research_research_assets.py
git diff --check
```
