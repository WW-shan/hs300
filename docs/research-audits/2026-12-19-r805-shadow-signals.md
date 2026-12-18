# R805：R714 历史无账户影子信号、动态成员输入前缀一致与模拟盘执行边界（2026-12-19）

本审计对应 [研究目标](../research-goal.md) 顺序 4，收口三个模拟盘前问题：

1. 验证唯一当前对照 **R714（`static13_cq`）** 在真实 `StrategyEngine` 上的固定池与历史动态成员池无账户影子信号；
2. 验证历史动态成员池五个截点从原始局部数据截断重建后，18 个 R714 评分阶段是否与完整物化一致；
3. 明确 `paper_ready` 现状、`paper_execution` 的冻结规则与账户执行近似边界，并给出模拟盘建议。

本轮全部检查均为只读预检，**未计算收益或 IC，未调用撮合器，未创建/绑定模拟账户，未下达委托，未启动定时任务或前向采集**，`active_version` 仍为 `null`。

---

## 一、R714 历史无账户影子信号（`scripts/preflight_r805_shadow_signals.py`）

- 隔离方式：复跑已通过 `scoped_matrix_cache` 将 `.backtest_matrix_cache` 重定向至 `/tmp` 临时视图（以目录+只读符号链接暴露既有缓存分片，使 `os.utime`/build/prune 均不触及 `data/`）；运行前后对 `data/` 执行 `find data -newer <marker>`，确认 **0 文件写入**。注：此前初版未重定向矩阵缓存，不能宣称初版预演从未触及 `.backtest_matrix_cache`。
- 复跑命令（只读、输出至新 `/tmp` 文件）：
  `PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR=/tmp/r805_numba_cache uv run --frozen python ../scripts/preflight_r805_shadow_signals.py --output /tmp/r805_shadow_final_1797613808_54023.json`
- 报告 SHA-256：`c324481fc279eb219aed850d59318c9b1322daa881951765b67359b5875ad297`

### 1.1 固定 283 池五个历史截点
- 截点：`2022-12-30`、`2023-12-29`、`2024-12-31`、`2025-10-13`、`2026-11-05`
- 候选数：`10 / 12 / 14 / 18 / 15`；退出信号数：`104 / 99 / 53 / 55 / 69`
- 摘要 SHA-256：`c31a47444b5553111ab31215c501a8d7b8bb356e6c7188f01825cf8966fe89ce`（与上次复跑一致）

### 1.2 历史动态成员池（R802 full 2x，422 股、1,169 交易日）
- 源预注册核验：`research_r802_dynamic_membership` 预注册 SHA-256 `7f21da78d4da0ff3f30dbdbeab90d7916090f0ff594472399604b36970d78d04` 通过。
- **全轴逐日引擎对照**：在 `member_strategy` 与共享 `slice_market_data_matrix` 上对全部 **1,169 个交易日** 逐日运行真实 `StrategyEngine.run`，并与批量 `signal_matrix` 的 `entry`、`exit`、`entry_signal_code/ids`、`exit_signal_code/ids`、`score` 及候选排序逐日比对，**全部 1,169 日 0 漂移**。
- 保留的 19 个观测日（5 个截点 + 14 个成员移出日）：
  - 5 个截点候选数：`12 / 11 / 15 / 17 / 15`；退出信号数：`240 / 202 / 218 / 191 / 190`（含非成员强制退出信号，并非实际持仓卖出）。
  - 14 个成分移出日共覆盖 **136 次移出**，其中 **4 次缺当日收盘价**，均与批量退出信号精确一致。
  - 最后截点 `2026-11-05` 的 `next_open_session` 为 `null`（固定研究区间无后续行情）。
  - 摘要 SHA-256：`6d036d6aa7d717361f39701fdf8cf6c8e4376afd081de55e5a13173d6625c4e4`
- 信号意图边界：所有 `next_open_intents` 均标注 `quantity=null`、`account_bound=false`、`not_orderable=true`、`conditional=true`，不模拟现金、槽位、T+1、停牌、涨跌停或成交滑点。

---

## 二、动态成员输入截断前缀重算（`scripts/preflight_r805_member_prefix.py`）

- 目的：检验 R802 动态成员矩阵对应的 R714 评分是否会在加入未来输入行后倒改历史截面分数。
- 方法：在五个截点将日线、R381 成员快照、扩展因子、财务归一化可见日期（TTM 衍生前）、分红及股东公告日期统一截断至 `<= as_of` 后内存重建，再与 R802 完整物化评分逐阶段比对（13 项核心因子、`uf_cash_quality`、`core_score`、`_r657_rank_cash_quality_raw`、`_r657_rank_cash_quality_residual`、`static13_cq`，共 **18 个阶段**）。
- 复跑命令：`PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR=/tmp/r805_numba_cache uv run --frozen python ../scripts/preflight_r805_member_prefix.py --output /tmp/r805_prefix_final_1797613808_54023.json`
- 报告 SHA-256：`18603d9189ab44c969c40259cf66a4a74f4900f963b2377951642658ac6e8f75`
- 结果：**五个截点全部通过（`passed=true`）**，完整成员日轴精确一致，全部 18 阶段最大绝对差 `0`、无无穷值、无空值掩码漂移：

| 截点 | 累计成员日 | 当日成员数 | 校验阶段数 | 结果 |
| --- | ---: | ---: | ---: | --- |
| 2022-12-30 | 49,500 | 300 | 18 | exact (0 diff) |
| 2023-12-29 | 122,100 | 300 | 18 | exact (0 diff) |
| 2024-12-31 | 194,700 | 300 | 18 | exact (0 diff) |
| 2025-10-13 | 250,500 | 300 | 18 | exact (0 diff) |
| 2026-11-05 | 327,900 | 300 | 18 | exact (0 diff) |

- 边界：仅证明“在现有本地快照下代码前向截断一致”，**不证明严格历史 PIT**（R381 成员为 `reconstruction_proxy`，财务快照与公告日期回退/修订限制仍在）。

---

## 三、可加载模拟盘候选、现状与执行近似边界

### 3.1 当前 `paper_execution` 与 `paper_ready` 真实能力
1. `backend/app/custom/paper_execution/snapshot.py` 的 `make_snapshot` 显式拒绝 `research_only` 策略及缺失字段；`preview` 仅生成冻结快照，`bind` 会直接把绑定置为启用状态（因此当前不得调用 `bind`）。
2. 当前仓库唯一已接入 `data/strategies/paper_ready` 且可加载的策略是 `paper_ready_hs300_liquidity_anchor_v1`：
   - 定位：**仅作为模拟盘执行管道锚点**（验证策略加载、排序、次日开盘成交、涨停阻断、缺行情保持待成交与 T+1 卖出限制，见 `backend/tests/test_paper_ready_anchor_execution.py`），**不代表已确认 alpha**。
   - 具体准确性限制：该锚策略将 2026-12-07 成分快照固定使用至 2027-01-06，期间 HS300 成分调整不会自动反映。
3. **R714（及 R775/R794）尚未迁移为可直接绑定模拟仓的 `paper_ready` 策略**：
   - R714 依赖离线组装的 13 项 `ext_alt_hs300_*` 与 `uf_cash_quality` 残差面板及历史成员映射，尚未接入按日增量同步与在线特征构建链；
   - 固定池 R794 尚未在动态成员与修正宏观校准下重测，且其资产周转率输入仅覆盖 283 股，**不作为模拟候选**；
   - 严格过去宏观校准版 R775（R804C/R802）在固定池 2x 全期弱于 R714（16.742% vs 19.107%），在动态池 2x 全期略高于 R714（13.704%/−14.450% vs 12.652%/−18.208%），但近期与验证期均无正样本外确认，目前仅留作观察对照。

### 3.2 回测到模拟盘的已知执行差异（不可忽略）
依据 `backend/app/custom/paper_execution/snapshot.py` (`DIFFERENCES`) 及现有账户/公司行动审计：
- **最低佣金 5 元**：模拟仓存在每笔 5 元最低佣金，历史回测按比例费率计算无此下限；中小资金账户在等权 10 仓下成本会高于回测。
- **次日开盘盘后记账与跳空**：收盘确认信号、委托交模拟仓按次日开盘撮合且盘后记账；参考价估算仓位与次日跳空、可卖资金、整手/涨跌停顺延会产生仓位与成交偏离。
- **整笔成交与冲击成本**：模拟仓不模拟盘口深度与大单市场冲击；保护性风控依赖新鲜实时快照，无法重放两次快照之间的盘中路径。
- **公司行动与权益 `pending` 边界**：未核验分红送转/配股等公司行动会保持 `pending` 并暂停净值定版（缺权威登记日、到账日、上市日及税务扣除来源），不得将该状态当作最终可比净值。
- **期末平仓差异**：历史回测期末强平/估值口径不适用于持续运行的模拟盘。
- **九项上游未用自定义因子告警**：加载服务时 9 个旧 `cf_*/uf_*` 注册失败告警仍存在，均不属于 R714/R775 依赖链（两套实际评分指纹已独立核验）。

### 3.3 模拟盘进入建议（不做自动绑定）
1. **第一阶段（仅管道验收）**：在用户独立批准进入前向观察后，先以 `paper_ready_hs300_liquidity_anchor_v1` 做小范围受控模拟盘管道测试（验证日终同步、次日开盘撮合、涨跌停/停牌顺延、T+1、5 元最低佣金与公司行动 `pending` 暂停机制），不以该锚点收益作为 alpha 判断。
2. **第二阶段（策略迁移前前提）**：若要将唯一当前研究对照 **R714** 上模拟盘做前向受控观察，须先完成独立的工程迁移评审与实现：（a）将 13 项核心因子与现金质量残差接入在线日频输入（含缺失值/新成分股 fail-closed 处理）；（b）对接动态 HS300 成分接口（替代固定快照）；（c）单独走 `paper_ready` 准入、签名和用户明确批准，不绕过 `research_only` 门禁。

---

## 四、测试与代码验证

- 新增/更新脚本与测试：`scripts/preflight_r805_shadow_signals.py`、`scripts/preflight_r805_member_prefix.py`、`backend/tests/test_preflight_r805_shadow_signals.py`、`backend/tests/test_preflight_r805_member_prefix.py`、`backend/tests/test_research_paper_readiness.py`、`backend/tests/test_paper_ready_anchor_execution.py`。
- Ruff 检查通过；聚焦测试（含 `test_preflight_r805_*`、`test_preflight_r806_*`、`test_research_paper_readiness.py`、`test_paper_ready*.py`）共 **69 passed**（非全仓后端/前端测试套件）。
