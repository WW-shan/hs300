# R584A — R584 打包修订

仅记录未使用循环变量清理与确定性复现；不重跑组合，不改变 R584 的 rejected 结论。

## 核验

- record_id: True
- research_id: True
- result_bound: True
- markdown_bound: True
- curves_bound: True
- result_pinned: True
- curves_pinned: True
- original_rejected: True
- no_passing_variants: True
- csv_reproduced_exactly: True
- original_curves_sha256: True
- original_result_bytes_unchanged: True
- original_conclusion_rejected: True
- amended_runner_differs_from_original: True

- 原 R584 记录：`lr_42fef7179d6e99e8af1f9dd9`
- 原 result SHA-256：`5e2a479a1c82c2d8de7938fdd62cf8b9d27075abad743973a834507d9e3bc32a`
- 原 curves SHA-256：`7723ea32b383462419aa18dab56fafb7b492c20cd71786c976cfec635683e42e`
- 修订后 runner SHA-256：`fa1fe81d4a74e750ceef1a33f3e14cba02bc8d49e280d0ce18979c81e5f874ab`

原文件和原始台账记录保持不可变；本记录以 supersedes_record_id 关联原记录。
