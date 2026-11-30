# 研究平台治理现状（2026-11-30）

> 状态：2026-11-30 研究平台治理基线。
> 边界：本文只记录当前可复现事实，不产生新收益结论，不启用任何策略或因子版本。

## 1. 结论摘要

- 因子目录已重建为 258 个因子，来源完整；公共扩展因子命名空间不再混入版本化内部数据集。
- 扩展表审计从 109 个因子得到 94 个 `pass`、15 个 `unknown`；未知项是真实数据缺口，不是除名候选。
- P6 自动准入当前为 177 个 `scan_ready`、177 个 `portfolio_ready`、0 个未分类、16 个阻断任务。
- 数据清单 v2 已修正 HS300 名单日期，并纳入 `alt_hs300_v2_2026_11_30`；当前仍是 0 个严格 PIT 资产，9 个重建代理、3 个声明级资产。
- 试验注册表已建立 `2026-11-30` epoch：历史结果保持探索性，当前 FDR 只覆盖该 epoch 之后登记并关闭的 family。
- stable7 五日最小复跑结论为 `rejected`：raw、size-neutral 和增量验证 IC 均为负，增量 q 值 0.2481，未进入正式组合。
- 两个既有因子集均为 `watch`，`active_version=null`；无订单、无纸面目标、无杠杆、无生产启用。

## 2. 当前不可变指针

| 项目 | 当前值 |
| --- | --- |
| Catalog snapshot | `sha256:b06d101aa0796bec99459a0f062bb7a95e947972d9103dc0c95920ccc421d034` |
| 扩展表审计 | `sha256:2a5f9a78612733dc8b54f4c7e6460c8d707e8badc6a682974191ff93c953e2a7` |
| P6 自动准入 | `sha256:0e3a7512fd60d854c6e249a1a7821bca9e528b4ded54c7f120aabb6166ebc5c4` |
| 数据清单 v2 | `data/factor_research/research/research_data_manifest_2026-11-30_v2.json`；文件 SHA-256 `864b5a39fe460c30fe542b432bbffdb5419508e44c7b605038689474d90a45eb`；资产聚合 `b24a0f55a39f5ddc951922d8debc2395f6ff00dede226bb93ab7f17295ce021b` |
| 试验注册表 epoch | `2026-11-30` |
| 合同审计 | `data/factor_research/research/research_contract_audit_2026-11-24.json`：0 errors，211 grandfathered，50 contract-valid，2 failed attempts，2 closed trial families |

数据清单 v1 的日期错误已通过 `research_data_manifest_v1_date_amendment_2026-11-30.json` 记录并指向 v2；旧文件字节未被改写，v2 也不覆盖任何历史文件。

## 3. 因子目录与准入

当前 catalog 共 258 个因子：

| 来源 | 数量 |
| --- | ---: |
| builtin | 100 |
| extension | 114 |
| custom | 26 |
| composite | 18 |

PIT 证据分布：`verified=34`、`declared=78`、`unknown=50`、`not_applicable=96`；未来数据状态为 `clear=190`、`unknown=68`。P7 最新财务审计通过 34 个财务因子，但行业历史与成员历史仍没有可证明的发布时间，只能作为重建代理。

P6 当前 177 个因子同时达到扫描与组合准入；16 个阻断任务分为两类：

1. **5 个拍卖扫描因子缺少审计**：`auction_price`、`auction_vol_ratio`、`auction_volume`、`open_gap_pct`、`prev_close`，状态为 `audit_missing`。
2. **11 个参数族/阈值/事件 family 被 15 个 `audit_failed` 扩展字段阻断**：
   - LHB：`lhb_net_buy_ratio_20d`、`lhb_inst_net_buy_ratio_20d`、`lhb_event_count_20d_low`；
   - 大宗交易：`block_trade_ratio_20d_low`、`block_premium_20d`；
   - 分析师：`analyst_rating_change_20d`；
   - 股权质押：`pledge_ratio_low`、`pledge_ratio_chg_1m_low`；
   - 宏观：`pmi`、`cpi_yoy`、`ppi_yoy`、`northbound_net_buy_20d`；
   - 主线强度：`mainline_top1_flag`、`mainline_strength`、`mainline_leader_flag`。

审计原因为最新值过期、非空覆盖不足、横截面宽度不足或 PIT 状态未知。自动化把这些字段保留为数据缺口和负知识，不用 deselect、改阈值或改方向掩盖。

## 4. 数据清单与版本化扩展表

数据清单 v2 覆盖 12 个资产：

| PIT 等级 | 数量 |
| --- | ---: |
| `reconstruction_proxy` | 9 |
| `declared` | 3 |
| `strict_pit` | 0 |

HS300 成员清单的当前记录为：`query_date=2026-11-05`、`effective_date=2026-11-05`、`update_date=2026-11-02`。v1 曾错误记录为 2020-12-31 / 2020-12-28；v2 用 amendment 记录差异，不重写历史字节。

`alt_hs300_v2_2026_11_30` 为内部研究数据集，包含 109 个字段、2,155 个分区，最后分区为 `date=2026-11-20`。`.research_internal` 标记使其不出现在公共 `load_all()` 的扩展因子命名空间中，但显式 `get()` 仍可供研究加载器使用。公共扩展配置只有 `alt_hs300`、`ext_auction_scan`、`ext_gn_ths`、`ext_hy_ths`。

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
2. **扩展表 15 个字段未知**：LHB、回购/大宗、分析师、质押、宏观、北向和主线强度仍缺最新值或覆盖；在补齐数据前不进入参数族准入。
3. **拍卖扫描 5 个因子未审计**：`ext_auction_scan` 当前没有 `timeseries` 数据，不能把“未审计”误报为“审计通过”；需要先恢复采集器并积累历史。
4. **历史正式结果未绑定 manifest SHA-256**：19 个旧 `project_formal` 结果不满足新合同；只有新结果才要求 `schema_version=2` 的 `manifest_path` 与 `manifest_sha256`。
5. **无新 alpha 结论**：stable7 复跑为负知识；当前没有 active set、没有组合收益发布、没有策略启用。
6. **多扩展表审计已支持**：P6 按 `config_id` 分别加载最新审计；`alt_hs300` 与未来 `ext_auction_scan` 等审计可以并存。
7. **latest 指针 sidecar 已自动维护**：catalog 发布、P6 latest 发布和 `bind_research_evidence` 均会自动写 sidecar；hygiene 审计仍会 fail-closed 检查。

### 10.1 扩展表审计缺口明细

以下日期来自 `2a5f9a78...` 审计的 `metrics.json`；`staleness` 按审计面板交易日计算，不是自然日。

| 因子 | 最后信息日 | 滞后交易日 | 非空覆盖率 | 原因 |
| --- | --- | ---: | ---: | --- |
| `ext_alt_hs300_cpi_yoy` | 2025-09-30 | 273 | 0.8733 | latest_value_is_stale |
| `ext_alt_hs300_ppi_yoy` | 2025-09-30 | 273 | 0.8733 | latest_value_is_stale |
| `ext_alt_hs300_pmi` | 2025-10-30 | 257 | 0.8807 | latest_value_is_stale |
| `ext_alt_hs300_northbound_net_buy_20d` | 2024-08-16 | 546 | 0.7466 | latest_value_is_stale |
| `ext_alt_hs300_lhb_net_buy_ratio_20d` | 2026-11-04 | 12 | 1.0000 | latest_value_is_stale |
| `ext_alt_hs300_lhb_inst_net_buy_ratio_20d` | 2026-11-04 | 12 | 1.0000 | latest_value_is_stale |
| `ext_alt_hs300_lhb_event_count_20d_low` | 2026-11-04 | 12 | 1.0000 | latest_value_is_stale |
| `ext_alt_hs300_block_trade_ratio_20d_low` | 2026-11-04 | 12 | 1.0000 | latest_value_is_stale |
| `ext_alt_hs300_block_premium_20d` | 2026-11-03 | 13 | 1.0000 | latest_value_is_stale |
| `ext_alt_hs300_analyst_rating_change_20d` | 2026-11-03 | 13 | 0.5864 | latest_value_is_stale |
| `ext_alt_hs300_pledge_ratio_low` | 2026-10-23 | 20 | 0.0683 | non_null_ratio_below_minimum; latest_value_is_stale |
| `ext_alt_hs300_pledge_ratio_chg_1m_low` | 2026-10-23 | 20 | 0.0668 | non_null_ratio_below_minimum; latest_value_is_stale |
| `ext_alt_hs300_mainline_top1_flag` | 2026-10-21 | 22 | 1.0000 | pit_status_unknown; latest_value_is_stale |
| `ext_alt_hs300_mainline_strength` | 2026-10-21 | 22 | 1.0000 | pit_status_unknown; latest_value_is_stale |
| `ext_alt_hs300_mainline_leader_flag` | 2026-08-04 | 72 | 1.0000 | pit_status_unknown; valid_cross_sections_below_recent_minimum; insufficient_cross_section_width; event_valid_dates_below_minimum; latest_value_is_stale |

## 11. 本次验证

- 后端：`uv run --frozen pytest tests -q` → 6826 passed，16 skipped，1 xfailed。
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
