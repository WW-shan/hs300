# R668 营收增长固定小权重 K7 增量诊断设计

## 目标与证据边界

R667C 只证明 `revenue_yoy_latest` 的 low 方向在当前 K7 控制下满足 20/60 日
train-only watch 预检，未证明任何组合收益。R668 是该结果允许的唯一下一轮组合诊断，
不是新因子发现，不是生产 alpha 或自动调权。只读截至 2026-11-05 的既有本地历史数据，
固定当前 283 只成分，继续披露幸存者偏差；无联网、采集、同步、定时、订单、纸面目标或生产启用。

## 冻结对象与排除

- 唯一字段：`revenue_yoy_latest`，方向 `low`，定义指纹
  `sha256:d9e80feca5408579aedcdc064cb9773beca6fab4689b5f707a332352ad12d6cc`。
- 定义指纹和 R661A/R667C 源结果/预注册/Markdown/runner 字节逐字绑定。
- 基线固定为 R659A p10/c3 执行与 R657A K7 cash-quality 0.25 prepared score。
- 排除 `management_expense_ratio_ttm_low`、`net_profit_yoy_latest`、`dividend_yield_latest`
  和其他增长/财务同族；不借改名或不同期限包装同轴。
- 保留 R412/R422/P8/R547/R548 历史负知识及 R667C validation/recent 负值；
  这些披露不回选方向、不阻止本轮固定诊断，也不得从结果中删除。

## 两个固定变体与执行预算

| variant | 候选用法 | 总权重 |
| --- | --- | ---: |
| `revenue_growth_raw_w0p05` | 每日有效值按 R635/R652A `high=(rank_average-1)/(n-1)`、`low=1-high` 排名一次 | 0.05 |
| `revenue_growth_residual_w0p05` | 上述方向 rank 对 `core_score/100` 逐日带截距 OLS 残差再 rank | 0.05 |

null/NaN 不填零，候选缺失时评分分子和分母均跳过；low 方向不是负股票仓位。
有效横截面不足 30 保持 null；并列使用 average rank。该定义不能用 `rank/n` 替代。
不使用负权重、做空或杠杆。残差横截面不足保持 null。无 raw blend、权重网格、
期限网格或状态门控；raw 与 residual 是两个预注册备择而非事后扩样理由。

每变体 12 条正式历史回测：F1/F2/F3 2x，full 2x/3x/5x，train/validation/recent
2x/3x；合计新增 24 条。复用并确定性 replay 12 条基线，不能把 replay 冒充新正式证据。
固定 `top_rank=20`、`hold=60`、`stop=-0.12`、`equal`、`open_t+1`、无杠杆、
`max_exposure=1.0`、p10/c3；所有新 manifest 必须 saved/lookahead-passed/execution-timing-passed。

## 选择、风险收益与负知识

仅用 F1/F2/F3 2x 的 candidate-minus-base 增量选择；逐点 Pareto 保留收益和风险不同
权衡，不在事后用 full/recent 排序。R668 使用独立、唯一 canonical 选择协议：
平均折内年化超额增量 >0、复合增量收益 >0、最低折内增量 Sharpe >0，缺失不作零；
先在所有点执行资格判断，再在合格点按 `(mean incremental annual excess,
min incremental Sharpe, worst-fold MDD)` 构造 risk-return Pareto（均最大化）。
在合格前沿中依次最大化 mean incremental excess、min incremental Sharpe、
compounded incremental return、mean incremental Sharpe，最后以冻结 variant 顺序打破平局。
不得用 return-only frontier 提前删除候选，也不声称沿用 R664B 参数/gates 不一致的旧合同。
无赢家则 `selected_variant=null`，validation 为 `not_run_as_confirmation`，完整网格只作
诊断披露；`not_run` 指没有实际运行的情形。不得复用 R664 冻结实现中的
return-only 预筛，也不得复用 R664B `parameters`/`gates` 不一致的旧选择合同。
有 train winner 时 validation 只作确认，recent 只披露；不能回选另一变体。

至少报告 full/train/validation/recent 的绝对/年化超额收益、累计超额、Sharpe、
excess Sharpe、Sortino、Calmar、MDD、跟踪误差、平均盈亏比、profit factor、胜率、
上行/下行捕获、2x/3x 成本与 full 5x 压力。月度、单窗回撤、bootstrap、集中度不能
独立否决；真正淘汰依据是成本后收益未补偿风险、不可交易/前视或证据缺失。
标准参数 MC 使用 frozen two-variant grid、真实权益曲线 moving-block bootstrap 和
参数路径/Pareto/bootstrap 图；GBM 不冒充该真实组合的历史 alpha 证据。

因子集新增 v8 research-only watch 分支，parent=v4；v1–v7、watch head v4 与
active=null 不改。成员证据绑定 R661A、R667C 与候选血缘审计。

canonical protocol 同时写入 `parameters.selection_protocol` 与 `gates.selection_protocol`，
两者必须逐字段相等并绑定同一 SHA-256；result selection/gate 使用同一协议哈希，
frontier 字段与 metrics 完全一致。24 条新回测只能经 `run_with_evidence()` 与
`require_formal_evidence()`，保存 manifest SHA-256、run_id 和 typed config 检查；
12 条 base replay 的检查集必须非空且逐项精确匹配，不能冒充新正式证据。

## 执行、失败与复核

1. 先写字段/方向/残差/null、唯一变体、执行预算和 fail-closed 的失败测试；再实现独立
   `scripts/research_r668_revenue_growth_increment.py`，复用 R664 的真实项目链但
   不修改其已冻结字节。注册脚本、因子集、runner 与测试单独审查。
2. dry/design 只能验证定义与绑定，不读取组合收益。独立 DeepSeek 审查血缘、方向和
   选择协议后，冻结预注册和 sidecar。冻结后 runner/输入改变 fail-closed，不能原地改字节。
3. preflight、基线与候选非证据 replay 全部通过后才运行冻结网格。失败保存不可变
   attempt/observed manifest，保留负知识，不用 recovery 后缀反复调整科学设计。
4. 主代理独立复算 train 选择、至少一条新正式和基线 replay；DeepSeek 独立审查最终
   JSON/Markdown/ledger/因子集。运行聚焦 pytest、Ruff、合同/conformance/ledger/资产
   审计与 diff 检查；每阶段 DCO 提交并推送，所有子代理结束后才汇报完成。
