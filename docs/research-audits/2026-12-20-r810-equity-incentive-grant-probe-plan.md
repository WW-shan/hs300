# R810 股权激励草案到首次授予可行性探针方案

## 研究问题与边界

本探针只回答：相较只有草案的股权激励计划，实际完成首次授予是否具备可审计的原始公告链、稳定计划身份与足够覆盖率，能够支持后续严格过去状态转换的预注册。它不是收益检验、因子筛选、Rank IC 检验或交易回测；不产生订单、组合或生产版本。

固定截止日为 `2026-11-05`，窗口为 `2022-05-05..2026-11-05`。公告的保守 PIT 生效日定义为 `notice_date + 1 day`，不把 `notice_time` 当作已证明的盘中首发时刻。

## 输入与安全边界

- 只枚举 `data/research/r88_equity_incentive/` 下名字严格匹配 `[0-9]{6}.(SH|SZ|BJ).parquet` 的文件和同目录 `manifest.json`。
- 每个文件必须给出 `vendor_code`、`vendor_name`、`title`、`notice_time`、`url`、`symbol`、`notice_date` 七列；空文件计数但不虚构 schema。URL 中的 `announcementId` 原样保留。
- 文件名包含 `return`、`ic` 或 `backtest` 时在读取前拒绝；`event_returns.parquet` 是显式禁止项。runner 不导入回测服务，不读取价格或任何收益/IC 文件。
- 记录空/非空文件、行数、schema 错误、公告 ID 重复，以及同一股票同一天多个不同公告 ID。所有输入哈希在设计检查中只做字节哈希，不提前计算配对统计量。

## 冻结分类与严格过去配对

标题分类顺序固定为：注销/终止、行权/归属/解除限售、摘要/法律意见/独立财务顾问/核查意见/名单/考核管理办法、预留授予、首次授予/授予完成、一般授予结果/登记完成、草案、其他或歧义。法律意见书、摘要、董事会决议和单独的名单不会自动成为已完成首次授予；含“预留授予”的公告不会进入首次授予事件。

从标题提取年份、期次和工具类型（限制性股票/股票期权）作为计划 token。只使用 `notice_date <= as_of_date` 的行；授予事件只能配对到同一股票、同一 token 且日期不晚于授予公告的草案。没有年份/期次时，若存在多个同时可见草案，结果为 `ambiguous_plan_identity`；未来终止、注销或后续公告永远不能回溯解决更早时点的身份。

## 覆盖与可行性门槛

对 R630 冻结当前 283 股票池和 R802 422 股票历史成员快照分别计算 paired first-grant events、配对率、每日至少 5 个已授予公司的 informative trading days，并检查 trailing 180/252 个交易日的 active-state breadth。`event_sparse` 的最低描述性门槛是至少 40 个 informative trading days 且每日至少 5 个 informative symbols；进入后续严格检验的预注册门槛为：

- 不歧义配对率 `>= 0.70`；
- R630 paired first-grant events `>= 30`；
- R630 每日至少 5 个 active granted firms 的 informative trading days `>= 200`。

全部已知门槛通过时结论为 `watch_only`，表示可以另行预注册正式统计检验；输入缺失或覆盖未知时为 `diagnostic_only`；可得数据明确未达门槛时为 `rejected`。重启必须恢复认证的 R88 manifest/原始文件、R630 283 股票清单和 R802 日度成员快照，并以同一 cutoff 重跑；不能通过放宽标题规则或使用未来公告解决歧义。

## 查重与发布

runner 对 `repurchase_event_60d`、`equity_supply_ratio_180d_low`、`insider_buy_20d` 做只读字面目录/runner overlap 检查，并把概念差异与经验重合路径分开记录；不进行收益或 IC 比较。`preregistration_payload()` 使用 `research_type=feasibility_probe`、`data_source=project` 和 v1 standard-validation `not_applicable` 声明。`--run` 仅在预注册及 sidecar 校验通过且 `HEAD == origin/main` 时运行审计，并以 `ResearchResultEnvelope` 和 `build_standard_validation_receipt(..., artifacts=[])` 发布。

本阶段只创建 runner、测试和本方案文件；不执行 `--run`、`--freeze-preregistration`，不写入 `data/`。
