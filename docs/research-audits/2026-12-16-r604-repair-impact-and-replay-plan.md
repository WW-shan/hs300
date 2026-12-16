# R604 修复影响与配对重放计划

日期：2026-12-16。状态：只读核验与计划；未运行 IC、收益或回测。

## 冻结来源与原结论

以下文件本轮按实际字节计算 SHA-256，JSON 的同名 sidecar 均匹配。

| 来源 | SHA-256 |
| --- | --- |
| [R604 result](../../data/factor_research/research/r604_cash_flow_composition_screen_result.json) | `c74a775becd9403c86b85cbf6b039eeb9629aada29690e12aa1fe42577ce3c15` |
| [R604 preregistration](../../data/factor_research/research/r604_cash_flow_composition_screen_preregistration.json) | `e3802375717c801cb7ba5dac67e905b828fba5f4c4b929f99e01c12199f10b45` |
| [R604 runner](../../scripts/research_r604_cash_flow_composition_screen.py) | `878081bd434ba4b0a498ad32d7243f41f658ab5dc404940c857bd7d0c9b40de1` |

台账来源是 [records.jsonl 第 250 行](../../data/factor_research/ledger/records.jsonl#L250)：`sequence=250`、`record_id=lr_9d450b0dda5e42e18dd0fbff`、`recorded_at=2026-12-06T10:56:04Z`、`operation=r604_cash_flow_composition_screen_published`，记录哈希为 `9d450b0dda5e42e18dd0fbffe1c203249afa16d596794aa8f14b026d213d27b1`。`input_fingerprints` 绑定上述三项哈希；verdict 为 `rejected`。[2026-12-15 台账证据审计](../../data/factor_research/research/research_ledger_evidence_audit_2026-12-15.json#L9553)也列出同一记录，result/Markdown 状态为 `match`。

冻结 result 的 `metrics.inputs.factor_panel_symbols=301`，因子面板为 272,893 行、1,093 日，三个候选均无入选者。下文的 283 股配对是同一输入下两套实现的差异比较；它改变了原 R604 样本，不能称为旧 301 股研究的同条件复现，也不能直接用统计差值解释修复收益。

## 共享修复尚未覆盖的 runner 路径

[阶段 02](2026-12-15-financial-period-order.md)与[阶段 03](2026-12-15-financial-ttm.md)修的是共享 `fundamentals.py` 的报告期选择、TTM 与可见日期。旧模块 SHA-256 为 `1cced56d0a7373ae1828486bd4879723c3bf5426af5a43a3ccd64d41e9bc6817`，当前为 `538663ba5cf05ad7519ec9e0f5d55bf155d883c6011994b13982ccfb876614de`。R604 仅导入共享 `_pit_expr`、`_quarterly_flow`（[第 37 行](../../scripts/research_r604_cash_flow_composition_screen.py#L37)）；没有调用共享的 `_derive_ttm_factors` 或 `_latest_effective_snapshot`，不能把共享测试结果推广到 R604。两个导入函数在上述旧版和当前版的相关实现保持一致。

待处理与测试点如下；代码条件已经查明，实际受影响数量和方向仍未知。

- **报告期与空值**：[R604 `_attach_asof` 第 619 行](../../scripts/research_r604_cash_flow_composition_screen.py#L619)先过滤空值，再只保留 symbol/effective/value，丢失 `period_end`。晚到旧报告可覆盖较新报告，最新报告缺值时会继续沿用旧值；同生效日也未明确按最新报告期裁决。新实现应沿用[共享选期规则](../../backend/app/backtest/fundamentals.py#L923)，保留报告期及最新空值，不让旧期回退覆盖。测试延迟年报晚于次年 Q1、同日多报告、最新空值、同报告期修订、乱序、多股票及严格晚于公告日才可用的边界。
- **TTM 依赖日期**：[R604 第 603 行](../../scripts/research_r604_cash_flow_composition_screen.py#L603)只取四行 `_effective` 的最大值。窗口首季若不是 Q1，差分还使用窗口前一期累计值，其日期没有纳入；[共享 `_flow_announcement`](../../backend/app/backtest/fundamentals.py#L379)已显式考虑该依赖。测试前一期晚披露、现金流三分量不同日、资产负债表晚到，以及 metrics 每股现金流的同类边界；逐项验证使用日期不早于任一实际依赖。
- **四季跨度**：[R604 第 587 行](../../scripts/research_r604_cash_flow_composition_screen.py#L587)将四项非空与 `period_index - shift(4) == 4` 绑定，多要求一行。对从 Q1 开始且恰有 Q1–Q4 的四季窗口，应评估是否被不必要地置空；共享[第 405 行](../../backend/app/backtest/fundamentals.py#L405)用 `shift(3)` 验证四季跨度，并另管同比依赖。测试 Q1 起始四季、首季非 Q1 所需前期累计值、跨年缺 Q4、缺 Q3、单一现金流分量缺值，防止为了补覆盖而跨缺口凑数。

原始财报是保留最后修订的快照，[R604 第 567 行](../../scripts/research_r604_cash_flow_composition_screen.py#L567)也按 symbol/period_end 留最后版本。法定截止日回退和严格 T+1 不能消除修订或 vintage 偏差；本次计划不声称修复这一数据限制。

## R630 固定 283 股与数据绑定

名单直接取冻结 [R630 result](../../data/factor_research/research/r630_fixed_current_universe_evaluation_result.json)的 `metrics.universe.selected_symbols`，不从现行成分缓存重新选池。R630 result SHA-256 为 `76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b`；[preregistration](../../data/factor_research/research/r630_fixed_current_universe_evaluation_preregistration.json)为 `2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da`。两项 sidecar 本轮均匹配。

| 冻结字段或输入路径 | 绑定 SHA-256 |
| --- | --- |
| `metrics.universe.selected_symbols`：283 股，逐项 UTF-8 后加 NUL 求摘要 | `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1` |
| `metrics.universe.coverage_table`：完整 300 股筛选表的规范 JSON | `258b1db360b292031933b0cec9539cfc42b8ec2074f1936884619b16abbfe3af` |
| `metrics.universe.excluded`：17 股排除表的规范 JSON | `102b33b10e37df346280f8aacd8e15e4775fcf00b85ef599e92ce826f2b90210` |
| `data/kline_daily_enriched`：R630 full 加载窗 2022-01-05..2026-11-05 的树摘要 | `b5f7ebaf1eefb5e24bdd636a0aadff6938047654e9ffc75ce99e1efb003a1e98` |
| `data/factor_research/research/r526_unified_pit_bundle_window/industry_history.parquet` | `4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f` |
| `data/financials/cash_flow/part.parquet` | `f34a3365dd92713d91a007b784b9ac8cd266cc7e7d19b5ab1df75a82381e3b5b` |
| `data/financials/balance_sheet/part.parquet` | `9253a260bb045c37c0409617bdb3082624e7f21f253d35a147036e5eeac47283` |
| `data/financials/metrics/part.parquet` | `d458c82807fbd0957344021930ba065b478dae78d7bb17a6aea9e4cab4757886` |

前三项是 R630 内嵌数组的摘要，不是独立文件 SHA；本轮只读复算三个数组摘要均与登记值匹配。摘要算法见 [R630 第 291 行](../../scripts/research_r630_fixed_current_universe_evaluation.py#L291)，规范 JSON 为 `ensure_ascii=False, sort_keys=True, separators=(',', ':')`。行业与三张财报的文件哈希本轮已核验；行情树值来自 R630 冻结绑定，本轮没有重扫行情树或重建面板。

R630 原规则是从当时 300 股中按 2022-01-05..2024-12-31 的 725 日覆盖率至少 95% 选出 283 股（297 股有任意行情）。其 `data/hs300/current_members.json` 冻结文件哈希为 `10249d5ed94ffd03fb2802013bf22da35ff2bb2300d478c3da606fa285403139`；本轮该路径实际哈希为 `bf2de7600237c89349980da6a1b475eff40d13b5cabced4fee7411eee2b2e500`，已经不同。因此后续必须使用上述 result 内冻结名单，不能调用现缓存重新选池后仍声称复用了 R630 输入。283 股是固定当前成分样本，保留幸存者偏差，不是历史成分还原。

## 配对执行与判定边界

1. 后续独立轮次先绑定上述冻结名单和两侧相同的财报、行业、价格、交易日及加载期；保存实际输入清单和新旧代码哈希。原 R604 runner/result/prereg/sidecar 保持冻结，新实现另建轮次，不覆盖旧字节。
2. 先完成上述合成边界测试及独立季度参考。将四季单季流量、实际依赖日期、选中报告期与缺失位置逐项比较，确认口径后再映射至 2022-05-05..2026-11-05 的同一日频网格。加载与 warm-up 输入需在两侧相同且另行完整绑定；R604 原 `LOAD_START=2019-01-01` 不能冒称已被上述 R630 2022 年起的树摘要覆盖。两侧仅改变报告期、TTM 与其依赖日期实现。
3. 配对报告按因子列出值改变/空值改变的股票季与股票日数量、首个差异、例证、所选报告期及生效日。日频沿[阶段 02](2026-12-15-financial-period-order.md)的 float32、`rtol=1e-6, atol=1e-8, equal_nan=True` 比较。不得将不同样本或价格变化解释为实现修复效果；哈希、日历或样本不一致时记不可判定。
4. 此配对只回答计算影响，不决定因子收益准入。若后续需要 IC/组合增量，须先独立冻结该研究的预注册与 sidecar，再按[现行研究标准 §1.2–1.4](../research-standard.md)运行；当前组合对照为 R714。不得把原 R604 的 stable7 对照或旧筛选门槛默认沿用为当前组合准入。

原 R604 预注册门槛仅用于准确解释旧 `rejected`：coverage≥0.75、有效日≥500、截面中位数≥30、train IC≥0.005、train NW20 单侧 p≤0.20、validation IC 为正且同向、train 增量为正、增量 NW5 p≤0.20、三候选 BH q≤0.20、对 R578/stable7 相关≤0.85、train/validation 中性化 IC 为正，recent 只披露。旧 result 的无入选结论保持原样。新收益研究按当前 train 收益增量与风险补偿选择、validation 只确认、recent 只披露；旧 p/q 或统计筛选失败不作为组合的一票否决。

尚未知：新实现的实际差异数量、修复效果、IC 或收益影响；R630 行情树在执行时是否仍匹配也待预注册前核验。本轮只完成文件/字段/代码与哈希核验，没有实施修复、运行测试或生成研究结果。

## R91 独立附录：既有探针与本轮缓存盘点

既有探针文件为 [r91_contract_win_probe.json](../../data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r91_contract_win_probe.json)，实际文件 SHA-256 为 `9fc77df92573c3a066d5689f00de10d56439b2f1ed27cc3077559eae1acc2a51`，同名 sidecar 本轮匹配。文件记录 `source_ok=true`、`structure_ok=false`、`D1=false`，decision 为 `data gap or insufficient breadth; do not compute R91 event study`；分析事件 195 个、32 股。其内嵌 `sha256_canonical` 与文件字节哈希是不同摘要，不混用。文件没有明确生成时间字段，本轮没有重新运行该探针。

本轮另做的 Parquet 只读元数据盘点为 459 个文件、326 行、51 个非空文件、408 个空文件；这组数不是新探针或收益研究。空文件不填零，不据此推导有效覆盖或收益。R91 状态独立记录，不是 R604 配对重放的输入、检查项或执行依赖。
