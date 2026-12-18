# R803：真实输入严格过去宏观阈值预检

状态：**真实输入无收益预检通过；未冻结预注册，未计算 IC、收益或撮合**。输入截止 2026-11-05。宏观快照没有逐条 \`available_at\`/vintage 链，因此只能标记为 \`reconstruction_proxy\`，不能宣称历史 PIT 或独立样本外确认。

脚本[preflight_r803_real_inputs.py](../../scripts/preflight_r803_real_inputs.py)复用 R802 的本地行情、财务、股东和扩展因子装配，以及 \`materialize_scores\` 纯叶函数。旧版本使用 R576 全训练中位数；新版本精确调用 R707 \`trailing_t1_states\`：信号日前一条观察、最近 252 个有限观测的中位数、平局归 low、缺失不前填。没有调用 R654 高层 loader、未来收益标签、\`run_with_evidence()\`、撮合器、账户、订单、发布或 ResearchLedger。

真实输入包含 283 只固定池和本地宏观日期轴。预检记录每个确认宏观配对的阈值变化、有限阈值覆盖、缺失状态、新旧评分差异和来源哈希。R714 静态对照在新旧 gate 下逐值不变；增强评分变化仅说明校准确实进入评分，不表示收益改善。prefix 检查只验证新 gate 在截断输入下保持自身前缀一致，不能恢复宏观数据的历史可见时间。

验证结果：定向测试 **40 passed**；Ruff 通过；真实命令返回 \`real_input_preflight_run=true\`、\`r714_control_unchanged=true\`、\`historical_pit_pass=false\`。本机报告 \`/tmp/r803-real-root-3.json\` SHA-256 为 \`86afa08bf79cdb5855823ddb95d5f93d07abda5e636fbb98e43db085458197cc\`。脚本 SHA-256 为 \`bdf6ae0a68a680e70accb92b4776ddeb27c359f2320d341a6d97a18824731f41\`，测试 SHA-256 为 \`3a95f74a2cb39bb525418f7f865be073fff465b5f3bd41ef32b5e378a9bfd1dc\`。预检同时绑定行情分区、扩展宏观数据集、财务/股东快照、配对证据和旧/新 gate、宏观值、评分指纹。

该预检仍受 R577A 配对曾使用 validation、财务和股东历史修订、固定池幸存者偏差等限制。任何真实旧曲线重放或新收益测量仍须先冻结最终 conditional preregistration、签署提交、推送并核对远端摘要。
