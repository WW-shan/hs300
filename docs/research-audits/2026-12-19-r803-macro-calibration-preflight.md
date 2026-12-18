# R803前置检查：严格过去宏观阈值的合成接线

状态：**合成预检通过，真实输入重建和收益测量未运行**。本文件不是收益结果、正式预注册、历史PIT证明或模拟盘迁移验收。原冻结R775/R794及其代码保持原字节，历史截止仍为2026-11-05，`active_version=null`。

[薄预检脚本](../../scripts/preflight_r803_macro_calibration.py)直接复用R707 `trailing_t1_states`：观察值取原日期轴上一行，阈值仅取信号日前最近252个有限观测，中位数平局归low，缺失观察不前填。临时适配精确定位R654实际使用的缓存R576模块，成功和异常后都恢复原函数；不把同名模块导入误当作同一调用对象。

脚本默认仅生成320个合成宏观日期、240行合成股票日，评分通过R802 `materialize_scores`及R794现有叶表达式完成。未读真实行情/财务数据，未调用历史高层`build_scores`、未来收益标签、IC、撮合器、账户、订单或数据源。合成日期与数值不构成真实研究样本。

## 验证结果与边界

- R768、R769、R775、R794四腿各有78个有限分数变化，作为修正实际进入评分的正控制；R714静态对照逐值不变。分数变化不是收益改善证据。
- 截断后的宏观状态和叶级分数与完整合成输入的对应前缀一致；异常恢复、252观测边界、平局、缺失/非有限值、重复日期、截止日和CLI失败退出均有覆盖。
- 主代理新鲜运行R803、R707与R802信号三组测试：**37 passed**；R803专属10项。Ruff通过，合成CLI退出0、`passed=true`。另一名子代理独立复审及同组测试通过，未发现阻断问题。
- `real_input_preflight_run=false`、`historical_pit_pass=false`、`paper_migration_complete=false`。R577A宏观配对使用过validation，且财务/宏观等历史版本仍受限；修正阈值不能恢复独立样本外证据。

R654高层装配还会把重算分数与旧冻结分数比较；本适配器**不代表原高层加载器已修复可用**。后续真实评分应继续用R802纯叶路径，显式绑定旧/新gate和相同输入，避免旧分数断言和隐含未来收益标签。真实输入上的截断、评分差异及最终信号检查仍待完成。

## 可复现绑定

脚本SHA-256：`f97db52fb600fff342cd251d79e834f5df602f9590b2e460984b800eccbc4d3b`；[测试](../../backend/tests/test_preflight_r803_macro_calibration.py)SHA-256：`9852214951db099f28735a18bc77c128fbe5791d98aeb460a57caba4e3999642`。主代理完整合成报告存于本机`/tmp/r803-macro-root-independent-20261218.json`，SHA-256为`b45aa24b388fa31d7b87e11aa65365d8f5fe603e069eacf8a48c3108a35ca0e1`；临时报告不入收益台账。

```bash
cd backend
PYTHONDONTWRITEBYTECODE=1 uv run --frozen pytest tests/test_preflight_r803_macro_calibration.py tests/test_research_r707_macro_timing.py tests/test_preflight_r802_signal_equivalence.py -q
uv run --frozen ruff check ../scripts/preflight_r803_macro_calibration.py tests/test_preflight_r803_macro_calibration.py
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python ../scripts/preflight_r803_macro_calibration.py
```

下一步按[条件性影响设计](2026-12-19-terminal-macro-impact-design.md)补真实输入和矩阵/配置绑定，冻结并签署推送后再测量。末端影响固定原评分与成员，宏观影响固定修复撮合与成员；任何真实旧曲线重放也属于收益计算，不能在冻结前试跑。不新增窗口、配对、权重或完整2×2收益搜索。
