# R675A R675 vwap_bias 失败恢复

R675 的 12 条 vwap_bias low raw 0.05 正式历史 run 已完成并保存 manifest，但在发布前
标准分析路径因共享 helper 名称引用错误失败。R675A 只恢复这次失败：从已保存的 12 条
candidate manifest 和 12 条 R673 equal control manifest 做确定性 replay，核对
manifest config、result_summary、stats、交易数和 score binding，再发布
`diagnostic_only` 结果。

不新增正式 run 或 manifest，不改变因子、方向、权重、窗口、成本、score、仓位、持有期
或选择规则。只读取截至 `2026-11-05` 的本地历史数据，不联网、不采集、不创建定时任务。
固定 283 池的幸存者/选择偏差继续披露；R675A 不是独立 OOS。

R675A 预注册必须绑定 R675 attempt、12 条 candidate manifest、12 条 control
manifest、R675/R673A 源 hash、固定 283/score/runtime 和
`portfolio_binding_required=true`。无 winner 时 validation 不进入确认；结论只能是
`diagnostic_only`。
