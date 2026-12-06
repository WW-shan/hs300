# R604 执行面板披露说明

> 只读补充说明；不修改 R604 结果 JSON/Markdown 或 ledger 记录。日期：2026-12-06。

- R604 的 R579/R581 口径是“干净价格 panel 内连接 r526 成员”：价格 panel 338,017 行 / 1,414 个交易日 / 301 个 symbol；2022-05-05..2026-11-05 的因子评估 panel 为 272,893 行 / 1,093 个交易日 / 301 个 symbol。
- `r604_cash_flow_composition_screen_result.json` 的 `inputs.factor_panel_symbols` 为 **301**；这是 R604 实际用于覆盖率和 IC 的 symbol 数。
- 可行性预研笔记中的 327,900 行 / 422 symbol 是“r526 2022-2026 左连接价格”的口径；其中 121 个 symbol 的 `raw_close` 全部为空，R579/R581 的干净价格内连接不会把它们纳入评估。因此 notes 的 422 不是 R604 的评估 cross-section。
- 结果 JSON/Markdown 的 `known_limits` 有一条沿用了 notes 的“422 symbols with clean K-line history”表述；该表述与 `inputs.factor_panel_symbols=301` 不一致时，以 `inputs.factor_panel_symbols=301` 和本说明为准。R604 的结论、覆盖率、IC、增量、BH q 和 ledger 记录均不因此改变。
- 覆盖偏差：`cash_flow_mix` / `financing_flow_share` 从 notes 的 98.48% 实测为 98.49%（+0.01pp）；`ocfps_yield_ttm` 从 notes 的 82.51% 实测为 99.14%（+16.63pp）。后者是干净价格 301-symbol 内连接相对 422-symbol 左连接的口径差异，不是回填或补值。
- 本说明是执行后的披露补充，不是新的因子研究、组合回测或生产结论；`active_version=null`。
