# R802 前序检查：原283池全轴评分复现与五截点引擎信号等价

状态：**无收益只读预检通过；不构成历史PIT证明、R802正式结果、paper迁移或候选晋升。** 该检查在原283只股票、2022-05-05至2026-11-05本地历史输入上，复现冻结评分并抽查实际 `StrategyEngine` 接线。未计算IC/收益，不调用撮合器、账户、订单、发布器或数据源。

## 结论范围

- 评分/信号检查轴为 **1,093个交易日期**；原始输入装配另含历史预热，共 **522,385行股票日记录**，两者不是同一统计范围。R714静态对照、R775混合候选及R768/R769两腿，在f1、f2、f3、train、validation、full、recent七个冻结窗口的评分哈希均精确匹配；各窗口market日期/证券轴/收盘价哈希也匹配。
- 在 **5个预定as-of截点**（2022-12-30、2023-12-29、2024-12-31、2025-10-13、2026-11-05），重新截断并生成原始输入及28个评分阶段；评分阶段逐值精确一致。真实 `StrategyEngine` 的entry/exit集合、有序候选、选中float32分数和signal ID均与批量矩阵路径一致。
- 批量 `SignalMatrix` 覆盖全1093日；真实 `StrategyEngine` 仅实跑上述五个截点，**不是1093日逐日引擎检查**。
- 对照未覆盖的默认过滤字段已补齐：复用引擎实际effective basic filter（价格3–300、总市值下限10亿元、成交额下限2000万元、排除ST及上市30日内股票等）；holder预热也使用原候选计算所需的完整日期轴。
- 预检字段 `passed=true`、`code_equivalence_pass=true`；`historical_pit_pass=false`、`paper_migration_complete=false` 是本次明确保留的结论，不是漏填状态。

## 可复现绑定

主代理独立运行与实现代理结果的完整JSON SHA-256一致：

`d24df0e226d5704bc5ba087b36ce6df42ab56ec7462714a9a9b80fee5f8b6acc`

完整机器报告保存在本机 `/tmp/r802-signal-root-independent-20261218-final.json`，不入库；实现代理报告路径为 `/tmp/r802-signal-root283-20261219-04.json`。两份完整报告哈希相同。独立报告中的三组输入树摘要为：价格 `8b66d84af0d388547dec6a2d1762e03475e43f7a29abe1c38e6dff6855f38094`、核心与宏观扩展 `ffd699175a2868e5990cc74c099806324624efe7b7b1b9f0501aa288186a1e86`、原283持有人 `e856ee8efe9b4a075838e895f502337dbf07c29041dd1bade2245515b785ed99`。摘要算法为排序后的相对路径与各文件SHA-256字节绑定。

实现脚本 [preflight_r802_signal_equivalence.py](../../scripts/preflight_r802_signal_equivalence.py) SHA-256：`fcf826b59eed9e8972f39efcf563d1b323ea76e74581c403db0ebd493eb6c716`；测试 [test_preflight_r802_signal_equivalence.py](../../backend/tests/test_preflight_r802_signal_equivalence.py) SHA-256：`a115461a8a8257c01318ff6326870d2f13c428ea5d19375aa5d041e2b2c0b7d5`。脚本保留原始全训练宏观阈值作代码复现；截断重建不重新校准阈值，因而不把复现误称PIT。

```bash
cd backend
NUMBA_CACHE_DIR=/tmp/hs300_r802_signal_numba PYTHONDONTWRITEBYTECODE=1 \
  uv run pytest tests/test_preflight_r802_signal_equivalence.py -q
uv run ruff check ../scripts/preflight_r802_signal_equivalence.py \
  tests/test_preflight_r802_signal_equivalence.py
NUMBA_CACHE_DIR=/tmp/hs300_r802_signal_numba PYTHONDONTWRITEBYTECODE=1 \
  uv run python ../scripts/preflight_r802_signal_equivalence.py \
  --output /tmp/r802-signal-new.json
```

主代理新鲜验证：**12 passed**、Ruff clean、完整预检 `passed=true`；实现代理此前相同测试及lint亦通过。差异辅助函数对±Infinity均判不等价，NaN掩码与轴不匹配有负例。输出仅允许写入新的直接 `/tmp` 文件。

## 不能从此结果推断什么

原R775及R794经R715→R654→R576使用2022-05-05至2024-12-31全训练中位阈值。f1、f2及f3早期的校准含之后训练观测；固定旧阈值后prefix精确匹配只证明实现复现，不证明当时已可得。原冻结R775定义仍保留供等价核验，拟研究/拟模拟增强候选需要另立宏观修正版。R714关闭宏观与EP，不受**这一项阈值校准**影响，但其他财务修订、历史成员、行业及选池PIT限制继续存在。验证期曾参与宏观配对选择的限制也不会由滚动阈值修正消除。

本检查没有逐笔执行撮合、历史成员动态重算、真实账户输入装配或收益影响分析。故下一步是：先实现并合成/截断验证严格过去阈值的最小新定义；后续冻结R802前明确R775原版还是修正版，固定成员池内同定义比较。末端撮合影响在固定原评分和成员时估计；宏观修正影响在固定撮合和成员时估计。二者是条件性影响，不需要为归因新设完整2×2收益网格；如研究问题改变再另行预注册。
