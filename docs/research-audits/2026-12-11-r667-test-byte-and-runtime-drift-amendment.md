# R667 测试字节与运行时缓存漂移补充审计

## 范围与不可变身份

本说明只补充 R667/R667A/R667B/R667C 的测试与运行时观察，不修改任何已冻结 runner、
preregistration、result 或 result Markdown。R667C result SHA-256 仍为
`8b535e879b9c38f1a64ec1b6aad1ad4741c8726cbd658a5b243c2e62531824ec`，结论仍为
`watch_only`，新增正式回测与组合回测均为 0，active/order/paper/production 均关闭。
统计截止日仍是 2026-11-05；本文不是新收益证据。

## R667B 测试字节

R667C 预注册绑定 `r667b_recovery_tests=3579006dbcf8661586a2a1efd0354e66c9a37f706ab40486f28ad75c50eacbcb`。
后续工作区版本一度变为 `7a2b6e5e375fc73103a1a832406dbadcd181805b7b64b84f381588d6cba663af`，
使 R667C frozen roundtrip 失败。独立修复子代理保留了旧字节副本，主代理比对 SHA-256 后
恢复了 3579006d 版本；没有删除失败或改写 R667C 预注册。

## 当前成分缓存的观察漂移

R667 系列预注册冻结的 `current_members` 文件字节哈希为
`b4133d56af822e5193be63a55c3418cc623056daabbe0615169f427f3c0d76eb`。
2026-12-11 13:31:41 +08:00，工作区运行时缓存被官方当前成分后台刷新重写为
`45b6540f44e49708a79593a98ada97c9af1bbc4b3efed50d9e26502bd8897b66`，
元数据为 `as_of=2026-12-10`、`fetched_at=2026-12-11T13:31:41+08:00`、`count=300`。
该文件在 `.gitignore` 中属于运行时状态，不是研究输入归档。

- 事件发生在 R667C 统计及发布之后，不进入其历史统计。
- R667C 历史面板仍为 309005 行、1093 日、283 symbols，2022-05-05 至 2026-11-05；
  固定池身份继续以 `selected_symbols_sha256=ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`、
  R657A score `1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06`
  和预注册数据树哈希验证。
- 哈希漂移不能自动证明仅时间戳改变；需要恢复字节级审计时必须提供原 b4133d56 快照。
  本说明不把当前缓存称为原始冻结字节。
- 测试补偿只接受这一对明确的 current-member 哈希，并同步恢复冻结的 reconciliation 观察；
  行情树、prepared score、代码、候选方向、执行、样本和其他 input hash 仍严格比较。
  任何其他差异继续 fail-closed。

## 后续历史研究的隔离

测试对默认 `app.hs300.current.load_current_members()` 禁用后台刷新；专用显式缓存测试仍保留
其原有 `cache_path` 行为。研究回测使用固定 283-symbol prepared matrix、`hs300=False`，
不得把动态当前名单作为预注册后的选样来源。后续 runner 必须显式禁止隐式联网/采集；
本说明不修改或禁用应用自身的 HS300 当前成分服务，也不创建调度。

## 非阻断术语披露

R667C result JSON 顶层与 ledger 使用 `watch_only`，result Markdown 使用 `watch_candidate`；
result 内嵌 `metrics.research_id=R667`，顶层为 `R667C`。两者均不改变冻结统计、血缘或
“不是稳定 alpha、不是生产证据”的裁定。冻结文件不原地改写，后续引用以 JSON/ledger 身份为准。

补充：测试中的默认当前成分读取只使用现有本地缓存；缓存缺失时 fail-closed，不执行
后台或同步网络刷新。显式 `refresh=True` 与传入独立 `cache_path` 的上游缓存行为测试不由此
夹具改写。
