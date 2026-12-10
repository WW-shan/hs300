# R663C 恢复链独立审查与主代理裁定

- 审查者：DeepSeek `r663b_recovery_review`（只读）；审查 SHA-256 `b6675b21d990600ab470f7ef56ca44a90d9eac97d47b28da832140b0340ea481` 的 R663B runner。
- 主代理在收到完整审查前已冻结 R663B 预注册，发现审查指出的基线 replay 错误后未执行 R663B `--run`，保留冻结文件与真实非证据失败 attempt，使用新编号 R663C；不覆盖任何旧字节。
- 该错误已在 R663B validation/2x base replay 复现：原 manifest 的 `r652a_cash_quality_residual_w0p25_score` 不在恢复矩阵；只执行原 manifest，未保存新证据，R663B `result_published=false`。
- R663C 中 base 改用 R659A 的已验证 typed replay config 和 `p10_c3|window|cost` source key；候选仍用原始 manifest config，score weights 和 directions 强制为单项 1.0/high。
- 回放完整性谓词只检查 `stats_match`、`trade_count_match`、`prepared_signature_match`，base 另查 `curve_sha_match`；候选原 manifest 不含曲线，`original_curve_available=false` 是能力说明，不是 false failure。SHA 字符串不作为布尔门禁。
- R663C 将 R663A 的 score arrays 与 `c02b049037dfd5c8f9179118d45a79f65f043335965cd445e680372c908abd18` fingerprint 绑定进 recovery binding，并在 preflight/verify 再次比对。
- R663C 的 result、Markdown 和 sidecar 由完整 96 条 replay 发布，没有调用 `run_with_evidence()` 或 `run_new_formal_runs()`。每条结果仍保留原 R663A formal manifest identity，不冒充新正式运行。
- 已加入无本地快照可运行的 `backend/tests/test_research_r663c_result.py`，验证 96 条证据来源、train 无赢家、validation not_run、空 excess Sharpe 为 null 和输出策略。
- R663A 中间 draft sidecar 的 filename 修正为 draft 自身文件名；文件字节不变。R663/R663A/R663B 失败身份均保留。
- 所有历史资产台账保持不可变；当前连续版本为 v185，登记 R663C 为 diagnostic/negative knowledge。

主代理还需独立复算 train selection 与至少一条 replay，并完成 clean checkout 验证后才可提交。
