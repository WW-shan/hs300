# R611 影子观察每日增量扩展数据管线

## 结论

- 合同结论：`watch_only`。R611 只验证每日增量数据与影子观察基础设施，不是收益确认。
- 未生成订单、纸面目标、active version 或生产配置。

## v7 数据集

- config_id：`alt_hs300_v7_daily_2026_12_07`。
- tree_sha256：`4a398d28ef4819f988ebc5bca01568b4bdd9e949414bead4c96ea3036ee7c408`。
- config_sha256：`cfb9b88b1ca7fea1ec72986431b8b164cea5483c82ae2507ed5000a93a5d2bc9`。
- 分区数：2164；历史硬链：2162；新增日期：2026-12-03, 2026-12-04。
- v5 前缀一致性：`0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952` == `0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952`。

## 字段分类

- 日度可增量字段：96。
- scan 依赖字段：15。
- v7 新日期的日度零覆盖字段：etf_share_chg_1m, etf_share_chg_3m, northbound_net_buy_20d。
- scan cap 规则：通过（有效日 + 45 天）。

## 2026-12-04 观察

- 状态：`observed`；计入 forward OOS：`False`。
- 观察日：`2026-12-04`；选中目标数：10；因子覆盖：0.99666667。
- record_sha256：`3a233d335042030a2e31c1079e607a9ef5cd49a44e6b6b31928714dd1e7a0083`。
- 账本 records/head：4 / `3a233d335042030a2e31c1079e607a9ef5cd49a44e6b6b31928714dd1e7a0083`。
- 宏观 missing/stale：ah_premium_chg_1m, ah_premium_z / ah_premium_chg_1m, ah_premium_z。

## 不能推出的结论

- 不能把本轮 watch_only 当作未来超额或策略可上线的证据。
- 不能把月度 scan 的 cap 内沿用误写成月末数据已经更新。
- 不能把 2026-12-04 的 observed 记录计入 2026-12-07 才开始的 forward OOS。
- 不能忽略 AH premium 仍 blocked、v7 只是每日增量版本而非全量重建。
