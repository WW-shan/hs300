# 研究标准化与证据门禁

本文是 `data/factor_research`、`scripts/research_*.py` 和后续因子研究的执行规范。它不替代 [`CONTRIBUTING.md`](../CONTRIBUTING.md) 的数据契约、测试和复审要求；两者同时适用。

## 1. 五类研究

| 类型 | 用途 | 必须满足 |
| --- | --- | --- |
| `project_formal` | 产生组合收益、回撤、Sharpe 或策略结论 | 使用项目 `DataStore -> KlineRepository -> BacktestEngine -> StrategyBacktestService.run_with_evidence`；`persistence=saved`、`lookahead=passed`、`execution_timing=passed` |
| `statistical_screen` | 因子 IC、相关性、覆盖率、统计准入或参数稳定性 | 使用项目数据；写明输入哈希、统计方法和窗口；不得冒充组合收益结论 |
| `attribution` / `derived_analysis_only` | 解释已冻结结果、bootstrap、归因、综合审计 | 必须引用源结果哈希；只能读取冻结结果；不得重新选样或晋升版本 |
| `feasibility_probe` | 外部数据或覆盖可得性检查 | 明确外部来源；不得声明可交易性、收益或生产可用 |
| `diagnostic_simulation` | 外部数据或自写模拟，仅作诊断/负知识 | 明确 `active_version=null`、不生成订单/纸面目标；不得冒充项目正式回测 |

私有运行资产（`data/strategies/custom/`）属于 `private_runtime`，不进入公共研究证据台账。

## 1.1 收益目标、风险预算与因子再利用（2026-12-09 起）

本项目的首要研究目标是**长期、成本后可复现地跑赢 HS300，并在可承受风险内争取较高收益**。高收益候选可以伴随更高波动和回撤；评价的是风险是否获得足额收益补偿，而不是单纯追求低波动、每月盈利或每个子时段都为正。月度/季度正负、最差月份、bootstrap 正收益概率和 `time_concentrated` 只作风险披露，不得单独否决因子或组合。

- **统一收益—风险画像**：新因子和组合至少报告全窗/train/validation/recent 的年化绝对收益、年化超额、累计超额、Sharpe、超额 Sharpe、Sortino、Calmar、MDD、跟踪误差、平均盈亏比（平均盈利/平均亏损绝对值）、profit factor、胜率、上行/下行捕获及 2x/3x 成本表现；5x 仅作压力披露。缺数据须标 unknown，不得用单窗口或单一比率替代完整画像。
- **收益优先但要求风险补偿**：排序优先看成本后年化超额及其 Sharpe/Sortino，再看 Calmar、盈亏比和 MDD。高 MDD 不自动淘汰；只有收益不足以补偿风险、成本后优势消失、风险来自不可交易/前视/证据缺失时才淘汰。Pareto 前沿同时保留“较高收益”和“较低风险”候选，禁止只选最低回撤点。
- **train 选参、validation 确认**仍是证据分工；不得根据 validation/recent 结果回选参数。参数目标必须包含收益项，不能只最小化波动或回撤；单次 train Sharpe 选参需配合折内稳定性或 Pareto 诊断。
- **负信号不是废因子**：train/full 中持续为负的 IC 或增量收益可在新预注册中反向使用。因子集以 `direction=low` 表达反向 alpha；权重仍为非负暴露预算，真实带符号得分为 `sign(direction) × weight × factor_rank`。不得把“负权重”误写成杠杆或做空股票。
- **弱、reject、冗余不是删除理由**：分别评估直接加入、反向、降权、对核心因子残差化、按宏观/门控状态启停及行业内使用。高相关因子可降权或残差化；单窗口失效者可保留为状态化候选；覆盖不足者标 `not_computable`/`coverage_limited`，待本地数据条件满足后再评。所有处置及源结果哈希进入因子库和 ResearchLedger，不能只留在一次性脚本。
- **组合增量优先于孤立 IC**：因子是否进入研究因子集，主要看加入核心库后的成本后收益—风险增量、与核心的相关/残差信息和状态互补性；IC、BH-FDR 和月度稳健性是支持证据，不是笼统的一票否决项。
- **硬边界不放松**：无前视、数据/代码/矩阵哈希绑定、真实项目回测证据、成本与成交约束、不可变发布、无杠杆和 `active_version=null` 仍然强制执行。放宽收益筛选不等于放宽数据诚信或晋升纪律。

## 2. 标准验证套件

新增或字节变化的研究必须按 `docs/superpowers/specs/2026-11-28-standard-research-validation-design.md` 提供 `metrics.standard_validation`：

- `project_formal` / `synthetic_market_stress`：GBM 必须完成至少 100 条路径、4 个情景、2 个相关性和 2x/3x/5x 成本轴，必须有同路径等权基准、无杠杆、确定性重放和至少两张 PNG。
- 参数搜索：必须使用 `train_select_validation_confirm`，训练期选参、验证期确认，近期/测试只披露；必须输出参数路径图、收益-MDD Pareto 图和 bootstrap 图。Bootstrap 必须由选中候选的真实权益曲线做确定性 moving-block 重采样，记录 block size、路径数和 seed；不得用收益/MDD 加减乘除伪造分位区间。
- 图像与 JSON/Markdown 一样必须有 sidecar、进入 ResearchLedger，并使用不可覆盖发布。
- 历史结果按 grandfather hash 保持原样；新结果没有标准验证回执时合同审计 fail-closed。

## 2.1 数据准入、标签窗口与全库试验

- 研究输入清单由 `app.factor_research.research_data_manifest` 生成；`strict_pit` 必须提供 `available_at`，缺少发布时间的历史重建只能标为 `reconstruction_proxy`。
- 扩展表审计必须同时绑定配置哈希、数据集路径、分区数和最后分区；任一变化都标为 `audit_stale`，缺少数据集状态标为 `audit_unverifiable`。
- P6 必须按扩展表 `config_id` 分别加载最新审计，不能让最后一份审计覆盖其他扩展表的上下文。
- `event_sparse` 扩展字段必须使用显式 taxonomy（数据类别、PIT 提示、零值语义、每日最小有效标的数），并满足 40 个有效日；09:25 竞价扫描只按命中行落盘，不得把过滤后的 19 行冒充全市场横截面。
- `audit_stale` 也必须进入 P6 的 blocked `factor_audit` 任务；陈旧审计不得因为“没有新分类”而从待办中消失。
- 预测标签必须记录 `label_end`，训练和验证按标签完成日切分；跨边界标签进入 purge 区，recent 只能披露。
- 正式试验进入 `app.factor_research.trial_registry`。一个 `trial_family` 完成后必须关闭，关闭后不得再加入新候选；审计重算该 family 的 BH-FDR 与 scope hash。

## 3. 正式回测的硬门禁

`backend/app/factor_research/evidence_guard.py` 的 `require_formal_evidence()` 必须直接跟在 `run_with_evidence()` 之后调用。除 `evidence`、持久化、前视和执行时点检查外，还必须验证实际 `data/backtest_runs/<run_id>.json` 的 SHA-256。合同生效后的 `project_formal` 结果使用 `formal_evidence.schema_version=2` 并携带 `manifest_path`、`manifest_sha256`。

5x 成本是压力诊断，不是硬否决条件；没有杠杆时，最大敞口不得超过 100%，`active_version` 必须为空。

### 3.1 超额收益门禁（目标 B：相对 HS300 超额）

当研究目标是相对 HS300 的持续超额收益，而不是组合绝对收益时，使用独立超额门禁：

```python
from app.research.gate_policy_excess import evaluate_gate_policy_excess

result = evaluate_gate_policy_excess({
    "id": "candidate_id",
    "relative_metrics": {
        "excess_hs300_annual": 0.085,
        "excess_hs300_recent": 0.05,
        "excess_sharpe": 0.45,
        "downside_capture": 0.85,
        "upside_capture": 1.15,
    },
})
```

- 模块：`backend/app/research/gate_policy_excess.py`；策略版本 `excess-v1`；`target_type="excess"`。发布证据时用 `policy_document()` 取得可序列化策略文档，用 `policy_sha256()` 绑定策略指纹。
- 基准：主基准 `hs300_index`，辅助基准 `hs300_equal_weight`。
- 指标口径：`excess_hs300_annual` 为年化超额收益；`excess_hs300_recent` 为近端窗口超额收益；`excess_sharpe` 为年化超额收益 / 跟踪误差；`downside_capture` 为策略下跌日收益 / HS300 下跌日收益；`upside_capture` 为策略上涨日收益 / HS300 上涨日收益。
- 硬门槛（全部满足才返回 `qualified_for_excess_review`；默认 `capture_profile="symmetric"`）：
  - `excess_hs300_annual >= 0.08`
  - `excess_hs300_recent > 0`
  - `excess_sharpe >= 0.4`
  - `downside_capture < 1.0`
  - `upside_capture > 1.0`
- 防御型低波候选可使用 `capture_profile="defensive"`：仍要求前三项核心超额门槛和 `downside_capture < 1.0`，但 `upside_capture` 只要求 `> 0`。该 profile 只改变评估语义，不修改冻结的 `POLICY` 文档或 `policy_sha256()`；结果会同时报告 `capture_profile` 与 `evaluation_profile_version`。防御 profile 仍不允许 active、订单或生产启用，正式晋升前必须有前向 OOS。
- 缺失、布尔或非有限数值一律 fail-closed；失败项写入 `failed_reasons`，不得回退到绝对收益门禁。
- `qualified_for_excess_review` 只表示可继续研究复核，不等于 active、订单、纸面目标或生产启用；正式晋升前仍需前向 OOS。
- 数据完整性、正式证据和 no-leverage 规则仍由研究合同与 `require_formal_evidence()` 执行，本门禁不替代它们。
- 该模块独立于 `gate_policy_v2`：v2 模块、策略 JSON、审计脚本和审计测试的字节被 R369 对账证据绑定，不得为新增模式原地改写；绝对收益路径继续使用 `evaluate_gate_policy_v2()`。

## 4. 结果、哈希和不可变规则

- 每个研究 JSON/Markdown 都应有同名 `.sha256` sidecar。
- 历史结果不可原地改写。类型修正、口径修正或证据补录必须新增带日期的 amendment / 新版本，并引用原结果哈希。
- 历史 `project_formal` 结果可通过 amendment 绑定实际 `data/backtest_runs/<run_id>.json` 的 SHA-256，但不得把原结果追溯改写成 schema v2，也不得据此晋升 active 版本。
- 研究台账必须记录 runner、状态、标准类型、处置和文件哈希；审计器不得用未版本化的 LEDGER 覆盖已有台账。
- 删除只适用于可证明无用的临时目录、缓存、重复中间台账；被删除项必须可从审计记录或 Git 历史追溯，不得删除已冻结的正式证据。

### 4.1 组合回测预注册的可复现性绑定

自 `2026-12-08T00:00:00Z` 起创建的 `project_formal` / `diagnostic_simulation` 预注册，只要 `parameters.portfolio_binding_required=true` 或 `gates` 含 `excess` / `beat` 类键，即视为组合回测类，必须在冻结前同时绑定：

- `input_hashes` 中每个窗口的 kline tree hash（R630 风格 `kline_daily_enriched_window_<window>` 或 `kline_tree_<window>`）与完整树 hash（`kline_daily_enriched_full` / `kline_tree_full`）。
- `parameters.prepared_matrix_binding.windows.<window>`（或等价 input_hashes 指纹）中的 `symbols`、`dates`、`rows`、`close_sha256`。
- `parameters.runtime_code_binding.code_sha256` 及 `files` 中 `backtest/engine.py`、`backtest/strategy.py`、`backtest/matrix.py`、`strategy/engine.py`、`strategy/scoring.py` 五个文件的逐文件哈希。

缺少任一类或任一键时 `ResearchPreregistration` 必须 fail-closed；生效时间前创建的预注册按 grandfather 原样解析，不受该门禁影响。

## 5. 入口与分类规则

- 新增 `scripts/research_*.py` 前先确定五类研究之一，并在结果中写入 `research_type` 或登记到审计映射。
- 直接调用 `service.run()` 不产生正式证据，不能作为收益结论入口；应改用 `run_with_evidence()` 并调用 guard。
- 间接调用已有正式 helper 时，helper 本身必须包含 guard；审计器只把带 guard 的 helper 回执视为正式链路。
- 自写 `simulate()`、ETF 曲线、overlay 或自定义收益路径，无论是否读取项目数据，都不能自动算作项目正式回测；只能是诊断模拟并明确限制。
- 只读取冻结结果的汇总、归因和综合报告必须引用源哈希，不能重新选择参数或产生新的可晋升结论。

## 6. 审计与未来研究

提交前必须运行：

```bash
python3 scripts/audit_research_conformance.py
python3 scripts/audit_research_research_assets.py
python3 scripts/audit_research_contract.py
cd backend
uv run --frozen pytest tests/test_research_conformance_contract.py tests/test_research_hygiene.py tests/test_research_contract.py -q
cd ..
git diff --check
```

审计结果中不允许出现未分类 runner、缺少 sidecar、`project_chain_without_formal_evidence` 或 `non_project_backtest_or_custom_simulation`。若某项确实只能做诊断，应显式标为 `diagnostic_*` 并保留为负知识，而不是把状态改成正式回测。

静态资产台账（`scripts/audit_research_research_assets.py` 生成）只盘点 runner/strategy/factor 等代码资产是否保留；研究 prereg/result/Markdown 的证据身份、哈希和替代关系以 append-only `ResearchLedger` 为权威，不在静态台账中重复复制全部研究产物行。需要研究结果谱系时必须查询 ledger，而不是把静态 runner 台账当作结果证据台账。

研究流程为先预注册评价口径与风险预算、再跑、再登记台账；未达到某一历史口径的结论保留为负知识，但必须按第 1.1 节复核反向、降权、残差化和状态化用途，不得把筛选失败等同于因子无用。新增因子及研究变体必须进入因子库/研究因子集流程，而不是用一次性脚本替代登记、覆盖率和后续可复现性检查。
