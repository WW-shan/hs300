# R814 v9 strict-past R775 与 asset turnover 正式比较

固定比较 `strict_past_r775_v9_pit` − `static13_cq_v9_pit` 与 `static13_cq_v9_pit_plus_asset_turnover_w0p05` − `static13_cq_v9_pit`。
所有收益差异按冻结的 R630 283 股池、项目正式回测证据及固定运行网格披露。

## 基准口径

同时报告 `000300.SH` 的 `price_index_excess` 和官方 `H00300` 全收益超额。
价格指数超额不代表全收益超额。完整 36 个 run manifest 哈希见结果 JSON。

## 验证与限制

- GBM：100 paths；约束通过：True
- 样本固定为 R630 当前 283 只成分，存在幸存者偏差；历史区间并非独立样本外验证。
- R775 宏观门控仅使用 v9 市场因子和严格过去 252 个有限观测；分数复原不证明生产数据质量。
- 资产周转率按本地 PIT 财报构造，缺失时保留 v9 静态对照分数；增量是组合级结果而非孤立因果系数。
- 参数、权重、股票池和窗口均固定；validation/recent/full 只确认或披露，不回选参数。
- 仅执行项目正式历史回测和合成 GBM 压力验证；不联网、不调度、不生成订单、不激活版本。
