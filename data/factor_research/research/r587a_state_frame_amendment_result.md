# R587A state_frame 失效修订

> research_type=`attribution`；只读修订，不重跑 R587A/R587C，不修改原结果字节。

## 结论

- 修订结论：`invalid` / `rejected`（负知识）
- R587A finalists：137，全部 invalid
- R587A pair count：169；macro count：13；candidate count：13

## 根因

- R587A `_build_panel` 返回的是 `symbol × date` panel，并在 panel 上挂了 macro 列。
- `run_study` 把 `panel` 直接传给 `R576.state_frame`，而不是 date-level `macro_daily`。
- 旧 `state_frame` 的 `shift(1)` 因此在 symbol 行之间移动，产生重复状态行。
- `conditional_test` 再把每个 IC date 与重复状态 date 做 inner join，导致 `n_dates` 被放大为 symbol-row 重复。

## n_dates 证据

- pair n_dates: min=196020, max=196518, median=196518
- IC series dates: min=823, max=825, median=825
- max duplication factor: 238.203636×
- 结论：~196k 不是独立 IC 样本，而是每个 IC date 被日横截面重复。

## R587B / R587C

- R587B published at amendment time：False
- 若 R587B 已发布，它继承同一 state_frame 缺陷，同样 invalid。
- R587C 必须使用 one-row-per-trading-date `macro_daily` 重建 state_frame，再按 date join 后执行 conditional_test。
- R587A 的 137 finalists 不得带入 R587C。

## 绑定

- R587A ledger record：`lr_20cd4f3b197fa71639a4eb79`
- R587A preregistration SHA-256：`b2ba3417c0846e57cab984a66f237cc181689fa7c89675b66894f6ae82142be5`
- R587A result SHA-256：`ca389d1812d00043b2119092d4b2b87628860f54a0a41804a778d5ed69b93938`
- R587A Markdown SHA-256：`00b7a97db6436a38bfba3abc9063c2b4060f43b681b401a9db73153a6c78eb09`
- R587A runner SHA-256：`9e837c9ce642a5ac28c0d928e4a9b21349603867fffc6d649ce40984cf07d45f`
- amendment result conclusion：`rejected`

原始 R587A 文件与 ledger record 保持不可变；本修订只追加 negative knowledge。
