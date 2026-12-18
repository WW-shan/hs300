# R800 运行前输入与端点覆盖补充绑定

本文件只补充运行前的数据绑定与非收益覆盖校验。R800 原预注册、runner、测试及计划均保留原字节；没有运行正式事件收益研究，没有写 ResearchLedger。

- 原预注册 SHA-256：3659636c9a5be8d558374da1e8e64bb5fd4adc07281b15b23286cdcac4337601
- 独立绑定 JSON：data/factor_research/research/r800_index_reconstitution_event_screen_full_input_binding.json
- 独立绑定 SHA-256：3b6361ccafc4fc0abb4b2086ae969986f9a23ab4b2698de7e07ea1ea57f36a03

## 实际输入内容

补充绑定逐文件记录原预注册、runner、测试、计划、R381 成员快照、R797 parquet/manifest、R793 和 R714 冻结结果的 SHA-256，并核对原预注册中已有的全部输入摘要。另对 runner 实际加载的合并价格面板进行规范内容哈希，不依赖文件 mtime 或覆盖行数代替内容。

| 面板 | 符号 | 日期 | 行数 | 规范内容 SHA-256 |
|---|---:|---:|---:|---|
| 合并 open | 422 | 1,094 | 456,330 | 3709c9e9b15bee01cd4b0156b3176ea0ea5697eaec8648ad0f9ca08d0551a7f8 |
| R797 实际贡献 | 122 | 1,094 | 132,646 | f5b9cb83ebcec9eae3bce3b61076d92850d493ec0d7d26f273c74c182f64629d |
| enriched 实际贡献 | 300 | 1,093 | 323,684 | 74d882c509df328383f3d5ce7810f6e0bd2b83e07538b44d7d48c8958118e9c8 |

区间为 2022-05-05 至 2026-11-05。R797 全库存有 160 个符号，其中 38 个不属于本轮窗口内的 422 只历史成员并集，因此实际贡献为 122 个；未因其在旧历史中出现而扩大本轮样本。合并面板的缺失价格符号为空，但这不代表每个事件都具备所需端点。

规范化算法：选择 `date,symbol,open`，按 `date,symbol` 升序排列；每行计算 `json.dumps([day.isoformat(), symbol, float(open_price).hex()], ensure_ascii=True, separators=(',', ':'))`，编码为 ASCII 并追加一个 LF；对所有行直接连接后的字节计算 SHA-256，无表头。日期列表、符号列表另以排序后的紧凑 ASCII JSON 数组计算摘要，无尾部 LF。

凡本轮窗口内存在有效 R797 价格的符号，整个窗口使用其补齐序列；其他符号沿用 enriched。同一符号不会跨来源或复权锚拼接。生成绑定时重新加载价格两次，规范内容摘要一致。

## 端点覆盖

沿用原事件集合、5/10/20 日和最低 30 只基准。只检查正数、有限 open 对应的 symbol、date 是否存在，不计算股票、基准或异常收益。生成过程中已将收益计算、汇总、execute、run_study 和发布入口替换为立即报错，确保绑定不会调用收益或发布路径。

事件日后严格下一交易日开盘为进入日，退出日为进入日的日历索引加冻结期限。事件仅比较当前快照及前一快照；基准只取前一快照的唯一成员并排除事件股，逐股只计一个权重。R381 没有经过验证的历史 available_at 或 vintage，仍只属于 reconstruction_proxy，不能证明事件在当时已经公开。

原始事件日 14 个，纳入、剔除各 136 个事件。端点校验保留全部原始事件分母，缺价或退出超出截止日均不填充。

| 类别 | H | 原始事件 | 端点覆盖事件 | 覆盖事件日 | 股票端点缺失 | 日历尾部不足 | 基准只数范围 |
|---|---:|---:|---:|---:|---:|---:|---|
| addition | 5 | 136 | 135 | 13 | 1 | 0 | 297–300 |
| addition | 10 | 136 | 134 | 13 | 2 | 0 | 296–300 |
| addition | 20 | 136 | 134 | 12 | 1 | 1 | 298–300 |
| removal | 5 | 136 | 132 | 10 | 4 | 0 | 296–299 |
| removal | 10 | 136 | 132 | 10 | 4 | 0 | 295–299 |
| removal | 20 | 136 | 132 | 10 | 3 | 1 | 297–299 |

主期限两类覆盖事件数分别为 134 和 132，满足原每类 20 个事件边界。所有可用股票端点对应的基准均达到 30 只，没有重复基准成员或事件股自身权重。原 runner 的 MIN_EVENT_COUNT 仅检查原始事件数；本独立校验确认的是当前精确价格面板下的有效主期限覆盖，不改变门槛、方向或选择规则。

独立 JSON 保留全部 17 个无效事件与期限组合。缺价包括 600837.SH、601989.SH、688072.SH 和 601059.SH 的端点缺失；2026-10-19 的 H20 组合因固定截止日不足而截断。无效组合不做前值填充、零填充、替代标的或降低基准门槛。

原始 14 个事件日不能当作 20 日有效事件日数；20 日覆盖的纳入事件日为 12 个、剔除为 10 个。聚类样本仍很少，窗口可能重叠，不能据此声称独立显著性或可交易组合收益。

## 原报告列含义

冻结 `render_markdown` 的“有效事件”列使用 `event_date_cluster.n`，实际上是聚类事件日数，与相邻“事件日”列相同。股票事件数应读 `metrics.event_study.<event_type>.<horizon>.event_level.n`。正式运行后由主代理新增附录，同时披露真实股票事件数与聚类日期数，保留原始报告字节。

## 已执行验证与运行前要求

已执行命令：

```bash
cd backend
uv run --frozen pytest tests/test_research_r800_index_reconstitution_event_screen_full.py tests/test_research_r793_index_reconstitution_event_screen.py -q
uv run --frozen ruff check ../scripts/research_r800_index_reconstitution_event_screen_full.py tests/test_research_r800_index_reconstitution_event_screen_full.py
uv run --frozen python ../scripts/research_r800_index_reconstitution_event_screen_full.py --design-check
uv run --frozen python ../scripts/research_r800_index_reconstitution_event_screen_full.py --preflight
```

实际结果：

- 在 backend 运行 R800 与 R793 focused pytest：12 passed in 1.11s。
- 对 R800 runner 和测试运行 Ruff：All checks passed。
- R800 design-check：136/136 原始事件，14 日期，422 符号，1,094 日期，456,330 行。
- R800 preflight：原预注册 SHA 3659636c9a5be8d558374da1e8e64bb5fd4adc07281b15b23286cdcac4337601，preflight pass。
- 本补充绑定端点审查：合并价格规范内容 SHA 3709c9e9b15bee01cd4b0156b3176ea0ea5697eaec8648ad0f9ca08d0551a7f8；有效主期限 134/132；无 benchmark 少于 30；无收益计算。

预注册已存在，未再次执行冻结命令或覆盖它。正式执行前仍须主代理统一完成合同声明、签署提交、推送及远端核对。本次未运行 run，未发布研究结果。

冻结 runner 的普通 preflight 不校验 enriched 内容。实际运行前后应按上述规范重算合并价格摘要并与独立绑定比较；变化即停止，不能以行数相同代替内容匹配。规范内容摘要是输入标识，不是完整价格备份。
