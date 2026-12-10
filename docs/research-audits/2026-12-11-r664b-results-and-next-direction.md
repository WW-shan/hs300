# R664B 结果、失败谱系与下一步方向

## 证据边界

- R664 完成 84 条新正式 + 12 条 base 复放，但在 Markdown 预算键处发布前失败；预注册、runner 和 attempt 字节保持不变。
- R664A 将已保存 manifest 绑定到 typed config、prepared signature 和真实项目只读 replay，修正 train-only 风险补偿选择；96 条 replay 后在布尔聚合处失败，无结果发布。
- R664B 仅修正布尔聚合，绑定 R664 与 R664A 的预注册/attempt；新增正式运行 0，确定性 replay 96，结果 SHA-256 `dba0728b16cc80e379c137d0eb6f9d8da7cf1bc0ff16ba6901305f39013263e5`。
- 所有结果 diagnostic-only，active=null，无订单、纸面目标、生产启用、联网采集、向前同步或定时任务。

## 结果摘要

| 变体 | full 2x 年化 | 年化超额 | MDD | validation 超额 |
| --- | ---: | ---: | ---: | ---: |
| base | 22.17% | 21.89% | -13.21% | -4.90% |
| price-delay raw | 19.46% | 19.15% | -15.62% | -4.28% |
| price-delay residual | 20.25% | 19.95% | -13.55% | -4.28% |
| core-earnings raw/residual | 21.57% | 21.28% | -15.25% | -5.60% |
| payables raw | 18.38% | 18.05% | -16.10% | -8.67% |
| payables residual | 19.62% | 19.31% | -16.13% | -8.67% |
| blend | 20.55% | 20.25% | -13.90% | -6.88% |

train 七个候选的平均增量超额、compounded incremental return 和最低折增量 Sharpe 全部不满足正值要求；eligible=[]，selected=null。无赢家不使用 validation 回选，不生成伪造 bootstrap 分布。候选仍保留为负知识，不根据单月或最低回撤删除。

## 研究转向

不再继续同一股票因子库的权重/残差/blend 后缀堆叠。下一项优先做单一信用利差市场状态的 PIT 与统计预检；若数据/控制变量或 train 条件收益不支持，直接保留负知识。任何组合 overlay 需独立预注册且最多一个固定变体，不搜索阈值/仓位。
