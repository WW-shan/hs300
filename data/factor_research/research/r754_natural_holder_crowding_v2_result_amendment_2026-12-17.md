# R754 v2 结果 Markdown 盈亏比显示 amendment

冻结的 `r754_natural_holder_crowding_v2_result.md` 中“盈亏比”显示为 `unknown`，原因是发布报告使用了不存在的 profile 键 `average_profit_loss_ratio`。结果 JSON 的 profile 实际使用 `avg_win_loss_ratio`，且 JSON 是冻结结果的权威证据。

本 amendment 不修改原结果 JSON、结果 Markdown、预注册或 runner 字节。原结果哈希不变；本文件仅补录显示口径，供后续阅读与审计引用。

| 指标 | 口径 |
| --- | --- |
| 盈亏比 | `avg_win_loss_ratio = avg_win / abs(avg_loss)` |
| 利润因子 | `profit_factor` |
| 胜率 | `win_rate` |

24 条正式路径的完整风险画像、上下行捕获、跟踪误差和交易数仍以 `r754_natural_holder_crowding_v2_result.json` 为准。
