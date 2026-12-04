# HS300 只读审计报告持久化副本（2026-12-04）

**日期：** 2026-12-04

本目录保存 2026-12-04 的只读审计报告的持久化副本。原始位置是 `/tmp/sdd-reports/2026-12-04/`（临时目录，可能已失效）。各 `.md` 文件均配有同名 `.sha256` sidecar，哈希和字节数均由本目录中的持久化副本现场计算。

| 报告文件 | SHA-256 | 字节数 | 审计范围/主题 | 产出者 |
| --- | --- | ---: | --- | --- |
| `audit_early_report.md` | `d7a03bf7c9e9b43d628e0bf82edcbd85e021e468ed04425556e6ee45c41bae7f` | 57164 | R001–R399 研究史 | deepseek 子代理 `/root/audit_early` |
| `audit_middle_report.md` | `a004aec509ad945297541c4b4c135215f831e75062ef732086d6183b06bb4a75` | 57544 | R400–R527 研究史（含 R499/R506、PIT 链） | deepseek 子代理 `/root/audit_middle` |
| `audit_platform_feasibility_report.md` | `e027dcde7311dc40a64d86886523a2f8f782b4c0f7c58910d21199921b920488` | 55485 | 平台数据与工程可行性 | deepseek 子代理 `/root/audit_platform_feasibility` |
| `audit_platform_results_report.md` | `ca51513e52da8587d0a3f4e14ecedaf5b76ffd1efcda85fe5002f8149d236393` | 75643 | R530–R578 结果谱系 | deepseek 子代理 `/root/audit_platform_results` |
| `p0_data_prerequisite_report.md` | `79e9ca51cc35786daf64b5af5ea878442ddcac33b0798b55e76430da22dcbfc4` | 30010 | R578 前向验证数据前提 | deepseek 子代理 `/root/investigate_p0_data` |
| `r558_forward_preflight_report.md` | `b0c120f9fe19a5a766d65c5f2308500abf710c4af2fee59c1b86f77f8fd12d7c` | 25539 | R558 前向预检 | deepseek 子代理 `/root/r558_forward_preflight` |
| `audit_recommendations_status.md` | `9fc0b40b5f72eb7d15df68e6517146b7b9601f4a3a4568108ab0b0bd64496d78` | 18316 | 11 条审计建议的处置状态核实 | deepseek 子代理 `/root/verify_audit_recommendations` |

## 这些报告的结论如何被使用

主代理对每份报告的关键结论做了独立实测核验，并把结论写入 [`docs/research-history-and-next-steps.md`](../../research-history-and-next-steps.md) 与 [`docs/superpowers/specs/2026-12-04-r578-forward-prerequisite-design.md`](../../superpowers/specs/2026-12-04-r578-forward-prerequisite-design.md)。这些报告本身是**子代理的只读观察**，不等同于主代理验证结果；凡与主代理实测冲突之处，以 `docs/` 下上述两份文档为准。已记录的具体冲突包括：

- R558/R578 因子重合数 3 vs 1 的口径差异；
- `load_into_registry` vs `load_runtime_registry` 入口差异导致的假注册失败；
- R558「可前向运行」被 paper 闸门与 guardian 仓位口径推翻。
- 11 条建议中 3 条仍待办、3 条已解决、1 条已过时（另 4 条在本轮前段已完成，见 docs/research-history-and-next-steps.md §7.1）；

## 复现方式

报告内容不可重跑（是特定时点的只读观察），但其中引用的每个数据事实都可用报告内给出的文件路径 + SHA-256 独立核验。
