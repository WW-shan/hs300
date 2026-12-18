# R801A 历史成员补价后的幸存者偏差方法敏感性计划

本轮是 `diagnostic_simulation`。研究问题是：加入 R797 冻结的历史成员补价后，R790 固定当前池与历史成员等权收益 proxy 的差异有多大。本轮仅解释历史方法敏感性，不改变 R714/R775/R794 的研究状态。

## 已见结果与研究身份

R801 初算数字已在 R801A 冻结前被看见：当前固定池年化约 14.48%、历史全成员约 4.96%、差约 9.52pp/年。这些数字只记录已见信息，不作为 R801A 的验收目标；R801A 不是盲测、独立确认、前向 OOS 或新 alpha 证据。R801 原 runner、草稿预注册和失效记录保留原字节，不能被本轮追溯修复。

R801A 使用同日成员与有价者日收益均值，属于 gross 等权诊断 proxy，不经过项目组合撮合链。没有选参、因子方向选择、权重搜索或候选晋升；不创建正式回测 run ID。GBM 与参数 Monte Carlo 均按诊断无路径选择、无参数选择记为不适用。

## 当前冻结资产与补充绑定

- Runner：[research_r801a_survivorship_price_recheck.py](../../scripts/research_r801a_survivorship_price_recheck.py)，SHA-256 `374e73a70dd6fb51b1ec548afc4799d7a6b2f2d0b00b13e3d6df1ade87246824`。
- 预注册：[r801a_survivorship_price_recheck_preregistration.json](../../data/factor_research/research/r801a_survivorship_price_recheck_preregistration.json)，SHA-256 `c315656327a793c89f23e7d1936a92c3bd21522bd400ec179ee5947206f2c912`。
- 测试：[test_research_r801a_survivorship_price_recheck.py](../../backend/tests/test_research_r801a_survivorship_price_recheck.py)，SHA-256 `558fc00d4ed111a95c24e713bfc8dbf24deb27d6d027539c7368b443156979f5`。

首次冻结发生时，本计划与测试未进入预注册 `input_hashes`。原预注册的 `parameters.plan` 记载了当时尚不存在的 `docs/research-audits/2026-12-19-r801a_survivorship_price_recheck-plan.md`；该 underscore 路径继续保持不存在。本文件使用独立的 hyphen 路径，不能被描述为首次冻结前已绑定的计划，也不修改 runner 或预注册来补写这一事实。

根代理须在运行前另行发布不可覆盖的 `input_binding` JSON/Markdown 及 sidecar，引用本计划、测试、原 runner、原预注册和真实输入文件的 SHA-256，并绑定合并价格内容与共同收益轴。此补充绑定沿用同一 R801A 身份，独立记录首次冻结缺项。它是根代理的运行前后核验要求，尚不是冻结 runner 内建的新增检查。

补充绑定必须在收益计算前、计算后和发布前逐项核对实际文件与内容：R381 membership、R630 result、R790 result、R797 supplement 与 manifest、R801 原草稿预注册、R801A runner/test/本计划、R801A 预注册与相应 sidecar，以及合并 `symbol/date/close` 和共同收益轴。任一文件缺失、哈希变化、sidecar 不符或内容绑定变化即停止发布，追加失败记录；不静默重冻或覆盖原件。

## 输入与日期口径

研究窗口固定为 `2022-05-05 .. 2026-11-05`。历史成员来自 R381 `daily_snapshots.parquet`；当前 283 只来自 R630 冻结结果。R381 为 `reconstruction_proxy`，`query_date` 没有可核验的盘前公开时点，不声称严格历史 vintage。

价格采用本地 enriched close 与 R797 supplement。凡 supplement 覆盖的 symbol，整体采用该补齐序列，不拼接同一 symbol 的不同复权锚；其余 symbol 使用 enriched。R797 是 Tencent hfq 重锚 qfq 等价序列，与本地复权链可能有口径和取整差异。输入文件哈希之外，预注册还绑定实际合并后的 `symbol/date/close` canonical SHA，以覆盖 enriched 内容变化。

- 合并价格：422 symbols、456,330 rows，内容 SHA-256 `5d3bf45f36845c675d4527d817d42cf5ecefefc93fb678df0c042734a2604395`。
- 成员日期 1,093 个、价格日期 1,094 个、相邻可用价格收益日期 1,093 个；四组仅使用共同实际收益轴的 1,092 日。
- 共同收益轴 SHA-256 `58677ff1934a3483f1ccb5488a10ade2c9adf132b7a4eaeaee581086e2e53e04`；`2022-05-05` 没有前一价格收益，额外价格收益日期 `2026-10-15` 没有对应成员，两者均不进入共同收益轴。

## 四组覆盖

以下覆盖直接引用当前预注册的设计检查，只统计共同收益轴，不计算收益画像。expected/valid/missing 是成员日记录数，effective n 是当日实际进入均值的标的数；gap pairs 是前一可用价格日期不等于前一成员交易日的有效价格对数。

| 组别 | 定义 | expected | valid | missing | effective n 最小/最大 | gap pairs |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `historical_all` | R381 同日全部历史成员 | 327,600 | 327,240 | 360 | 296 / 300 | 34 |
| `historical_current_intersection` | 同日历史成员与 R630 当前池交集 | 265,903 | 265,687 | 216 | 208 / 283 | 26 |
| `current_fixed` | R630 固定当前 283 只 | 309,036 | 308,722 | 314 | 281 / 283 | 46 |
| `historical_only` | 同日历史成员中不属于当前池的股票 | 61,697 | 61,553 | 144 | 16 / 91 | 8 |

缺价记录从当日分母剔除，剩余有价者重分配等权；不填零。价格间断使用该股票相邻可用 close 的累计变动，不把它解释为单个交易日可成交回报。没有建模停牌现金、退市终值、复牌成交、成交容量或调仓成交约束；这些限制可能影响偏差的量级和方向。

## 执行与披露

`--design-check` 和 `--freeze-preregistration` 仅准备定义、覆盖和输入绑定，不计算收益画像。`preflight()` 先校验预注册与源文件字节，再加载数据并核对合并价格及设计绑定；收益只在 `--run` 的 `build()` 阶段计算。原预注册已冻结，本次补计划不重复冻结。

运行结果应同时披露四组 gross 年化收益、累计收益、MDD、Sharpe、观测日与覆盖，并报告 `current_fixed - historical_all` 及 `current_fixed - historical_current_intersection` 的年化差。所有方向均接受，不以结果接近 R790 或 R801 初算为通过条件，不根据结果改样本、日期、成员时点或缺失规则。

本轮无手续费、滑点或冲击成本模型。2x/3x/5x 标签的 multiplier 均为 `1.0`，状态为 `not_applicable_gross_no_cost_model`，不得解释为成本压力已经通过或成本后超额。结果通过现有 `ResearchResultEnvelope` 与 `publish_research_artifacts` 追加发布 JSON/Markdown、sidecar 和 ResearchLedger；根代理须先完成独立补充绑定及其实际核验。

本轮只使用已冻结本地历史输入，不联网、不向前采集、不扩展截止日、不创建定时任务、不产生订单或纸面目标。`active_version=null`、`orders_generated=false`、`paper_target_generated=false`、`production_enabled=false`。任何历史价格补齐都不能替代独立前向 OOS。
