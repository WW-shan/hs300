# R674A R674 no-stop 失败恢复

R674 的 12 条 no-stop 正式历史 run 已完成并保存 manifest，但在发布前的标准
分析路径因共享 helper 名称引用错误失败。R674A 只恢复这次失败：从已保存的 12 条
no-stop manifest 和 12 条 R673 equal control manifest 确定性 replay，核对
manifest config、result_summary、stats、交易数和 no-stop exit，再发布
`diagnostic_only` 结果。

不新增正式 run 或 manifest，不改变 stop、窗口、成本、score、仓位、持有期或选择
规则。只读取截至 `2026-11-05` 的本地历史数据，不联网、不采集、不创建定时任务。
固定 283 池的幸存者/选择偏差继续披露；R674A 不是独立 OOS。

R674A 预注册必须绑定 R674 attempt、12 条 candidate manifest、12 条 control
manifest、R674/R673A 源 hash、固定 283/score/runtime 和
`portfolio_binding_required=true`。无 winner 时 validation 不进入确认；结论只能
是 `diagnostic_only`。
