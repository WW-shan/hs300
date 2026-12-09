# R650 / R650A Worklog

- 2026-12-09 18:00: 落盘 R650 runner 骨架，冻结 3 变体、K=6/w_max=1.5、27-run 矩阵、四窗口与残差算法文档。
- 2026-12-09 18:20: `--design-check` 通过；EP/股息率 full rank 相关 0.709564395（1093 日），与 R632B 0.709564 一致；残差 raw 对股息率 max |corr|≈6.15e-16。
- 2026-12-09 18:34: R650 预注册冻结，prereg sha256 `e5ca32f1...`；runner sha256 `04ead29b...`。
- 2026-12-09 18:41: R650 preflight 失败：`score_diagnostics` 精确相等被 Polars 聚合的 1e-16 级非确定性拒绝（mean_beta/mean_intercept/residual_std_mean）。已写 `r650_attempt1_failure.json`，未发布结果，按约定切换 R650A。
- 2026-12-09 18:48: R650A 只对纯诊断浮点做 12 位稳定化并改为 1e-9 容差比较；残差算法、数据、窗口、变体、选参与 14 gate 均不变。R650A 预注册冻结，prereg sha256 `e2ea90e4...`，runner sha256 `2c80cd38...`。
- 2026-12-09 18:49: R650A preflight 通过。
- 2026-12-09 18:55: R650A 27 run 完成并发布。EP_control 与 R645 K6/w1.5 9 run 逐位一致；selected=EP_control；14 gate 全过；conclusion=diagnostic_only；ledger record `lr_74ebf384aeb6d46ec9084e3d`。
- 2026-12-09: 机制分类 `indistinguishable`：validation 三变体逐日收益完全相同（corr=1.0，均 +0.2736%），validation 对机制无区分信息；full 上 EP_control +18.91%、EP_residual +10.24%、dividend_reinforced +17.25%。EP_residual 正交性显著（max core corr 0.1852 vs 0.7096）且 full MDD 改善 +0.76pp，保留为后续风险/正交候选；股息率重复加权 full 为 EP 的约 91%，方向偏重复暴露，但按冻结 1pp full 阈值未达 duplicate 分类。
