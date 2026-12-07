# R609 AH premium 修复执行记录（2026-12-06 任务，2026-12-07 执行）

## 结论

**fail-closed：AH premium 数据未修复，v6 未构建，v5 原样保留。**

2026-08-31 连续性 gate 未通过：

| 字段 | 重算值（93 对主口径） | 旧 record | 绝对差 | 结论 |
| --- | ---: | ---: | ---: | --- |
| `ah_premium_median_20d` | 0.33517477857317857 | 0.36376960726281726 | 0.028594828689638696 | FAIL |
| `ah_premium_z` | -1.438781234431152 | -1.438781234431152 | 0.0 | PASS |
| `ah_premium_chg_1m` | -0.03960221072393283 | -0.03960221072393283 | 0.0 | PASS |
| `pairs` | 83 | 91 | 8 | FAIL |

- `ah_premium_z` / `ah_premium_chg_1m` 的 z 基底逻辑已经精确复原（见下节），但 `median_20d` 与 `pairs` 无法对齐。
- 按任务约束「append 的前提是重算 2026-08-31 与旧 record 逐值一致」，未写 `data/research/r600_repair/scans/r194_ah_premium_scan.json`，未构建 `alt_hs300_v6_2026_12_06`。
- `data/ext_data/alt_hs300_v5_2026_12_06` 未被触碰，v5 tree hash 保持
  `0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952`。

## 1. 输入与口径

旧 scan：
`data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r194_ah_premium_scan.json`
（102 条 monthly_records，最后 2026-08-31，sha256
`e94f5b8a583ff9f7edf76cf04034d4d86c3ef3a0c7a53bc5f81c389c1057ad98`）。

旧逻辑（`git show e0407aad:scripts/backtest_r194_ah_premium_scan.py`）：

1. H 收盘：`ak.stock_zh_ah_daily(..., adjust="")`，内部即
   `http://web.ifzq.gtimg.cn/appstock/app/kline/kline`
   `_var=kline_day{year}`、`param=hk{code},day,{year}-01-01,{year}-12-31,640,`，
   返回 `data.hk{code}.day`，**不复权**。
2. 汇率：`ak.currency_boc_safe()` 的「港元」列 / 100，`join_asof(backward)`。
3. A 收盘：`data/kline_daily_enriched` 的 `raw_close`。
4. `ah_premium = raw_close / (H_close * hkd_cny) - 1`；按日横截面 median；
   20 日 rolling mean（`window_size=20, min_samples=15`）。
5. 月末 expanding z（`_m >= 12`）+ 月度差分 `chg_1m`。

## 2. 配对重建

旧 `data/research/r194_ah/pairs.json` 与 `h_history.parquet` 整个目录缺失，
git 历史中只有脚本（commit `e0407aad`），没有数据文件。旧 scan 只保存聚合
`pairs` 计数，不含 pair 明细。按任务与主代理口径重建：

| 口径 | 来源 | pair 数 | 2026-08-31 有效 pairs |
| --- | --- | ---: | ---: |
| primary（精确名称） | `ak.stock_zh_ah_name()` 220 只 × r387∪r78 ever-member 名称精确匹配 | 93 | 83 |
| supplemented | primary ∪ r157（2018-2020）ever-member 名称精确匹配 | 98 | 83 |
| exploratory（东财 A 码） | 东财 AH 列表 A股代码 ∩ r157∪r387 ever-member | 126 | 101 |

说明：

- `ak.stock_zh_ah_spot_em()` 走系统代理时 `ProxyError`；重试期间曾成功取到
  211 行东财 AH 列表（A股代码/H股代码/名称），据此构建了 126 对探索口径，
  但正式 fetch runner 的东财请求 5 次重试均失败，因此 126 对仅作为诊断，
  未进入正式 gate。
- 名称匹配的 93 对与旧 limitations「Only 92 A-H pairs are available;
  HS300 membership is matched by name」数量接近，但 2026-08-31 只能 join 出
  83 对，少于旧 record 的 91。
- 尝试过规范化名称匹配（去「股份/集团/企业/控股/电力股份/高速公路」等后缀），
  得到 105 对、2026-08-31 join 88 对，仍不足 91，且 med20 反而更低
  （0.33985615707586225），不能作为旧口径。

## 3. 抓取产物

脚本：`scripts/repair_r609_fetch_ah_tencent.py`

输出目录：`data/research/r600_repair/r194_ah/`

| 文件 | 内容 |
| --- | --- |
| `pairs.json` | primary 93 对 |
| `pairs_variants.json` | primary / supplemented / exploratory 配对与诊断 |
| `h_history.parquet` | 98 只 H 股、2018-01-02..2026-12-04、158,114 行，列 `a_symbol/h_code/date/close` |
| `hkd_cny.parquet` | BOC 港元，8,102 行，1994-01-01..2026-12-07，列 `date/hkd_cny_100/hkd_cny` |
| `fetch_status.json` | 状态、行数、失败清单（本次 0 失败） |

抓取使用分年请求（2018..2026 每年一次，避免 640 根截断）、0.2s 间隔、5 次
重试；`_var` 年份不影响数据（已用 hk00939/hk01898/hk02318 验证
2026-08-31 收盘 9.500/12.130/56.550 与主代理实测一致）。

## 4. z 基底的关键复原

旧 scan 的 `month_rows` 不是 102 条 records 全量，而是**实际存在 A/H 日行情的
月末**：

- 2018-03-30（耶稣受难日，HK 休市）、2020-04-30、2024-03-29（耶稣受难日）
  三个月末在重建日序列中无行；
- 旧 records 对这三个日期用 `bisect` 取前一个 month_row 的值补齐；
- z 只在 99 个 month_rows 上计算。

按此逻辑重算，90 个非空 z 与旧 record **完全一致（max abs diff = 0.0）**，
2026-08-31 z = -1.438781234431152、chg = -0.03960221072393283，均与旧值相同。
这证明月末 z / chg 的方法论已复原；gate 失败点仅在 **2026-08-31 的
median_20d 与 pairs**。

## 5. 连续性 gate 明细

脚本：`scripts/repair_r609_build_ah_scan.py`
诊断：`data/research/r600_repair/ah_gate_diagnostic.json`

| 口径 | pairs | median_20d | z diff | chg diff | med20 diff | gate |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| primary 93 | 83 | 0.33517477857317857 | 0.0 | 0.0 | 0.028594828689638696 | FAIL |
| supplemented 98 | 83 | 0.33517477857317857 | 0.0 | 0.0 | 0.028594828689638696 | FAIL |
| exploratory 126 | 101 | 0.3556564645521945 | 0.0 | 0.0 | 0.00811314271062276 | FAIL |

旧值：pairs=91、median_20d=0.36376960726281726、z=-1.438781234431152、
chg=-0.03960221072393283；容差 1e-9，pairs 必须 = 91。

补充排查（均未改变结论）：

- 前复权（qfq）：126 对全量 med20=0.38163069094364427；93 对精确名称
  med20=0.3609176768139509。均不能同时满足 91 对与 0.36376960726281726。
- 汇率日期 ±1/±2 天：med20 变化 < 0.0004，不能解释 0.0286 差异。
- 2018-2026 全历史多目标子集搜索：即使允许任意剔除 11-12 对，9 个旧
  med20 目标的 SSE 最低仍约 1.6e-5（RMS ~1.2e-3），无法精确命中；说明
  旧 H/A 价格或旧配对集不是当前可观测数据的简单子集。

## 6. 阻塞原因

1. **旧配对缓存不可恢复**：`pairs.json` / `h_history.parquet` 缺失且无 git
   历史；旧 scan 只存聚合值，无法反推出 91 对的身份。
2. **A 股历史快照被重建**：`data/kline_daily_enriched` 的 2026 分区 mtime
   为 2026-12-02 23:28，已按当前名单回填（各月 300/301 只）；旧 scan
   （2026-10-19 生成）使用的 2026-08-31 A 股侧快照不可恢复。
3. **pairs 计数无法对齐**：93/98 对口径只有 83 个有效 pairs；东财 126 对
   口径有 101 个；旧 record 要求 91。
4. **median_20d 无法对齐**：所有可重建口径均低于旧值 0.36376960726281726，
   最小绝对差 0.0081（126 对口径），远超 1e-9 容差。
5. **东财 spot 代理不稳定**：正式 runner 的东财 AH 列表请求 5 次重试均
   `ProxyError`；探索期曾成功取到 211 行，但不能作为可复现的正式输入。

## 7. 未执行项

- 未写 `data/research/r600_repair/scans/r194_ah_premium_scan.json`。
- 未修改 `data/research/r600_repair/scan_overrides.json`。
- 未构建 `alt_hs300_v6_2026_12_06`；v5 保留。
- 未修改任何已发布 runner / result / prereg。
- 未写 `data/financials`。
- 未 commit。

## 8. 复现命令

```bash
cd /Users/ww/Project/hs300
backend/.venv/bin/python scripts/repair_r609_fetch_ah_tencent.py
backend/.venv/bin/python scripts/repair_r609_build_ah_scan.py
```

gate 失败时第二条命令退出码为 1，并写
`data/research/r600_repair/ah_gate_diagnostic.json`；不会写 scan。

## 9. 后续可选路径（需另行决策）

1. 找回旧 `data/research/r194_ah/pairs.json` 或 `h_history.parquet`（备份、
   另一 worktree、外部归档），按本脚本重跑 gate。
2. 找回 2026-10-19 前的 `data/kline_daily_enriched` 2026 分区快照。
3. 若两者都无法找回，只能在**明确的方法论变更**下另起 config（如
   `alt_hs300_v6a_ah_name_matched`），并在 prereg/result 中声明 AH 字段
   与旧 R194 不可逐值对齐；这不属于本次「append-only 修复」范围。
