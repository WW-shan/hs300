# R600 — R577A 宏观数据修复执行记录

> 数据工程执行记录；不发布 ResearchLedger、不 commit、不覆盖任何冻结证据。
> 执行日期：2026-12-06；代码基线：`934e5a09 feat(research): add R599 null-aware macro voting mechanism audit` + 本次未提交改动。
> 目标：按 R600 可行性报告修复宏观字段并构建 `alt_hs300_v5_2026_12_06`。

## 0. 状态摘要

- **已修复 6 个字段**：`hs300_turnover_z`、`margin_safety_z`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`shibor_tightness_z`、`hsi_rel_hs300_20d`。
- **阻塞 2 个字段**：`ah_premium_z`、`ah_premium_chg_1m`；`ak.stock_zh_ah_spot_em()` 在当前环境返回 `ProxyError`（`push2.eastmoney.com`），按 fail-closed 未构造替代 pair 集，v5 仍使用旧 scan，最后非空日为 `2026-10-16`。
- **同源修复的兄弟字段**：`hs300_turnover_chg_20d`、`margin_safety_chg_20d`、`hsi_mom_20d`、`hsciei_mom_20d` 已随对应 scan/cache 修复；其中 HSI 两个字段在 2026-11-04 后不再是常数。
- **v5**：`alt_hs300_v5_2026_12_06`，2,162 partitions，2018-01-02..2026-12-02，459 rows/partition，112 columns，无 `2026-10-15` 分区；timeseries tree SHA-256 为 `0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952`。
- **构建测试**：`pytest tests/test_build_alt_factor_data.py tests/test_build_alt_factor_data_versioned.py -q` → **17 passed**。
- **R577A 口径**：7 个停更字段为 32 pair；8 字段（含 `hsi_rel_hs300_20d` 1 pair）为 33 pair。

## 1. 交付物

| 路径 | 内容 |
| --- | --- |
| `scripts/repair_r600_build_local_scans.py` | 用 `kline_daily_enriched` + `r157/r387` 重建 r197/r201 daily cache，append-only 生成 r197/r198/r201 新 scan |
| `scripts/repair_r600_fetch_margin.py` | 抓取 `stock_margin_account_info`，写 `r600_repair/r178_margin_account/margin_account.parquet` |
| `scripts/repair_r600_fetch_hk.py` | 抓取 HSI/HSCEI，写 `r600_repair/r195_hk/`，校验重叠段和 11-04 后变化 |
| `scripts/repair_r600_fetch_ah.py` | AH 外部抓取入口；`stock_zh_ah_spot_em` 失败时 fail-closed 记录 |
| `scripts/repair_r600_build_external_scans.py` | 从 margin cache 生成 append-only r196 scan；AH 输入缺失时记录 blocked |
| `scripts/repair_r600_verify_v5.py` | v5 分区、字段、重叠段和 tree hash 验证，写 `v5_verification.json` |
| `data/research/r600_repair/` | 新 research cache、scan、fetch status、manifest、verification |
| `data/ext_data/alt_hs300_v5_2026_12_06/` | v5 数据集 |
| 本文件 | 执行记录与逐字段状态 |

## 2. 本地 A 组修复（r197/r201/r198）

### 2.1 缓存重建

- `data/research/r600_repair/r197_breadth/daily.parquet`：2,143 rows，2018-01-29..2026-12-02；算法与 `scripts/probe_r197_breadth.py` 一致，成员来源改为 `r157_membership/monthly_snapshots.parquet` + `r387_membership/daily_snapshots.parquet`。
- `data/research/r600_repair/r201_turnover/daily.parquet`：2,162 rows，2018-01-02..2026-12-02；算法与 `scripts/probe_r201_turnover.py` 一致，`turnover_rate` 使用 enriched 的百分比语义，`members >= 100`，20d rolling mean（min_samples=15）。

### 2.2 Append-only scan

每个新 scan 都保留旧 scan 的前 102 条 `monthly_records` 原值，只追加 `2026-09-30` 和 `2026-10-30`：

| 新 scan | 路径 | 旧 records | 新 records | 备注 |
| --- | --- | ---: | ---: | --- |
| `r197_breadth_scan.json` | `data/research/r600_repair/scans/` | 102 | 104 | `nh_nl_diff` / `nh_nl_diff_20d` 来自新 daily cache |
| `r198_shibor_scan.json` | `data/research/r600_repair/scans/` | 102 | 104 | `shibor_3m` / `shibor_3m_chg_20d` 来自本地 shibor cache |
| `r201_turnover_scan.json` | `data/research/r600_repair/scans/` | 102 | 104 | `turnover_20d` / `hs300_turnover_chg_20d` 来自新 daily cache |

`r197_breadth_scan` 与 `r201_turnover_scan` 的旧 daily cache 已不可得。为保持 2026-08-31 的 splice 连续，新的 z 值使用“当前完整月度序列的 z + 常数偏移”计算，使 2026-08-31 与旧 scan 精确相等：

| scan | z 字段 | z offset |
| --- | --- | ---: |
| `r201_turnover_scan` | `hs300_turnover_z` | `-0.06718654554256065` |
| `r197_breadth_scan` | `nh_nl_diff_z` | `+0.05183305188626208` |
| `r198_shibor_scan` | `shibor_tightness_z` | `0.0`（full history 精确复现） |

### 2.3 连续性 gate

`data/research/r600_repair/local_manifest.json` 记录：

| scan | 2026-08-31 字段 | 实测 vs 旧值最大绝对差 | gate |
| --- | --- | ---: | --- |
| `r201_turnover_scan` | `turnover_20d`, `hs300_turnover_chg_20d`, `hs300_turnover_z` | `0.0` / `0.0` / `0.0` | PASS |
| `r197_breadth_scan` | `nh_nl_diff`, `nh_nl_diff_20d`, `nh_nl_diff_z` | `0.0` / `2.78e-17` / `0.0` | PASS |
| `r198_shibor_scan` | `shibor_3m`, `shibor_3m_chg_20d`, `shibor_tightness_z` | `0.0` / `0.0` / `0.0` | PASS |

旧 scan 与新 scan 的前 102 条 records 做逐字典比较，所有字段 0 差异；没有覆盖 `data/strategies/.../evidence` 下任何文件。

## 3. 外部 B 组修复

### 3.1 Margin（已修复）

- 抓取：`ak.stock_margin_account_info()`。
- Cache：`data/research/r600_repair/r178_margin_account/margin_account.parquet`。
- 覆盖：3,442 rows，2012-09-27..2026-12-03；`maintenance_ratio` 非空 3,372。
- 连续性 gate：2026-08-31 `maintenance_ratio=282.218`、`margin_safety_z=1.0924175338107027`、`margin_safety_chg_20d=13.334100000000035`，与旧 `r196_margin_safety_scan` 最后一条 **全部精确相等**。
- 新 scan：`data/research/r600_repair/scans/r196_margin_safety_scan.json`（102 old + 2 new）。
- 2026-09-30 / 2026-10-30 `maintenance_ratio`：`268.3814` / `245.5583`。

### 3.2 HSI/HSCEI（已修复）

- 抓取：`ak.stock_hk_index_daily_sina(symbol="HSI")`、`...("HSCEI")`。
- Cache：`data/research/r600_repair/r195_hk/HSI.parquet`、`HSCEI.parquet`。
- 每个序列 3,273 rows，2013-08-20..2026-12-04；与旧 cache 的共同 3,251 rows 收盘价 **max abs diff = 0.0**；2026-11-04 后有 22 个新收盘价且 22 个唯一值。
- v5 的 `hsi_mom_20d`、`hsciei_mom_20d`、`hsi_rel_hs300_20d` 已使用新 cache；尾窗口 33 个交易日均有 33 个不同值，不再是旧 cache 的常数 carry-forward。

### 3.3 AH premium（blocked）

- 入口：`ak.stock_zh_ah_spot_em()`。
- 结果：`ProxyError: HTTPSConnectionPool(host='push2.eastmoney.com', port=443) ... RemoteDisconnected`；未使用 `stock_zh_ah_spot` 的 H 股名称列表做替代，未硬凑 pair 集。
- 状态文件：`data/research/r600_repair/fetch_ah_status.json`，`status=blocked`、`fallback_used=false`。
- 后果：v5 继续使用旧 `r194_ah_premium_scan.json`；`ah_premium_z`、`ah_premium_chg_1m` 最后非空日仍为 `2026-10-16`，不能视为 repaired。

## 4. Builder 改动与测试

### 4.1 `scripts/build_alt_factor_data.py`

- 新增 `ALT_SCAN_OVERRIDES`：JSON map（scan basename → 绝对路径或相对仓库根路径）；默认返回原 evidence 路径。
- 新增 `ALT_HK_CACHE_DIR`：默认仍为 `DATA/research/r195_hk`。
- `_hk_risk_daily` 在设置 `ALT_HK_CACHE_DIR` 时启用严格 gate：
  - HSI/HSCEI max date 落后 build calendar > 5 自然日 → fail；
  - `hsi_mom_20d` / `hsciei_mom_20d` 尾部 10 个交易日恒定 → fail。
- 默认（不设置 `ALT_HK_CACHE_DIR`）不启用上述新 gate，保持旧行为不变。
- 所有 8 个 scan 读取点都通过 `_scan_path`；默认路径不变。

### 4.2 测试

```text
cd backend
uv run --frozen pytest tests/test_build_alt_factor_data.py tests/test_build_alt_factor_data_versioned.py -q
17 passed, 1 warning
```

### 4.3 默认行为 smoke

- 使用旧 scan、默认 `r195_hk` cache、不设置 `ALT_*`，构建 `alt_hs300_r600_smoke_2026_12_06`。
- 与 v4 在 2,123 个 `<=2026-09-30` 分区、全部 112 列逐值比较：0 个非零 diff、0 个 null mismatch。
- 唯一预期差异：`hsi_rel_hs300_20d` 在 `2026-11-23..2026-12-02` 变为非空（当前 `kline_index_daily` 已到 12-04，而默认旧 HSI cache 只到 11-04）；这正是新 strict gate 要防止的伪补齐。
- smoke 结果记录在 `data/research/r600_repair/smoke_verification.json`；smoke dataset 已删除，不纳入 v5。

## 5. v5 构建与验证

### 5.1 构建

```text
cd backend
ALT_SCAN_OVERRIDES=/Users/ww/Project/hs300/data/research/r600_repair/scan_overrides.json \
ALT_HK_CACHE_DIR=/Users/ww/Project/hs300/data/research/r600_repair/r195_hk \
uv run --frozen python ../scripts/build_alt_factor_data_versioned.py \
  --source-root .. \
  --config-id alt_hs300_v5_2026_12_06
```

- 结果：`wrote rows=992358 partitions=2162`。
- `data/research/r600_repair/scan_overrides.json` 包含 `r196`、`r197`、`r198`、`r201` 四个新 scan；`r194` 保持旧路径（blocked）。
- 未修改 `data/ext_data/alt_hs300_v3_2026_12_02` 或 `alt_hs300_v4_2026_12_04`。

### 5.2 数据集验收

| 项 | 结果 |
| --- | --- |
| config_id | `alt_hs300_v5_2026_12_06` |
| partitions | 2,162 |
| date range | 2018-01-02..2026-12-02 |
| rows / partition | 459 |
| columns | 112 |
| `2026-10-15` partition | 不存在 |
| `.research_internal` | 存在 |
| timeseries tree SHA-256 | `0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952` |
| full dataset tree SHA-256 | `4f0c903e86adf0790b27f982af2e8fdd4b7bce7f897c982d950235bd50559c55` |
| config.json SHA-256 | `64c2c5cada130bebdd4750f43e9d1a70294413557c13980ce5032e6049f53617` |

### 5.3 与 v4 的重叠段

- `<=2026-09-30`：2,123 个共同 partitions，全部 112 列逐值完全一致（0 非零 diff、0 null mismatch）。
- `2026-10-01..2026-10-16`：只有以下 7 个 scan 字段因新增 2026-09-30 record（effective 2026-10-01）而变化：
  `hs300_turnover_z`、`hs300_turnover_chg_20d`、`margin_safety_z`、`margin_safety_chg_20d`、`nh_nl_diff_20d`、`nh_nl_diff_z`、`shibor_tightness_z`。
- 其余字段、以及 `2026-09-30` 之前所有日期均保持 v4 值；这是 append-only 的预期 splice，不是历史漂移。

### 5.4 2026-10-19..2026-12-02 覆盖

`data/research/r600_repair/v5_verification.json` 的 tail window 结果：

| 字段 | 非空天数 / 33 | 唯一值 | 状态 |
| --- | ---: | ---: | --- |
| `hs300_turnover_z` | 33 | 2 | repaired |
| `margin_safety_z` | 33 | 2 | repaired |
| `nh_nl_diff_20d` | 33 | 2 | repaired |
| `nh_nl_diff_z` | 33 | 2 | repaired |
| `shibor_tightness_z` | 33 | 2 | repaired |
| `hsi_rel_hs300_20d` | 33 | 33 | repaired |
| `hs300_turnover_chg_20d` | 33 | 2 | repaired |
| `margin_safety_chg_20d` | 33 | 2 | repaired |
| `hsi_mom_20d` | 33 | 33 | repaired |
| `hsciei_mom_20d` | 33 | 33 | repaired |
| `ah_premium_z` | 0 | 0 | blocked（旧 scan 到 10-16） |
| `ah_premium_chg_1m` | 0 | 0 | blocked（旧 scan 到 10-16） |
| `shibor_3m` | 33 | 15 | 非本任务；尾部 10 个交易日恒定，仍受 asof carry-forward 影响 |
| `shibor_3m_chg_20d` | 33 | 15 | 非本任务；尾部 10 个交易日恒定 |
| `hs300_turnover_z_ext2017` | 32 | 1 | 非本任务；2026-12-02 缺 1 天 |
| `hs300_turnover_chg_20d_ext2017` | 32 | 1 | 非本任务；2026-12-02 缺 1 天 |

2026-12-02 的修复字段值示例：`hs300_turnover_z=0.3021991667`、`margin_safety_z=-0.9155285312`、`nh_nl_diff_20d=-0.1604529715`、`nh_nl_diff_z=-1.0356414556`、`shibor_tightness_z=-1.2529448123`、`hsi_rel_hs300_20d=-0.0463609210`。

## 6. 失败清单与边界

| 项 | 状态 | 原因 |
| --- | --- | --- |
| `ah_premium_z`, `ah_premium_chg_1m` | blocked | `stock_zh_ah_spot_em` ProxyError；未使用替代 pair 集 |
| `shibor_3m`, `shibor_3m_chg_20d` | residual stale | 直接 `join_asof(..., strategy="backward")` 无 freshness cap；raw cache 到 11-13 |
| `hs300_turnover_z_ext2017`, `hs300_turnover_chg_20d_ext2017` | 1-day gap | `r203` 最后记录 2026-10-16，45-day cap 到 2026-12-01 |
| `VERSIONED_FULL_EXT_DATASET` | 未切换 | `backend/app/factor_research/extended_parameter_data.py` 仍硬编码 v3；R601 必须显式指向 v5 |

`data/research/r600_repair/external_manifest.json` 的 AH 段记录 `status=blocked`、缺失 `pairs.json` / `h_history.parquet` / `hkd_cny.parquet`。

## 7. 复现命令

```bash
cd backend
uv run --frozen python ../scripts/repair_r600_build_local_scans.py
uv run --frozen python ../scripts/repair_r600_fetch_margin.py
uv run --frozen python ../scripts/repair_r600_fetch_hk.py
uv run --frozen python ../scripts/repair_r600_fetch_ah.py  # 当前环境 blocked
uv run --frozen python ../scripts/repair_r600_build_external_scans.py
ALT_SCAN_OVERRIDES=/Users/ww/Project/hs300/data/research/r600_repair/scan_overrides.json \
ALT_HK_CACHE_DIR=/Users/ww/Project/hs300/data/research/r600_repair/r195_hk \
uv run --frozen python ../scripts/build_alt_factor_data_versioned.py --source-root .. --config-id alt_hs300_v5_2026_12_06
uv run --frozen python ../scripts/repair_r600_verify_v5.py
uv run --frozen pytest tests/test_build_alt_factor_data.py tests/test_build_alt_factor_data_versioned.py -q
```

## 8. 给 R601 的使用提示

1. R601 必须显式使用 `alt_hs300_v5_2026_12_06`，不要依赖 `extended_parameter_data.py` 的 v3 默认值。
2. v5 可以视为 **6/8 宏观字段 repaired**；`ah_premium_z`、`ah_premium_chg_1m` 仍为旧 scan，最后有效日 `2026-10-16`。
3. 若 R601 需要 AH pair，先解决 `stock_zh_ah_spot_em` 网络/代理问题；不要用 H 股名称匹配替代。
4. `shibor_3m`、`shibor_3m_chg_20d`、`hs300_turnover_z_ext2017`、`hs300_turnover_chg_20d_ext2017` 不在本任务 8 字段修复范围，使用前需要单独判定 stale / 1-day gap。
