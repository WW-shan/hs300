# R667 冻结前独立审查与主代理裁定

## 范围与来源

- 研究设计：`docs/superpowers/specs/2026-12-11-r667-medium-horizon-financial-increment.md`。
- 血缘审查：DeepSeek `r667_plaintext_research_review`，只读；无真实统计、回测或文件修改。
- 统计审查：DeepSeek `r667_pre_freeze_stats_review`，首轮发现两个 P1，修复后原审查者复核关闭。
- 实现：DeepSeek `r667_stats_implementer`；主代理实现主 runner 并独立跑联合测试。
- 三个初始代理曾遭遇上游 `502 Bad Gateway`，不作为完成或审查证据；缩小任务后重试才取得结果。

## 血缘与方向

R661A result SHA-256 `972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6`
只含 5 日 K7 双残差 partial IC；R667 检验 20/60 日，是新口径而非新因子。管理费用率
`high` 是 R661A train 的弱 falsification 假设（partial IC 0.010831、NW t 0.962742），
不得因 R393/R429 的冲突旧证据或新 validation/recent 再改向；营收增长 `low` 为 train
固定反向（0.016925、1.664676），旧 high 方向负证据保留。`ext_alt_hs300_management_expense_ratio_4q_low`
不是第二候选，禁止把同轴变体重复计数。

| 源结果 | SHA-256 | 用途 |
| --- | --- | --- |
| P8 | `455f47d61e0e708b917d3fe44a28d11896f8b5568c145b469729b1498a82fa9a` | 营收增长旧 5 日增量负知识 |
| R393 | `310b8815949f1a9db0fe568c1035a2a148dc48eba1802c3c2a6419674d0a7f2b` | 管理费用率旧统计 |
| R412 | `d72b74c3e8c6830b1d6772e1526c24c3952e05fbfc0708817fb437b3887e90dd` | 营收增长旧基线 |
| R422 | `71ef3aa048fcf4d85f28ffe2955303a3510e6a4c18272a6d578d06883bd02d20` | 营收增长旧 20/60 raw/中性结果 |
| R429 | `c754f7eaa53fcc8e6e6e5018135df43bf63082546b4d0561d61381f77d80c672` | 管理费用率旧多期限结果 |
| R547 | `16d8e02c680f8cd25d1d21cd701416d4dfd357f44172f7330ba1e4e138325195` | 两轴组合负知识 |
| R548 | `e04c9007eceefc6f4a2f59b9491a40a9de95c7234eb93ee1e71a415c9d017154` | 两轴多期限组合负知识 |

P8 不含管理费用率，主代理已删除该错误归属。两个 base 因子在 R661A 均 `pit_status=verified`、
`future_data_status=clear`、`lookahead_blocked=false`，没有 PIT 硬阻断。R661A 后
current-members 元数据及 kline-partition、extension-loader、research-contract 三个运行时文件
变化，必须显式记录 current observation，不能声称完整旧输入复现。

## 两个 P1 及关闭证据

1. 初版按每股行数 `shift(-h)`，停牌/缺行会改变期限。修复为 panel 全局唯一日期历的第
   h 个 session，再按 symbol+目标日 join close；目标日缺行或价格缺失、非正、非有限时，
   label 与 label_end 同时 null，不顺延。新增中间缺行、目标缺行、无效价格、全局 gap 测试。
2. 初版 gate/排序误用 round6。修复为保留 `directional_mean_raw` 和 `nw_t_directional_raw`，
   gate/排序使用原值，展示值另行舍入。新增 0.9999994/0.9999996/1.0、微小正均值与 raw 排序测试。

原审查者复核结论：两个 P1 均关闭，未发现新 P0/P1；独立执行 helper `24 passed`。
主代理联合 helper/主 runner 测试 `31 passed, 1 skipped`，唯一 skip 是尚未冻结时按设计
不执行的 frozen roundtrip。Ruff 与 diff whitespace 检查通过。

## 冻结裁定

主代理接受“已有轴的新口径复验”，允许在上述修复、血缘披露和固定四个检验下进入预注册。
R667 不执行新组合回测，不产生收益或盈亏比结论。watch candidate 至多一个，且只能另行
预注册固定小权重组合诊断。无向前采集、行情同步、定时任务、订单、纸面目标或生产启用。
