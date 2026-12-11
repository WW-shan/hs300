# R671 冻结前审查

## 范围与执行顺序

R671 为 `statistical_screen`，只读截至 2026-11-05 的本地历史数据，固定当前
283 只成分并保留幸存者偏差说明。未运行组合回测、未创建 run_id、订单、纸面
目标或 active 因子集，不联网、同步、创建定时任务或向前采集。

预注册尚未冻结，未发布正式统计结果。子代理曾自行调用一次未发布的 `_metrics()`
smoke，该输出不作为正式结果，也不用于调整方向或阈值。正式统计必须在实现提交、
预注册单独冻结后重新执行并独立复算。

## 已修正问题

- 偏度按最近 20 个有效 close-to-close 收益重算；缺价使相邻收益无效，不填零，
  重新积累满有效窗口后恢复，非有限偏度为 null。预热历史在研究窗口过滤前保留。
- 真实实现中 `label_end` 是同股票第 5 条未来观测日，不是统一全市场交易日。
  每个窗口先逐 `(symbol,date)` 删除标签越界行，再计算当日 raw/partial IC；
  不使用每只股票 `max(label_end)` 事后删除整个横截面日期。
- R661A 的历史整日期 purge 统计仅作血缘参照；R671 不要求逐值相等，差异直接披露，
  不修改任何 R661A 冻结 runner、预注册、结果或 Markdown。
- `pit_clear` 独立要求 future clear、lookahead false、仅 close 依赖、可计算、
  两个 R661A 前缀验证截点零 mismatch 和重算精确；不再以历史研究记录存在代替。
- train 日数必须是真实非负整数；字符串、布尔、负数、非有限 IC/NW 或缺标签均
  fail-closed 为 inconclusive，而非转零、跳过或意外通过。

## 输入与方法绑定

- 含预热面板 522,385 行；研究区间 309,005 行、1,093 日、283 只，截止 2026-11-05。
  偏度逐值重算 522,385 行，mismatch=0、最大绝对差=0、容差=1e-10。
- K7 `r657_k7_cq_w0p25_source_score` 全窗 score SHA-256 为
  `1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06`，研究区间覆盖 1.0。
- R661A 对 2024-06-28、2025-10-13 的 ret_skew 前缀检查均 pass、
  mismatches=0、null_mismatches=0；仅为抽样验证，不声称全历史 PIT 证明。
- 预注册绑定 68 项以上输入/证据/代码哈希，另直接绑定实际 current-members、
  factor manifest、catalog snapshot、extension config 文件哈希和 Python/Polars/
  NumPy 版本。局部统计函数与 R661A/R634A/stats_v2 函数均有源码指纹。

## 独立审查与验证

DeepSeek 缺失值审查、统计审查和 PIT 审查均已返回实际只读意见。统计审查发现
full 面板日度最大标签导致整日剔除的错误；PIT 审查确认修正后无剩余 P0/P1/P2
阻断，并建议补足输入文件哈希及纯 `pit_clear` 判定，已实现。主代理继续负责
数值复算，不将子代理意见替代为统计证明。

实际主代理验证：R671 23 tests 通过，Ruff 通过，design-check 通过，真实面板
绑定与预注册 Pydantic 校验通过。合同、相关回归、三审计、diff check 的最终结果
以本阶段提交前实际命令为准；未冻结前不发布结果。
