# R663 因子再利用与增量历史回测计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 仅使用现有历史数据，复核 R661A 已筛掉、弱、反向或相关因子在 K7 高收益基线下的组合增量，寻找有足额风险补偿的高收益候选，而不是追求每月盈利。

**Architecture:** R661A 的统计处置只是候选生成；R663 先做全库 provenance/PIT/覆盖复核和少量预注册因子轴，再复用 R662 的 prepared score、真实保存证据链和 train/validation 分工。恢复机制与研究实验分离，新研究不得继承 R662 的恢复计数。

**Tech Stack:** Python、Polars、现有 KlineRepository / PreparedMatrixBacktest / run_with_evidence、ResearchLedger。

**Spec:** `docs/research-standard.md`、`CONTRIBUTING.md`、`docs/backtest-evidence.md`。

## Global Constraints

- 只读截止 2026-11-05 的既有历史数据；不联网、不采集、不同步、不新增定时任务或生产入口。
- 固定当前 HS300 成分只用于诊断，`historical_pit_claim=false`，披露幸存者偏差；不冒充前向 OOS。
- 先验证据，后收益：覆盖、PIT、真实 manifest、代码和矩阵哈希是硬约束；单月亏损、单期 MDD、bootstrap 和集中度是披露，不是孤立否决。
- 因子方向在 train 内冻结；validation 仅确认、recent 仅披露，不回选，不因结果扩大网格。
- 反向使用 `direction=low` 与非负暴露预算，不是负权重做空；缺失不填零；coverage_limited 保持其状态。
- 所有变体保留，报告成本后收益、超额 Sharpe/Sortino、Calmar、MDD、profit factor、盈亏比与 2x/3x/5x 成本；不激活，不生成订单。

## Task 1：复核全库处置并冻结少量候选

- [ ] 重新读取 R661A 的 258 行 factor_table、修订链与源结果哈希，去重相同轴和已测试组件，不把 R662 三轴重新包装。
- [ ] 分别核对直接、反向、对核心残差、行业内、降权和状态化用途；标记数据不足/不可计算，不以笼统 reject 删除。
- [ ] 在 train 内选择少量覆盖完整、与基线相关性较低且方向可冻结的候选；候选以文末经全库复核的成交量趋势、beta 不对称和股东事件轴为准，短期风险反转因 R652A 同轴测试而排除。
- [ ] 新建 research-only 因子集版本，保持 `active_version=null`；每项记录来源结果哈希、处置和下一轮可证伪假设。

## Task 2：预注册评分和组合证据

- [ ] 用现有基线 prepared score 验证基线重构和候选方向一次变换；测试 null/NaN、缺失、重复轴、残差、行业内与无候选退化。
- [ ] 冻结逐窗行情树、矩阵 symbols/dates/rows/close、运行时代码、helper、源结果、因子定义及成本；每次 preflight 逐项重新验哈希，不能只存聚合摘要。
- [ ] 固定每个候选的直接/残差增量形式与合理的小权重；如权重是研究变量，只能使用预先声明的少量点，不可看到 validation 后调整。
- [ ] 选择目标包含成本后收益—风险增量，不以单期 Sharpe、月度盈利、严格 MDD 或 bootstrap 单项代替。

## Task 3：执行与独立复核

- [ ] 先 dry diagnostic、设计检查、冻结预注册、preflight、单条非证据 replay，再运行完整正式历史网格。
- [ ] 检查每条正式 manifest 为 saved/lookahead-passed/execution-timing-passed，绑定实际配置与成交约束；replay 不冒充新正式证据。
- [ ] train 内选择、validation 确认、recent 披露；完整保留 Pareto 前沿与未选变体，不为了有赢家调整选择口径。
- [ ] 主代理独立复算训练选择与至少一条真实样本的签名、摘要、成交数；DeepSeek 负责实现、负知识盘点和独立复核，主代理不直接接受其成功声明。

## Task 4：发布和持续集成

- [ ] 发布不可变 result JSON/Markdown/sidecars、ResearchLedger、研究因子集与资产台账；失败保留带完整绑定的 attempt，不覆盖历史。
- [ ] 测试使用仓库已提交的结果证据或临时 fixture；本机 `data/backtest_runs` 文件证据审计与 CI 结果契约分开，缺本地数据不得导致无关 CI 失败。
- [ ] 运行聚焦 pytest、研究合同/conformance/资产审计、Ruff、`git diff --check`；本次不改生产页面或数据同步，不做无关前端/全量性能改动。
- [ ] 验证后以 `git commit -s` 签署提交并推送；继续报告真实高收益/平衡/负知识结论及仍存限制。

## 已批准设计补遗：候选、排除表与选择语义

主代理已核对候选审计实际引用的 R661A result/prereg/Markdown、library manifest、R662R5 result 哈希，并逐行复核下列三个候选在 R661A factor_table 的 `weak_diagnostic`、方向、train 指标和覆盖。

### 候选冻结（只允许 train 信息）

| key | factor_id | 新信息机制 | train partial NW t | full coverage | direction |
| --- | --- | --- | ---: | ---: | --- |
| volume | `vol_trend_5_60` | 5/60 日成交量比 | 1.437979 | 1.000000 | low |
| beta_asymmetry | `ext_alt_hs300_beta_asymmetry_120d` | 上行 beta 减下行 beta | 1.023180（原方向为负，train 反向） | 0.999631 | low |
| holder_events | `ext_alt_hs300_holder_net_buy_count_90d` | 重要股东 90 日净增持事件数 | 0.838501（原方向为负，train 反向） | 1.000000；85.7595% 源零值 | low |

这些是对已筛因子的**复用检验**，不是首次发现或强统计证明。A 继承 R579 reject，B 继承 R634A weak，C 继承 R575 adverse forward orientation。C 的源零值是“无事件”，不是缺失；不得额外填零，且必须披露稀疏性和集中度。

### 机器可执行 exclusion registry

新 runner 定义 `PRIOR_NEGATIVE_EXCLUSIONS`，以 `factor_id`、经济轴、变体、来源哈希共同核对，不仅凭名称：

- margin：`ext_alt_hs300_margin_chg_1m_low` / `margin_change` / raw+residual / R662R5 SHA-256 `5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3`。
- industry：`ext_alt_hs300_industry_mom_20d` / `industry_momentum` / raw+residual / 同一 R662R5 哈希；仅可作“降收益换回撤”的参照。
- inventory：`inventory_growth_minus_cogs_growth` / `inventory_efficiency` / raw+residual / 同一 R662R5 哈希；保持 coverage-limited，不能填零重测。
- blend：`blend_raw_w0p10` / R662 三轴 raw blend；不能作为 R663 新轴。
- `cf_short_term_risk_reversal` 已由 R652A 测过；R655/R656 的 state 变体不得换名再测。

`axis_novelty` 仅接受不同经济字段/信息集或新的、train 内可证伪机制。raw→residual、权重/持有期/止损变化、行业上限、状态开关、已测轴 blend 都不是新轴。R661A `state_candidate` 不作为本轮准入；`future_data_status != clear`、lookahead blocked、not computable、coverage-limited 不进入本轮正式候选，仍保留处置而非删除。

### 研究因子集与评分

- 新建 `data/factor_research/sets/research_ep_gated_v1/versions/v0006.json`，以 v4 两个基座为 parent branch，不继承 v5 三轴；保持 `research_only=true`、`membership_status=watch`。
- 不修改 `head.json` 的 watch 版本，`active_version=null`。v6 仅为 R663 预注册显式绑定的分支。
- 单轴 raw/residual 固定研究 overlay `0.05`；blend 三轴 raw 等权，固定总 overlay `0.10`。这只是固定小预算诊断，不宣称最优权重，不查看 validation 后调整。
- raw blend 使用可用候选均值；候选缺失时从 blend 的分子和分母同时剔除，绝不以零替代。空候选返回 null。
- 基线仍严格使用 R659A p10/c3 执行和 R657A K7 cash-quality 0.25 prepared score，不重新优化基线。
- 7 个变体顺序：`volume_raw_w0p05`、`volume_residual_w0p05`、`beta_asymmetry_raw_w0p05`、`beta_asymmetry_residual_w0p05`、`holder_events_raw_w0p05`、`holder_events_residual_w0p05`、`blend_raw_w0p10`。
- 新实验不复用 R662R5 的恢复预算；`new_formal_run_count=0` 只属于恢复研究，不是 R663 的执行限制。

### 无赢家和确认契约

在 train 三折增量超额 Pareto 前沿上，逐点要求三折年化增量超额的算术均值 `> 0`、复合增量收益 `> 0` **且** `min_incremental_sharpe > 0`；任一非正仅排除该点，不连带否决其他点。在所有前沿点都被排除时：

```json
{
  "selected_variant": null,
  "selected_parameter": null,
  "selected_point": null,
  "no_winner_reason": "all_frontier_points_nonpositive_incremental_return_or_min_sharpe",
  "validation_confirmation": {
    "selected_variant": null,
    "validation_confirmed": false,
    "not_run_as_confirmation": true,
    "status": "not_run",
    "reselect_performed": false
  }
}
```

已运行的 validation/recent 网格仍作为所有变体的诊断披露保留；`not_run_as_confirmation` 表示没有赢家进入确认，不是未运行披露网格。有赢家时，沿用 R662 的 validation 确认逻辑，不能回选。月度盈利、单期 MDD、bootstrap 和集中度都不是孤立硬门禁。

## 实施任务与测试

### Task 1：CI 可移植性恢复

**文件：** `backend/tests/conftest.py`、必要的新测试文件；不改研究 runner 和冻结证据。

先复现无本机快照时 skip 选择器的失败用例，再实现精确到测试函数的 local snapshot audit 清单。必须证明：缺数据只跳过需要真实数据的集成测试；已提交 result 合同和普通单元测试照常运行；完整快照时不 skip。优先把纯函数改为合成 fixture，不用宽泛模块级 skip 掩盖代码错误。

### Task 2：R663 runner 与候选合同

**创建：**
- `scripts/research_r663_factor_reuse.py`
- `backend/tests/test_research_r663_factor_reuse.py`
- 上述 v6 research-only factor set 及 sidecar。

复用 R662 的 prepared/base/manifest/画像链，但独立使用 R663 ID、runner、路径、候选与变体。先写并运行失败测试，再实现：

```python
def test_all_negative_frontier_has_no_winner():
    selection = _select_incremental_three_fold([negative_point])
    assert selection["selected_variant"] is None
    assert selection["selected_point"] is None

def test_one_bad_point_does_not_exclude_positive_frontier_peer():
    selection = _select_incremental_three_fold([negative_point, positive_point])
    assert selection["selected_variant"] == "positive"

def test_candidate_binding_rejects_duplicate_prior_axis():
    with pytest.raises(RuntimeError, match="novel"):
        validate_candidate_binding(duplicate_prior_axis)
```

另测 `direction=low` 只反转 rank 且权重非负、null/NaN 不填零、源零保留、raw/residual 同轴识别、R662 三轴排除、R661A clear/weak 血缘、基线重构、逐窗 prepared matrix 不变、factor set v4/v5 不改字节。测试由实际行为驱动，不用 monkeypatch 制造虚假的“验证通过”。

### Task 3：设计验证与预注册

依次执行 `--dry-diagnostic`、`--design-check`，检查三个候选的实际覆盖和 score 指纹；仅通过后冻结 `r663_factor_reuse_preregistration.json`。预注册逐项绑定 source result、runner/helper/runtime、行情树、每个窗口的 matrix symbols/dates/rows/close、score arrays、成本、执行配置和运行预算。绑定后运行 `--preflight`，任一项不符 fail-closed。

预算与 R662 同构：8 个 variant × 7 个窗口；full 2x/3x/5x，其余 outer 2x/3x，折内 2x。新候选为 84 条正式回测；base 的 12 条是原证据复用和确定性 replay，不计新正式回测。先做一条 non-evidence 基线样本，核对签名、摘要和成交数，再执行正式网格。

### Task 4：执行、独立复核和不可变发布

- [ ] 所有新正式 manifest 均检查 `persistence=saved`、`lookahead=passed`、`execution_timing=passed`；失败保留不可变 attempt，不覆盖。
- [x] 主代理独立复算 train 选择、空结果分支及至少一条真实 manifest 的签名/摘要/成交数；不把子代理“成功”当验证。
- [x] R663C 发布 result JSON/Markdown/sidecars、factor set、ResearchLedger 与连续资产台账；保留所有变体的高收益/平衡/成本脆弱/负知识处置。
- [x] 在 `docs/research-history-and-next-steps.md` 记录成本后收益—风险增量、validation 是否确认和下一轮依据；不激活、不生成订单、不启用生产。
- [x] 运行聚焦 pytest（96 passed）、改动范围 Ruff、研究合同/conformance/资产审计、`git diff --check`；干净检出相关测试 85 passed / 14 skipped。全量后端 7510 passed / 10 skipped / 2 xfailed。
- [ ] 每阶段 `git commit -s` 并推送；核对 CI 状态，不在 DeepSeek 子代理仍有未复核产物时结束。

Ruling：采用候选审计推荐的 volume/beta-asymmetry/holder-events，而非之前尚未验证的 vol-price/accrual/momentum；理由是前者的字段、train 方向、覆盖、同轴负知识均已逐项核验。代价是弱因子复用可能没有组合增量，空结果必须作为有效结论保留。

## 2026-12-11 恢复执行裁定

R663 原 runner 在正式网格前的 base sample 缺 start/end；R663A 完成 84 条候选正式回测和 12 条 base replay，但 recent/3x `excess_sharpe=None` 被 `float(None)` 阻断。R663B 的冻结后真实 base replay 暴露旧评分字段缺失，保留其预注册和失败 attempt，不执行完整 `--run`。R663C 继承相同科学设计，只修正恢复工程：基线使用 R659A 已验证 typed replay config 和 `p10_c3` source key，候选使用原 manifest；冻结 R663A score array/fingerprint，且回放元数据不作为布尔收益门禁。

R663C 已完成全部 96 条确定性 replay、不可变结果/Markdown/ResearchLedger 和 v185 资产台账。train-only 无赢家，validation `not_run`、不回选；所有 8 个变体保留诊断，负知识不删除。没有数据采集、定时任务、订单、纸面目标或生产启用。
