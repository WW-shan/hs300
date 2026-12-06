# R608 冻结 R578 前向 OOS 影子观察基础设施

## 结论

- 合同结论：`watch_only`。本轮只建立影子观察基础设施和首日历史锚点，不是 OOS 收益确认。
- 未生成订单、纸面目标、active version 或生产配置。

## 冻结哈希

- R578 result：`/Users/ww/Project/hs300/data/factor_research/research/r578_macro_gated_portfolio_result.json` / `d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`
- R578 preregistration：`/Users/ww/Project/hs300/data/factor_research/research/r578_macro_gated_portfolio_preregistration.json` / `4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e`
- R578 runner：`/Users/ww/Project/hs300/scripts/research_r578_macro_gated_portfolio.py` / `11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3`
- R577A 73-pair canonical：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`
- v5 tree：`0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952`
- R608 spec：`a0c714a5be3e07b976d81aa0936571541d69eec1b07af85838efe75e78cd5ec2`
- R608 preregistration：`eeab3fb9a65fb6a0500b526a8dd94b0eed96a45e4300c1288d7291e27e478d67`

## 历史锚点一致性

- R578/R602 对比行：9，全部匹配：是。
- 匹配 R578 窗口：recent, validation。
- 匹配 R602 窗口：recent, train, validation。

## 首日影子记录

- 日期：`2026-12-02`；状态：`data_gap`；计入独立 OOS：`False`。
- record hash：`6fd1867fa9013e7eb4a4ccaa562491a976b843ee7f2a11c5922bb671d27c60fd`。
- PIT 成分：as_of `2026-12-04`，count=300，is_pit=False。
- 宏观缺失字段：ah_premium_chg_1m, ah_premium_z。
- 宏观陈旧字段：ah_premium_chg_1m, ah_premium_z。
- 选中目标数：10；行业上限：3。
- 2x 日收益/超额：-0.00769089 / -0.00617800。
- 3x 日收益/超额：-0.00838961 / -0.00687673。
- 账本 records/head：2 / `6fd1867fa9013e7eb4a4ccaa562491a976b843ee7f2a11c5922bb671d27c60fd`。

## 基础设施门禁

- preregistration_and_spec_frozen: 通过
- source_hashes_match: 通过
- ledger_hash_chain_valid: 通过
- historical_anchor_matches_r578_r602: 通过
- first_observation_fields_complete: 通过
- stop_conditions_frozen: 通过
- no_paper_side_effects: 通过
- standard_validation_explicit_not_applicable: 通过
- no_execution_outputs: 通过

## 已冻结停止条件

- 2x 累计超额 ≤ -30%；3x ≤ -35%。
- 滚动 60 日超额：2x ≤ -20%、3x ≤ -25%，连续 10 个有效交易日。
- 连续 4 个不重叠 60 日块累计超额为负。
- 连续 5 个交易日 data_gap → suspended；连续 20 日无法恢复 → terminated_data_invalid。
- 官方 000300.SH 连续超过 1 个交易日缺失 → terminated_benchmark_invalid。
- N_final 到期后 NW(20) 单侧 t ≤ 1.645 或年化超额 ≤ 0 → forward_oos_failed。
- 250 日仅为运行下限；确认窗按实际 σ 重估，限制在 1,900–4,400 个有效交易日。

## 不能推出的结论

- 不能把 2026-12-02 历史锚点视为冻结后的独立前向 OOS。
- 不能因历史锚点复现 R578/R602 而宣称未来超额有效。
- 不能忽略当前 PIT 缺失和 AH premium fail-closed 数据缺口。
- 不能根据本轮生成订单、纸面目标或生产启用。
