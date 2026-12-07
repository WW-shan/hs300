# R617 新浪收盘 quote 构建日K与独立 OOS 首日观察（revision 3）

## 结论

- 研究合同结论：`watch_only`。
- 2026-12-07 最新观察状态：`observed_provisional`；计入独立 OOS：`True`。
- quote 日K门禁：`True`；v7 门禁：`True`。
- 未生成订单、纸面目标、active version 或生产配置。

## 冻结哈希

- R616 runner / prereg / result：`5269fa5c0374a50d969512eeab01db3b78d786f920a51d710a4de5c8738c13bf` / `ae53f41ee47ee5bc04fd5147121e7c13cf849d7cffbe49bf51fb2beeeb04ae0f` / `9380af99a30f9cbec5f3cd96df261d960c5029e12a88a93e895ac8136db777e2`
- R611 runner / prereg / result：`1602be3b04752812edb495a64703a9a427db5d866e745b7fe1dfff9c50c50017` / `63ae562de48588bf01078906c8574c7775ed8d1c3dc5f54257208e29f0652012` / `4927ff7c43079b5302aea2b9bb88e9255e04becd6bd51d70e32d611f6bc0cce9`
- R608 runner / prereg / result / spec：`716e57e7421fbb7cd364b05ca4fef65bc2be09e9feeb645cf9b3cfab829e1e9b` / `eeab3fb9a65fb6a0500b526a8dd94b0eed96a45e4300c1288d7291e27e478d67` / `851bb1ec2e8da4c0129b74c9c18cb6e923699e2fe5db70072b66665cc2e7d163` / `20a485fdb5a27c155527011108b2c030ac86c84dcb3fc3de28e774bae6270a50`
- v7 tree before / after：`4a398d28ef4819f988ebc5bca01568b4bdd9e949414bead4c96ea3036ee7c408` / `6b4b469f9c5835fad2d16dc3fe4e753c17d0f700678790b1d1ea50cfa9dd0316`
- R617 preregistration：`56ff8a98ecb93b88bb0b6d8435333dfac86123db29129d49b71513c251d42776`
- stop rules：`a53f1ca46a26fa9ebaac9852ab74529da5fd50d4bff8f8b4083040cc3c37e999`

## 新浪收盘 quote

- 来源：`sina_realtime_close_quote_provisional`；provisional：`True`；待 R618 历史复核。
- quote manifest sha256：`0ef7c1d855baf93ad57bd50ad54e438248ac003b3492db345f7faad1d634fdd2`。
- 请求 / 成功 / 失败：460 / 450 / 10；指数成功：1。
- quote stock / index / failures sha256：`b19bbf9a872f011de5a0b3b22d6b72a8d1e73b3147325848056b507d32c5eadc` / `a100b79b216ac5f8c4021416d8f416055f3878a9774b29e27e77df43a1d8ae3f` / `d2374bbbc50eeb0e799c61596e02da1d36fbc0a1d50bb560c3a42f1d68b38d3f`。

## 12-07 日K构建

- 日K构建状态：`sina_realtime_close_quote_provisional`；provisional_quote：`True`。
- kline_daily：450 行 / 8 列；sha256 `d5ec96881b78ec8b35e57bf5edfcd7fd75e349d3e5e7bd9db68a264ed6a4a459`。
- kline_daily_enriched：450 行 / 15 列；sha256 `ee229cdfa54e06d6336571c214534115a6c1728f24b9b13a86592ccbc073b5da`。
- 当前 300 成分覆盖：`300` / 300；缺失：`无`。
- 000300.SH close / prev_close / 日收益：`3994.1096` / `4005.7912` / `-0.002916178`。

## v7 分区验证

- 状态：`appended_and_verified`；gate：`True`。
- 12-07 分区：459 行 / 112 列；sha256 `6ef281d51a3794d759bb8196453fb9e18664d7127f32bf4b6601f0770e63e8c2`。
- 日度字段非空：37767 / 44064，比例 `0.85709423`。
- scan 45 天 cap：`True`。

## 观察结果

- record / revision：`c2fc2b17731b4173268db317e7ec55285b052891009bfbe449734a44c9e8451e` / `3`。
- 历史：revision 1=`data_gap`（R615），revision 2=`data_gap`（R616），最新 revision=`3`。
- 成分：as_of `2026-12-04`，count=`300`，is_pit=`False`，proxy=`True`。
- 目标数：10 / 10；行业 cap=3。
- 目标：002236.SZ, 000157.SZ, 601727.SH, 601456.SH, 601877.SH, 600690.SH, 601985.SH, 002352.SZ, 601607.SH, 000166.SZ。
- 官方 000300.SH 日收益：`-0.0029161282`。
- 2x NAV / 日超额 / 累计 / 滚动60日：`0.9994933196` / `0.0024094478` / `0.0024094478` / `null`。
- 3x NAV / 日超额 / 累计 / 滚动60日：`0.9988052957` / `0.0017214239` / `0.0017214239` / `null`。
- 数据失败项：无。

## 账本与停止条件

- 账本 records / head：7 / `c2fc2b17731b4173268db317e7ec55285b052891009bfbe449734a44c9e8451e`。
- 停止状态：`observing`；triggered=False；连续 data_gap=0。
- 有效独立 OOS 会话：1。

## 已知限制

- 2026-12-07 日K由新浪实时收盘 quote 构建，暂为 provisional_quote；必须由 R618 历史接口复核。
- AH premium 仍 blocked，沿用最后有效 scan 后不再捏造或前向填充。
- 2026-12-07 成分使用当前官方 300 名单的非严格 PIT 当前快照代理。
- 行业分类是冻结的当前映射，不是历史 PIT 行业版本。
- ETF 份额变化和北向日度因子在无 v7 源时可为 null。
- R617 是独立 OOS 第 1 日；单日记录不能确认收益、Sharpe 或可上线性。
- 不生成订单、纸面目标、active version 或生产配置。

## 不能推出的结论

- 不能把 provisional quote 日K当作已经由历史接口复核的最终日K。
- 不能把首日 watch_only 当作策略超额有效或可上线证据。
- 不能把 12-07 当前成分快照代理写成严格 PIT 成分。
- 不能补齐、前向填充或伪造 AH premium 与缺失的日度字段。
- 不能根据本轮生成订单或纸面目标。
