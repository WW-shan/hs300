# R650A 交付摘要 — EP 相对股息率的正交化检验

> 本摘要记录 R650 attempt1 失败、R650A 修正运行、最终结果、哈希、ResearchLedger、审计 exit 与未尽事项。规范依据：`docs/research-standard.md` 第 1.1 节（2026-12-09 起）。纯历史 `diagnostic_simulation`，固定当前成分池，`active_version=null`，不生成订单/纸面目标。

## 1. 最终结论

- **机制分类：`indistinguishable`（无法区分）**。
- **Train 2x excess Sharpe 选中：`EP_control`**；14 gate **全部通过**；研究结论 `diagnostic_only`。
- **EP_control 与 R645 K6/w_max=1.5 九 run 逐位一致**：stats、trade_count、metrics、relative metrics 全部 True，mismatches=[]。
- **EP_residual 处置：`retain_for_followup_candidate`（retained=True）**。它把与 13 核心的最大相关从 EP 的 0.709564 降到 0.185192，并把 full 2x MDD 从 -19.90% 改善到 -19.14%（+0.76pp），但 full 年化超额从 +18.91% 降到 +10.24%。按新规范，风险/正交性改善足以保留为后续候选，不因收益低自动淘汰。
- **股息率重复加权：validation 完全复制 EP（日收益 corr=1.0000，均 +0.2736%）；full 日收益 corr=0.9457，full 年化超额 +17.25% 为 EP 的约 91.2%（差 1.66pp）**。方向明显偏“重复价值暴露”，但按冻结的 duplicate 规则（full 差 <=1.00pp）未达标，故只能判 `indistinguishable`，不能改写成 `mainly_dividend_duplicate_exposure`。
- **Validation 对机制区分无信息量**：三变体 validation 2x 逐日收益完全相同（corr=1.0），validation excess 均 +0.2736%，beta/alpha 均为 beta=-0.5382、alpha_cum=+7.23%。14 gate 的 validation 确认只确认共同核心组合，不确认 EP 增量信息。

## 2. R650 → R650A 修正

- R650 预注册：`e5ca32f1b2d72945b7393758ae3d7d6755de58ba15da72a8092bc818416d02c9`；runner `04ead29b62d804b5133cb54c44a1ee440e3bebe5a0a9464e8bd4859fd53093e4`。
- R650 preflight 失败：`score_diagnostics` 精确相等被 Polars 聚合顺序的 1e-16 级差异拒绝（`mean_beta`、`mean_intercept`、`residual_std_mean`）。未发布结果。
- 失败 attempt：`r650_attempt1_failure.json`，sha256 `a39fd590b3d27f72862311ef3073b3f2a6c513594d74a194f239dfcb38fa4606`。
- R650A 只做两项修正：纯诊断浮点 12 位稳定化；`score_diagnostics` 改为 1e-9 容差比较。残差算法、数据、窗口、变体、选参与 14 gate 均不变。

## 3. 三变体主表（成本后年化超额）

| 变体 | train 2x | validation 2x | recent 2x | full 2x | full 3x | full 5x | excess Sharpe | excess Sortino (full 2x) | Calmar (full 2x) | MDD (full 2x) | profit factor | win rate | avg win/loss | validation TE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| EP_control | +33.18% | +0.27% | +7.49% | +18.91% | +18.11% | +16.47% | +1.2201 | +1.7840 | +0.9658 | -19.90% | 2.01 | 57.62% | 2.0113 | 12.13% |
| EP_residual | +19.11% | +0.27% | +2.18% | +10.24% | +9.51% | +8.00% | +0.7302 | +0.9942 | +0.5569 | -19.14% | 1.55 | 54.25% | 1.5479 | 12.13% |
| dividend_yield_reinforced | +27.47% | +0.27% | +8.47% | +17.25% | +16.46% | +14.86% | +1.1483 | +1.6873 | +1.0578 | -16.62% | 2.12 | 54.25% | 2.1169 | 12.13% |

- 主选择：train 2x excess Sharpe 降序 → train annual excess 降序 → 网格顺序；EP_control 1.8186 > dividend 1.5815 > EP_residual 1.1762。
- BH 3 点（train 日收益减 HS300，NW20 单侧正超额）：EP_control p=2.96727e-05、q=4.89962e-05；EP_residual p=0.00311887、q=0.00311887；dividend p=3.26641e-05、q=4.89962e-05；三者 q<=0.20 均为 True。BH 不参与选参或 gate。

## 4. 选中 EP_control 的 14 gate

全部 14 项通过，失败项 `[]`：

- `downside_capture_max` -1.4403 < 1.0
- `excess_sharpe_min` +1.2201 >= 0.4
- `formal_evidence_all_passed` True
- `full_beats_static_control` +18.91% vs +14.93%（spread +3.98%）
- `full_excess_annual_min` +18.91% >= 8%
- `no_leverage_max_exposure` 0.9862 <= 1.0
- `primary_core_excess` True
- `primary_symmetric_capture_diagnostic` True
- `recent_beats_static_control` +7.49% vs +7.21%（spread +0.28%）
- `recent_excess_annual_positive` +7.49% > 0
- `stress_3x_excess_annual_min` +18.11% >= 6%
- `upside_capture_min_defensive` +1.5559 > 0
- `validation_beats_static_control` +0.27% vs -14.35%（spread +14.62%）
- `validation_excess_noise_floor` +0.27% >= -2%

## 5. EP_residual 正交化与股息率复制

- EP/股息率 full rank 相关：`0.709564395066`（1093 日），与 R632B 报告 `0.709564` 一致。
- 逐日 OLS（rank EP ~ rank dividend + intercept）：full mean beta=0.693826、mean R²=0.509698、median R²=0.499108、residual std mean=0.197378；残差 raw 对股息率的 max |daily corr|=6.15e-16，残差逐日 rank 对股息率的 mean corr=0.082590（full）。
- 注入因子与 13 核心最大相关：EP_control 0.709564（dividend_yield）；EP_residual 0.185192（idio_vol_60d_low）；dividend_reinforced 1.000000（dividend_yield）。
- EP_residual − EP：validation 超额差 0.00%；full 超额差 -8.67pp；full MDD 改善 +0.76pp；full Calmar 差 -0.4089；validation tracking error 相对差 0.0；validation excess Sortino 差 0.0；downside capture 差 null（validation 无下跌年）。
- 股息率重复加权 vs EP：validation 日收益 corr=1.0000、TE=0.00%；full corr=0.9457、年化 TE=4.93%、mean abs daily diff=0.0022；full 超额差 1.66pp（EP 的 91.2%）。
- 机制规则 trace：incremental=False（B−A validation < +1pp）；duplicate=False（C−A full 1.66pp > 1pp）；最终 `indistinguishable`。

## 6. 负 IC / 反向研究候选（来自 R632B 冻结结果，研究队列，不是收益证据）

| factor | 类别 | train IC | validation IC | recent IC | full IC | max core corr | 建议 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| uf_factor_agreement | train+/validation-，低相关 | +0.0166 | -0.0243 | +0.0485 | +0.0170 | 0.2468 | direction=low 反向或状态门控 |
| uf_solvency_buffer | train+/validation-，低相关 | +0.0148 | -0.0191 | +0.0175 | +0.0096 | 0.2861 | direction=low 反向或状态门控 |
| cf_fundamental_safety_cash | train+/validation-，低相关 | +0.0094 | -0.0114 | +0.0047 | +0.0048 | 0.1028 | direction=low 反向或状态门控 |
| uf_intraday_risk_share | train+/validation-，低相关 | +0.0100 | -0.0068 | +0.0218 | +0.0099 | 0.1873 | direction=low 反向或状态门控 |
| cf_industry_lowrisk_quality | train+/validation-，低相关 | +0.0084 | -0.0097 | +0.0038 | +0.0042 | 0.1341 | direction=low 反向或状态门控 |
| cf_liquidity_structure | train+/validation-，低相关 | +0.0532 | -0.0150 | +0.0434 | +0.0393 | 0.4743 | direction=low 反向或状态门控 |
| uf_low_amount_20 | train+/validation-，低相关 | +0.0582 | -0.0183 | +0.0324 | +0.0391 | 0.4152 | direction=low 反向或状态门控 |
| uf_low_turnover | train+/validation-，高相关 | +0.0526 | -0.0387 | +0.0545 | +0.0374 | 0.6279 | 先对 idio_vol_60 残差化/降权，再反向 |
| cf_volume_price_structure | raw negative orientation | +0.0177 | +0.0081 | +0.0232 | +0.0174 | 0.1105 | 显式 direction=low 的反向 alpha 候选 |
| cf_industry_cash_quality | raw negative orientation | +0.0140 | +0.0098 | +0.0085 | +0.0120 | 0.2481 | 显式 direction=low 的反向 alpha 候选 |
| cf_medium_term_trend | raw negative orientation | +0.0224 | +0.0047 | -0.0078 | +0.0124 | 0.1840 | direction=low，但 recent 弱，适合状态化 |
| cf_price_position | raw negative orientation | +0.0047 | +0.0157 | -0.0147 | +0.0021 | 0.1807 | direction=low，recent 弱，适合状态化 |

- 全部 train+/validation- 候选 16 个；原始负向（orientation_sign=-1）候选 8 个；完整清单见 result JSON。
- 高相关低波簇（uf_low_vol_60/uf_low_vol/cf_tail_risk_low，核心相关约 0.82-0.94）不得当独立 alpha；任何反向/增量检验前先对核心低波暴露残差化或降权。
- 负 IC 反向必须以 `direction=low` 表达，权重仍是非负暴露预算；不得写成杠杆、做空股票或绕过证据链。

## 7. Hash / Ledger / 审计 exit

| 项目 | 值 |
| --- | --- |
| R650A preregistration | `e2ea90e492db44fefd6dfd708d882c9d47116223f28442fefdf11f14eb3677f8` |
| R650A runner | `2c80cd38d3c1898517cf4baad0f9fc436d4ce40503183012ed9048a9c278f4ba` |
| R650A result | `f4b46f95ead557f71bd46fc435300c2aa0ae76ea5efd683fe1657132dcbfaec2` |
| R650A markdown | `6a669dafbe46d300f60559b65deffa325941dba6c141cae931567cdb60b9e77f` |
| R650 attempt1 failure | `a39fd590b3d27f72862311ef3073b3f2a6c513594d74a194f239dfcb38fa4606` |
| parameter paths PNG | `e0cfefaf30dc1833e76d6983f8225ac7084880e4e3460fcafa360648659d007c` |
| parameter pareto PNG | `dc8474ee53f61451a4f807358f64a643a565ca0e9e0e170b8003c14170a3bb37` |
| parameter bootstrap PNG | `a5f6c80736bfb3c538c7728bb8428e1b64b2bae877058f6b917b893b0f8f4b1a` |
| ResearchLedger record | `lr_74ebf384aeb6d46ec9084e3d` |
| conformance audit exit | `0`（R650/R650A 均 `diagnostic_custom_simulation`；gates 0/0/0） |
| contract audit exit | `1`（唯一错误：`preregistration_missing:r651_ep_risk_reward_library_preregistration.json`，属并行 R651 在途；R650A `contract_valid`，R650 `failed_attempt`） |
| focused pytest exit | `1`（60 passed, 1 failed；唯一失败 `test_research_asset_ledger_covers_every_conformance_runner`，原因是 R649/R650/R650A/R651 新 runner 尚未写入冻结 asset ledger；按任务要求未运行 `audit_research_research_assets.py`） |
| git diff --check | `0` |

## 8. 未尽事项

- 本轮 validation 三变体逐日收益完全相同，validation 无法区分 EP 增量与股息率重复；需要更长/不同状态的 OOS 或前向样本来区分。
- 股息率重复加权在 full 上保留了 EP 约 91.2% 的年化超额，方向偏重复暴露；但冻结的 1pp full 阈值未达，故未改判 duplicate。后续应把阈值、状态切分和残差化方案写入新预注册再检验。
- EP_residual 正交性和 MDD 改善明确，但 full 收益牺牲 8.67pp；适合作为风险/正交候选，不建议直接替代 EP_control。后续可测试 EP 与 EP_residual 的混合权重、状态门控或风险预算，而不是二选一。
- 负 IC 候选仅来自 R632B 冻结 IC 筛选，尚未做组合收益、换手、行业中性或状态化回测；后续需新预注册。
- 本轮仍是固定当前成分池、survivorship bias acknowledged、无前向 OOS；不构成 active、订单、纸面目标或生产准入。
