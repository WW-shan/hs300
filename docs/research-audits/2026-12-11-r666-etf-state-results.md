# R666 → R666F ETF 份额状态结果与审计

## 不可变谱系

R666 冻结了单一 `ext_alt_hs300_etf_share_chg_1m` 的 T-1 历史状态统计。没有新增正式
回测、订单、纸面目标、active 版本、生产启用、向前采集或定时任务。数据仅使用本地
截至 2026-11-05 的 v8 表和已发布 K7/R659A p10/c3 full 2x 证据。

恢复失败均保留，不改写历史 runner 或预注册：

| 轮次 | 失败边界 | 条件统计/结果 |
| --- | --- | --- |
| R666 | loader 返回逻辑别名，runner 错读物理列 | 未计算/未发布 |
| R666A | 在 R666 wrapper 上错误调用 R665 replay | 未计算/未发布 |
| R666B | Polars 前段空值/整数推断后不能追加浮点 | 未计算/未发布 |
| R666C | 序列化预注册字典误用属性访问 | 未计算/未发布 |
| R666D | preflight 日期报告未转 ISO 字符串 | replay/loader 完成，统计未计算 |
| R666E | 源 manifest 函数仍误用 R666 命名空间 | 统计已算，envelope/结果未发布 |
| R666F 首次发布 | ledger 收到原始 date 而非 JSON metrics | envelope 已构造，写文件全部回滚，无 ledger |

R666B 预注册/attempt 保留短暂中间 runner SHA `229307fc…`，实际交付字节 SHA 为
`46f5a6cb…`。`r666b_etf_share_state_runner_drift.json` 显式绑定这一差异，未伪装为
同一哈希，也未给 R666B 创建结果。后续 R666C–F 的科学设计与 helper 不变。

R666F 最终预注册 SHA-256 `1e86aa8ce9abd0227534eccabd2296f941e306797dea75a935540430dc9abff8`，
结果 SHA-256 `5178cc311662a93e8e4fd269bb1f34bfe5ea2eba1a4230175986c9b0bfed53de`，
ledger `lr_5ed487770fbb68825c08eb54`。共享发布器现在向结果 JSON 与 ledger 传入完全
相同的 `model_dump(mode="json")` metrics，新增日期/回滚/幂等测试。

## 统计结果

唯一只读 replay 精确匹配源曲线、统计与 209 笔成交；共同日超额 1092 个交易日，新增
正式回测为 0。ETF 和 ERP 覆盖无缺失，两个换手控制各缺 14 日，complete case 不填零。
月度值在日级向后携带，55 个不同值不是 55 个独立随机实验，更不是 252 个独立月观测。

| train | high/low n | 条件累计差 | 控制后 high 日系数 | HAC p | 连续块置换 p |
| --- | ---: | ---: | ---: | ---: | ---: |
| 20 日 | 213/151 | -0.00928495 | -0.00047400 | 0.291601 | 0.412587 |
| 60 日 | 195/129 | -0.03080048 | -0.00049957 | 0.000610 | 0.324675 |

两个 horizon 的条件差与控制后系数都为负，故按 train-only 预注册规则 `rejected`。
这不是按单月盈利、单窗 MDD、bootstrap、集中度或 p 值一票否决；不反向、不搜索阈值、
不追加 `etf_share_chg_3m` 后缀，不执行 overlay。validation 两组 low 数低于 30，条件汇总
和未控制 HAC 按规则为 null，完整控制回归只披露，绝不用于回选。

## 独立复核与下一步

主代理在 R666F 发布前独立运行同一冻结 replay、typed loader 和统计函数，四窗口×两
horizon 均与最终 JSON 一致。DeepSeek 独立复核再次精确匹配 replay、统计、处置、结果和
ledger 哈希。其两项 P1（R666F 回滚事件与 R666B 冻结身份）已通过显式终态校验、sidecar
与回归测试修复；最终合同审计为 0 errors，40 项 R666 测试与 3 项结果锁定测试通过。

下一轮不再重复市场状态后缀。优先回到 R661A 全库处置中未占用的横截面轴与 K7 高收益
归因，先固定少量直接/反向/残差候选，再以 train-only 收益—风险补偿判断增量；保留较高
收益偏好，但不因单月亏损或单期回撤机械剔除。任何新组合实验必须另行设计、冻结预注册，
继续使用同一历史数据截止日。
