# R811 v9 PIT float-core 与 fund QoQ 正式比较

v8 是严格的 R807/R714 控制；v9 只改变指定原始扩展数据版本。
所有收益差异均按固定 R630 283 股池、冻结运行配置及逐项 formal evidence 披露。

## 预注册对照

| 对比 | 范围 | 说明 |
|---|---|---|
| `static13_cq_v9_pit` − `static13_cq_v8_ref` | v8 → v9 | 纯 PIT float_shares / active-bar LHB 数据修复影响 |
| `static13_cq_v9_pit_plus_fund_qoq_w0p05` − `static13_cq_v9_pit` | v9 + 0.05 QoQ | 固定高方向 fund_holding_ratio_chg_qoq_low 增量 |

## 结果

完整价格指数与官方全收益基准指标、36 个 run manifest 哈希及配对差异见结果 JSON 的 `runs` 与 `comparison_deltas`。
所有结论同时报告 `000300.SH` 的 `price_index_excess` 与官方 `H00300` 全收益超额，不把价格指数超额称为全收益超额。

## 标准验证与限制

- GBM：100 paths；约束通过：True
- 样本固定为 R630 当前 283 只成分，存在幸存者偏差；历史区间并非独立样本外验证。
- v8-v9 仅识别指定扩展数据版本间的输入修复影响，不能证明未观察数据或生产数据质量。
- fund_holding_ratio_chg_qoq_low 使用 v9 高方向横截面排名；它与其他因子的关系仍是组合级增量，不是孤立因果系数。
- 验证期和近期仅作预先声明的确认/披露，不用于回选参数；无参数网格搜索。
- 仅执行项目正式历史回测和合成 GBM 压力验证；不联网、不调度、不生成订单、不激活版本。
