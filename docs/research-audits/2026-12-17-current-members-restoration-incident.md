# HS300 当前成分快照恢复事件（2026-12-17）

## 事件

运行后端全量测试期间（约 21:27），HS300 当前成分服务触发了真实 csindex 刷新，覆盖了 `data/hs300/current_members.json`。刷新后的快照 `as_of=2026-12-17`，会让 R630 fixed-universe 重建只选出 257 只，不能用于当前历史研究。该刷新违反了本目标“只做本地历史研究、不向前采集”的约束；已停止继续跑全量测试。

## 恢复

从 R630 冻结结果 `metrics.universe.coverage_table` 恢复 2026-12-07 的 300 只成员（as_of=2026-12-07、fetched_at=2026-12-08T03:17:05+08:00），并按 HS300 服务原始 `json.dumps(..., ensure_ascii=False, indent=2)` 格式写回、去除末尾换行。恢复后：

- `current_members.json` SHA-256：`10249d5ed94ffd03fb2802013bf22da35ff2bb2300d478c3da606fa285403139`
- fixed-universe：any_kline=297、selected=283
- R630 selected_symbols_sha256：`ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`
- R714 prepared full symbols hash：同 `ba99e6…`，证明当前固定池与 R714 使用的一致。

R714 预注册记录的 `current_members` 文件 hash 为 `bf2de760…`（其时的另一个快照版本）；R787 不再依赖该可变文件 hash，改为直接绑定 R630 selected_symbols_sha256、R714 result hash 和恢复后的 R630 快照 hash。

## 隔离与后续约束

- 被刷新的 2026-12-17 文件已隔离在 `/tmp/current_members_forward_2026-12-17.json`，不进入研究链、不提交。
- 不再运行会触发真实 HS300 刷新的测试；研究 runner 只使用 R630 固定 283 只与已冻结数据。
- 若未来需要恢复 R714 的原始 `current_members` 文件 hash，必须找到当时的完整快照；在找到之前不得把它当作当前研究输入。
- 本次事件不改变任何因子结论、候选权重或 active 状态；只是修正本地研究池快照，恢复 R630/R714 的固定 283 只语义。
