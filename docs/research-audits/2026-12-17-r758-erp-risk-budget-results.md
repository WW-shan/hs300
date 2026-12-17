# R758 ERP 风险预算 Overlay 结果

R758 已发布至 ResearchLedger `lr_e37858f96bed24acf9ef3c27`，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r758-erp-risk-budget-plan.md)在 R714 `static13_cq` 当前对照上运行 24 条正式路径；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA、运行时绑定和 R714 对照分数核对。没有联网采集、定时任务、组合激活、订单、杠杆或做空；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与覆盖

T-1 ERP 低于前 252 个交易日 40 分位时暴露固定为 0.75，否则为 1.0；候选分数直接为 R714 对照分数乘以当日暴露，未知暴露保持对照分。ERP 覆盖 1,093 个信号日、100%；1 个信号日因窗口不足保持默认暴露，536 个信号日进入 0.75 暴露。

## 结果

24 条正式路径的候选与对照完全相同：训练三折平均增量年化超额为 0.0000%、复合收益差为 0.0000%，full 2x 年化 19.11%、最大回撤 −15.59%、交易数 195，均与 R714 对照一致。validation 和 recent 也未发生变化，因此未进入验证确认程序。

这不是 ERP 状态本身有效的证据，而是当前执行链的机制限制：组合采用等权持仓和排名选择，评分绝对值缩放不会改变 Top20 排名、持仓数量、现金比例或成交路径。若未来研究真正的风险预算，需要单独的仓位/现金暴露执行研究，不能把评分缩放当成已经降低暴露。

## 标准验证与限制

固定候选标准验证采用 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；因训练未入选，bootstrap 状态为 `not_run_as_confirmation`。完整 24 条画像、选择协议和标准验证回执在结果 JSON。

ERP 是本地市场级重建代理；固定当前 283 股存在幸存者、重复选择和重建代理偏差。Observe：R758 的零增量不证明 ERP 无经济信息，只证明评分层缩放无法改变当前等权执行。观察集 v4 和 active 版本不变。

## 证据

- [冻结方案](2026-12-17-r758-erp-risk-budget-plan.md)。
- [预注册](../../data/factor_research/research/r758_erp_risk_budget_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r758_erp_risk_budget_result.json)与[结果 Markdown](../../data/factor_research/research/r758_erp_risk_budget_result.md)。
