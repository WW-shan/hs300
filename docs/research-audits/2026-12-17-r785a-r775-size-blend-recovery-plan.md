# R785A：R775 + 规模 0.05 组合恢复

## 背景

R785 已冻结并在正式运行中完成 24 条路径，但分析阶段因底层引擎全局 `CONTROL_VARIANT` 仍指向 R714，找不到 R775 对照 run 而 fail-closed；未写出结果/台账。R785A 保留同一组合定义，仅修正对照绑定，将 `r675.CONTROL_VARIANT`/`CANDIDATE_VARIANT`/`VARIANTS` 等引擎级常量设为 R775 与 R785A 候选。

## 恢复内容

- 对照：R775 `static13_cq_r769_r768_equal_blend`。
- 候选：`r775_plus_log_float_mv_low_w0p05`；评分仍为 `(R775/100 + 0.05 × size_low_rank) / 1.05 × 100`，缺失保留 R775。
- 24 条正式路径、R775 原执行参数、七窗口、2x/3x/5x 成本、训练/验证/full 停止规则与 R785 plan 相同。
- 新文件使用 R785A/r785a 命名；R785 失败尝试保留。
- 失败后关闭规模轴与 R775+size 组合；不扩 0.10、不调 R769/R768 比例、不反向、不 residual、不状态或持有期网格。

## 验收

重新冻结并推送后运行 24 条正式路径；发布结果 JSON/MD、标准验证附件和 ResearchLedger。若 R785A 仍出现对照绑定或证据链错误，保留为不可验证，不重复第三次同轮构建。
