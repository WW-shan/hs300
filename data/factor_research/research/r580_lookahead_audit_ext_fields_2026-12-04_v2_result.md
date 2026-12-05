# R580-LA2 另类因子字段前视审计（v2）

> 只读审计：不抓取外部数据、不写入 K 线分区、不重写任何冻结产物。
> 本报告不重新选样、不重新回测、不晋升版本。

## 0. v2 变更说明

- v2 取代 v1（R580-LA，台账 seq 214 / `lr_ada1d2ebc38da9711d6d4e4d`）。v1 的 runner 缺少契约审计要求的**顶层字面量** `RESEARCH_TYPE` / `RESEARCH_PREREGISTRATION` 声明，导致 `contract_errors=1`；v2 补齐声明并作为新 research_id 重新发布，v1 字节保持不变。
- v1 把存储值称为 “forward difference”，数值上成立但**符号不精确**。v2 明确：存储值 = `本月 − 下月`，即「下月差分取负」。
- v1 只列出了 1 个引用该字段的活跃策略；v2 补上第二个（`ai_hs300_industry_macro_combo.py`）。

## 1. 摘要

- 审计字段：**109** 个（config 与 parquet schema 一致 = True）
- 确认缺陷：**1** 个 —— `m1_m2_scissors_chg_1m`
- 静态扫描：`build_alt_factor_data.py` 中「同一语句内 shift/rolling 早于 sort」的语句 **1** 处
- 已发布晋级结论是否被污染：**否**（见 §6）

## 2. 方法

1. 逐语句扫描 `scripts/build_alt_factor_data.py`，找出 `shift`/`diff`/`rolling_*` 早于同一链式 `sort` 的位置；
2. 对全部 109 个字段逐一核对构造链（sort→shift/rolling、asof 方向、有效日期、法定披露截止日）；
3. 用真实数值对照验证可疑字段：把存储值与真实后向/前向差分逐行比较；
4. 追查每个缺陷字段的全部消费方，判断是否进入 finalists/admitted/promoted。

## 3. 已确认缺陷

### `m1_m2_scissors_chg_1m`

根因（`scripts/build_alt_factor_data.py:1047-1067`）：

```python
.with_columns((pl.col("m1_m2_scissors") - pl.col("m1_m2_scissors").shift(1))
              .alias("m1_m2_scissors_chg_1m"))
.sort("effective_date")   # sort 在 shift 之后
```

原始 `money_supply.parquet` 行序为降序（['2026年10月份', '2026年09月份', '2026年08月份']），因此 `shift(1)` 取到的是时间上更晚的一行，存储值 = **下月差分**。

| 指标 | 值 |
| --- | ---: |
| resolved_rows（distinct daily） | 2150 |
| 等于后向差分 `本月−上月` | 98（0.04558140） |
| 不等于后向差分 | 2052（0.95441860） |
| 等于 **下月差分取负** `本月−下月` | 2150（1.00000000） |
| 等于 **下月差分本身** `下月−本月` | 100（0.04651163） |

铁证：`2026-10-16` 的存储值为 `-1.3000000000000007`；真实后向差分 `-0.5999999999999996`；`下月−本月` = `1.3000000000000007`；`本月−下月` = `-1.3000000000000007`。存储值与后者逐位相等。

> 符号语义：stored == -(next_month - current_month) == current_month - next_month; this is the negated forward difference, not the trailing one-month change

**范围**：v1 / v2 / v3 三个 ext 数据集在同一日期存储同一值，缺陷覆盖 2018-01-02 → 2026-11-13。

## 4. 已验证安全

| 类别 | 数量 | 结论 |
| --- | ---: | --- |
| change_or_diff | 31 | 全部按时间升序后计算 / 为截面或水平量 |
| level_or_flag | 24 | 全部按时间升序后计算 / 为截面或水平量 |
| negated_low | 14 | 全部按时间升序后计算 / 为截面或水平量 |
| rolling_days | 32 | 全部按时间升序后计算 / 为截面或水平量 |
| zscore | 8 | 全部按时间升序后计算 / 为截面或水平量 |

- `m1_m2_scissors`：backward 2163/2163，forward 仅 171/2150 → 安全
- `m2_yoy`：backward 2163/2163，forward 仅 374/2150 → 安全
- `shibor_3m_chg_20d`：与真实 `shibor_3m.shift(20)` 一致 2150/2150
- `etf_share_chg_1m`：与真实月环比一致 1412/1412
- `cs_spread_60d`：`shift(-1)` 后立刻 `shift(1)` 归位，滚动窗口为 trailing；源码注释与实现一致
- `_mainline_daily`：显式 `date + 1 day` 后才 join_asof，避免同日涨停信息
- 事件类（insider/holder/lhb/block_trade/forecast/express/repurchase）：`bisect_right` 使公告日后下一交易日才生效
- 财务 4Q 类：`statutory_deadline + 1 day` 作为有效日，`rolling_sum(4)` 为 trailing
- r194/r196/r197/r198/r199/r201/r203 预计算 z-score：从 git 历史读取构建脚本，均为 `cum_sum / cum_cnt` 展开 z，不含未来

## 5. 未能判定

无字段在本层无法判定。两点边界：

- 上游 provider 是否对每一行打上真实发布时点，本审计不证明；本审计只证明本地管道的时序方向。
- `market_emotion_score` 等 5 个 regime 字段的**上游** `regime_history` 由 `regime_builder` 生成；该模块无 shift/rolling，按日截面计算，本审计按安全处理，但其宇宙口径问题属于 T2 的分区隔离议题，不是前视。

## 6. 影响面追踪

| 产物 | 用法 | 是否晋级 |
| --- | --- | --- |
| R575 | `deferred_market_level` 登记（n=42），未评估 | 否（rejected） |
| R576 | conditioner；13 个 pair，pass_gate=0；finalists 中含该字段=0 | 否（0 个 finalist） |
| R577 | 指标中出现 | 否（rejected） |
| R577A | 指标中不出现 | 是，但不依赖该字段 |
| R578 | 18 个门控宏观中含 `m1_m2_scissors`（level），不含 `_chg_1m` | 是，但使用安全字段 |
| R460 | 作为 conditioner 评估 4 个单元，通过 0 个 | 否（pass_rows=[]） |
| alt_hs300_regime_5d_20d | 排名 31/38 | 否（排名尾部） |
| alt_hs300_rank_ic_5d | 明确排除（excluded_market_level_factors） | 否 |

**结论：没有任何已发布的晋级结论被 look-ahead 污染。** 受污染的是非晋级统计（R460/R576/regime 排名），应作为负知识保留。

### 6.1 活跃策略（前瞻性风险，非已污染结论）

| 策略 | research_only | 硬开仓闸门 | `.iterations` 下 |
| --- | --- | --- | --- |
| `ai_hs300_macro_liquidity_quality.py` | True | True | False |
| `ai_hs300_industry_macro_combo.py` | True | True | False |

两个策略都 `REQUIRED_FEATURES` 含该字段且 `> 0` 是硬性开仓闸门，但都是 `research_only=True`、不在 `.iterations` 下、也没有已发布的收益结论 —— 因此是**前瞻性风险**，不是已被污染的结论。修复该字段前，二者不得作为因子或开仓依据。

## 7. 修复方案设计（只设计，不实施）

1. 把 `.sort("effective_date")` 前移到 `shift(1)` 之前（或先按 `month_date` 排序）；
2. 重新生成 ext_data（v4），保留 v1/v2/v3 字节不变；
3. 重算所有消费 `m1_m2_scissors_chg_1m` 的非晋级统计（R460/R576/regime 排名），以 amendment 引用原 SHA-256；
4. 增加回归测试：对月度差分字段断言「存储值 == 后向差分」，并覆盖降序原始输入。

## 8. 已知限制

- v2 supersedes R580-LA (seq 214) because the v1 runner lacked the top-level literal RESEARCH_TYPE and RESEARCH_PREREGISTRATION declarations required by the contract audit
- v2 states the sign explicitly: the stored value is current_month - next_month (the negated next-month difference), not the trailing one-month change
- two live research-only strategies hard-gate on the defective field (ai_hs300_macro_liquidity_quality.py and ai_hs300_industry_macro_combo.py); neither is under .iterations and neither has a published return conclusion, so the exposure is prospective rather than contaminated
- read-only audit: no external data fetched, no ext_data partition written, no frozen result rewritten
- the audit verifies temporal ordering of the local builder pipelines; it does not prove that upstream providers stamp every raw row with its true publication timestamp
- the r196/r197/r199/r201/r194 scan builders were pruned from the working tree in 0d83fd6c; their trailing expanding-z logic was read from git history, not from a live runner
- the m1_m2_scissors_chg_1m defect is present in every ext dataset built by the shared builder (v1, v2 and v3), so the whole 2018-01-02..2026-11-13 span is affected
- no promoted conclusion consumes the defective field, but non-promoted contaminated statistics remain inside R460, R576 and the regime ranking artifact

## 9. 待用户审批清单

- 停用或修正两个引用该字段的 research_only 策略（当前仅披露）
- 修改 `scripts/build_alt_factor_data.py`（当前禁止）
- 重建 ext_data v4 并写入新分区（当前禁止）
- 重算 R460/R576/regime 排名的 amendment（需新文件名）
