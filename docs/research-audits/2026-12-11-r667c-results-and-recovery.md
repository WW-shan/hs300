# R667 → R667C 中期财务增量统计与证据审计

## 发布身份与边界

- 最终预注册 SHA-256：`3f93ac30cad1a39988de485db69bf549c48712f6a6acb1a0de667f492a6ded2d`。
- 最终结果 SHA-256：`8b535e879b9c38f1a64ec1b6aad1ad4741c8726cbd658a5b243c2e62531824ec`。
- ResearchLedger：`lr_c7585e065c25492faf1838e4`；链上 332 条记录通过 `verify()`。
- 只读历史数据截至 2026-11-05，样本 309005 行、1093 个交易日、283 个当前成分。
- `statistical_screen`；新增正式回测 0，组合回测 0，active/order/paper/production 全关闭。

## 失败谱系（保留而非覆盖）

| 轮次 | 失败边界 | 统计 | 发布 |
| --- | --- | --- | --- |
| R667 | typed execution 的 int/float 与 dict 比较 | 0 | 无 |
| R667A | envelope 读取不存在的 `train_eligible_ids` | 已按冻结设计计算 | 无结果/ledger |
| R667B | 历史测试哈希绑定改变，preflight 失败 | 0 | 无结果/ledger |
| R667C | 继承冻结统计设计；继承旧测试哈希、独立绑定恢复测试，修复 envelope 字段并显式绑定 R667B attempted/delivered SHA | 正常重放 | JSON/Markdown/ledger 完成 |

R667B attempted runner SHA 为 `475e565b…`，交付字节 SHA 为 `3ffee6db…`，不可变
`r667b_financial_increment_recovery_runner_drift.json` 显式保留两者，未伪称相同。
审计器对 pre-statistics attempt 接受 `statistics_computed=false` 或
`conditional_statistics_computed=false`；字段必须存在且明确为 false，不将缺失视为通过。
R667 原始 runner/prereg/attempt 均保留，R667A 原始冻结字节也未被替换。

## 正式统计

方向固定为 R661A train 的选择，未用 validation/recent 改向。partial IC 是候选与前瞻收益
rank 控制 K7 后的双残差相关，不是组合收益。两个期限均采用全局交易日历，目标日缺价
置空；NW lag=h，gate/排序用未舍入原值。

| 因子/方向 | h | train IC / t | validation IC / t | recent IC / t | full IC / t | train 处置 |
| --- | ---: | --- | --- | --- | --- | --- |
| 管理费用率 high | 20 | 0.019908 / 0.972039 | 0.002971 / 0.064991 | -0.025709 / -0.965470 | 0.005136 / 0.333708 | 不通过 |
| 管理费用率 high | 60 | 0.040583 / 1.069980 | 0.074713 / 1.678537 | -0.041630 / -0.798397 | 0.021241 / 0.729375 | 不通过（需两期限） |
| 营收增长 low | 20 | 0.046702 / 2.925503 | -0.112898 / -2.948732 | -0.001573 / -0.027080 | 0.003199 / 0.161646 | watch |
| 营收增长 low | 60 | 0.107561 / 4.576162 | -0.132391 / -3.730809 | -0.039497 / -0.491329 | 0.017039 / 0.494860 | watch |

营收增长仅在 train 符合双期限规则，validation 显著为负、recent 为负，full 接近零。
因此 `watch_only` 不是已证实稳定 alpha，更不是生产或自动调权授权。若继续，只允许单独
预注册一个固定小权重 K7 增量组合诊断，并完整评价成本后增量收益、Sharpe/Sortino、Calmar、
盈亏比、MDD 和上下行捕获；不因单月或单窗回撤机械否决，但必须评估风险补偿。

## 验证

- 冻结前独立审查发现全局日历和舍入 gate 两个 P1，修复后原审查者确认关闭。
- 主代理独立从本地历史面板重放，factors/disposition/panel/方向/窗口/标签定义全部与 JSON 相同，
  每日 raw/partial 序列 SHA 亦一致；ledger 链验证通过。
- 合同审计 0 errors，R667/R667A/R667B 均为保留失败，R667C 为 contract_valid。
- 资产清单 v192，保留所有 runner、失败记录与统计 helper；没有删除已发布研究证据。
- DeepSeek `r667c_final_evidence_audit` 的最终独立结论另行记录于本节/后续 amendment，
  不提前宣称通过。
