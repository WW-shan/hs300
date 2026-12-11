# R672 低偏度储备组合诊断结果审计

## 不可变身份

- Runner `scripts/research_r672_skew_reserve_increment.py` SHA-256：
  `8a481c6c48aeb8732aae79f2bc15af3dfb4ff67b9a1e56ffa616053bd7bd77cd`。
- 预注册 SHA-256：`a2c2993fc46922cf7a7a28ce7673740c2222f41a74918ec0997aa35fad5bc30f`。
- 结果 SHA-256：`40c57f0919a40455c9835668196fb4af00e01ccffea683cdc83b5059f41bfa8b`；
  Markdown SHA-256：`eb6c9d808d99f64f03ea570fa70d4413d1589928a952feee7ccbc804db7520de`。
- Ledger sequence 338、`lr_25241ceedbfb99a8f8a4e7ca`。三张参数 PNG 均带 sidecar 并绑定该记录。
- R668 负知识补录 amendment SHA-256：
  `553fd7a4c1682ea9f8f441875104858e7b2120283c73ba2bfaa8cbfc5d2ba6ce`；
  Ledger sequence 339、`lr_6f447a8c6f24f72f0e4f0285`。原预注册/结果未改写。

结论 `diagnostic_only`，`selected_variant=null`，validation `not_run_as_confirmation`，
active=null。没有订单、纸面目标、生产启用、联网采集、向前 OOS 或定时任务。

## 执行与完整性

R672 固定 `ret_skew_20d low` 5% raw 与 5% ranked-core-residual 两个备择，完成
24 条新正式历史回测和 12 条 K7/R659A base replay。36 个 manifest 的 run_id、
SHA-256、saved/lookahead/execution-timing、typed config、窗口、成本、hs300=false、
score field 和交易约束全部通过。主代理独立重读 36 个 manifest 并重算三折选择，
与发布结果精确一致。

- 固定池 283、截止 `2026-11-05`、`historical_pit_claim=false`。
- raw/residual 全窗覆盖均为 1.0；基线分数重构最大绝对误差 0。
- raw 与 residual 分数数组不同，score digest 分别为
  `a2b595f…b29a` 与 `50cde64…b22f`；运行时适配没有把两变体拼成同一分数。
- 预注册未固定绑定 R668 result/preregistration。因预注册已冻结，另发 provenance
  amendment；该补录不改变任何数值、选择或输出策略。

## 三折选择

| variant | 平均增量年化超额 | 复合增量收益 | 平均增量 Sharpe | 最低折增量 Sharpe | 最差折 MDD | 资格 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| raw 0.05 | -2.340528pp | -8.808946% | -0.795058 | -0.977860 | -12.47% | 否 |
| residual 0.05 | -2.340528pp | -8.808946% | -0.795058 | -0.977860 | -12.47% | 否 |

两项收益资格均未满足，`eligible_points=[]`，Pareto 前沿为空。依冻结协议不得从
负收益点里选“最不差”者，因此没有 winner，validation 不进入确认，recent 只披露。

两个变体在 train 与 validation/recent 的独立回测结果完全相同，但 full 路径因
路径依赖略有差异。独立检查每日评分显示 raw/residual top10 平均重合 9.95/10、
top20 平均重合 19.92/20，top20 完全相同的日期占 92.79%。非证据 F1 replay 中，
两变体 stats 和 equity curve 相同，但每条成交的 `entry_score` 与原始成交列表不同，
证明变体已生效，只是选中的持仓集合相同。不能把两者的相同结果当作独立确认。

## 完整收益—风险画像

| 口径 | full 年化收益 | full 年化超额 | full MDD | train 年化超额 | validation 年化超额 | recent 年化超额 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| K7 base | 22.1701% | 21.8867% | -13.2072% | 33.4536% | -4.8973% | 9.5755% |
| raw 0.05 | 21.1076% | 20.8140% | -13.8197% | 31.1764% | -4.4559% | 7.0450% |
| residual 0.05 | 20.9326% | 20.6373% | -14.3733% | 31.1764% | -4.4559% | 7.0450% |

相对 base 的 full 增量年化超额为 raw -1.072727pp、residual -1.249470pp；
validation 增量均为 +0.441440pp，但绝对 validation 超额仍为 -4.455892%，且没有
train winner，不能称确认。recent 增量均为 -2.530586pp。两变体 full 2x/3x/5x
成本下均未超过 base；高 MDD、月度和集中度没有被当作独立否决条件，本轮淘汰依据
是 train 成本后收益增量为负。

## 独立复核与子代理

主代理独立重读 36 个 manifest；重算 mean/compound/min-Sharpe 与发布 selection
零差异。DeepSeek 最终审查未发现 P0/P1，指出 R668 lineage 固定哈希缺口和审计分类问题；
缺口以 amendment/ledger 补录关闭，冻结研究资产未改写。快速复审另确认 exact two
0.05 variants、收益优先资格、rank-core residual、no-zero-fill、fixed_283、
validation 双正确认和 no-output-policy；其 P3（root 参数、v8 别名、tautological
preflight）属于维护性/防御性提示，不改变本轮结果，留作下一次共享代码整理时处理。

## 后续

低偏度 raw/residual 同轴到此停止：不扩 high、60 日、0.10、blend、止损/持有期或
状态门控。保留 R249/R261/R663/R662/R663C/R664B/R668 负知识。下一轮应回到已有
收益与交易归因提出新的经济或持有机制，只做少量预注册备择，继续本地历史-only。

验证：R672 专注/联合测试通过；既有四项研究审计 0 errors；ledger 339 条、
fully_ok 237、unresolved=[]。最终全量后端为 `7955 passed, 12 skipped, 2 xfailed`，用时 1330.70 秒。
首次全量中的 6 个 R667 系列失败来自 2026-12-12 02:24 本地 current-members
缓存再次刷新为 `4d3c02a7…94a7`；只更新测试专用 observed hash 后，R667/R667A/
R667C 聚焦回归 `16 passed, 1 skipped`，随后全量通过。R672 正式回测发生在该缓存
刷新之前，并继续绑定固定 283 prepared matrix，不受当前 300 只缓存影响。
