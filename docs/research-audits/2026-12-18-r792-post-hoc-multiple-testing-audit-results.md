# R792 R775 多重检验事后审计结果

## 结论

R792 在单一 `frozen_full_2x_result_variants` 试验族（N=82）上重算日频 DSR。R775 的 full 2x 基线仍为年化 **23.01%**、最大回撤 **−14.34%**、Sharpe **1.46**、Calmar **1.60**；抽样离散度 DSR 为 **0.7135**，观测族离散度 DSR 为 **0.9944**。这不构成统计支持：前者显示在 82 个同族候选的近似独立试验惩罚下，Sharpe 仍可能由选择偏差解释；后者使用相关性很高的同族离散度，只能作敏感性披露。

R791 已冻结的 `0.45/0.55`、`0.55/0.45` 两个固定权重敏感性在 full 2x 下曲线、年化、回撤和 Calmar 均与 50/50 相同；只有成交哈希随评分排序的并列处理路径变化。结果只能说明该固定样本上的排序在 ±5pp 扰动下未改变成交净值，不能说明更宽权重范围、独立样本或前向 OOS 稳健。

- 结果：`data/factor_research/research/r792_post_hoc_multiple_testing_audit_result.json`（SHA-256 `314b35a9c9d9fd985533ea840525fcf36abbd562b61d9d57593222c2eaad7f0d`）
- 预注册：`data/factor_research/research/r792_post_hoc_multiple_testing_audit_preregistration.json`（SHA-256 `479b902800deeb83fa58f5ac6a163773b50c2507bfe2c5f96a91ce70b649ecc5`）
- 台账：#484 `lr_b969fa4b4e21880c5865f18d`
- 新回测：2 条 full 2x 固定权重扰动；1 条 50/50 确定性重放；新 run_id 2 条（重放不创建新 run）
- 结论状态：`diagnostic_only`；`active_version=null`，R775 仍为训练入选、验证未确认，R714 仍是唯一当前对照。

## 证据链与流程

R792 先执行纯设计，冻结预注册并推送，然后在运行入口先校验预注册、runner/test/plan、R791/R775/R769/R768 结果、trial registry、台账前缀、矩阵几何和运行时文件。任一漂移均不进入回测。R791 原始结果保留但已追加失效（invalidation）记录，不能用于晋级、否决或独立确认。

## 限制

- 这是 R791 流程失效后的 post-hoc diagnostic，不是独立 OOS、验证确认或可晋升结论。
- 固定当前 R630 283 只股票；结果必须标记 `current_constituent_research`。R790 测得固定池相对历史全成员等权约有 **+5.56pp/年** 的正向幸存者偏差。
- 超额基准为 `000300.SH` 价格指数 close，不是官方全收益指数；所有超额必须标记 `price_index_excess`。
- 试验族是从本地冻结结果 JSON 抽取的候选变体，候选之间并非独立；DSR 是近似统计披露，不是精确 p 值。
- 45/55、55/45 不参与选择，不扩展其他权重、窗口、方向或执行参数。
- 未联网、未采集、未创建定时任务、未加杠杆、未做空、未生成订单或纸面目标。
