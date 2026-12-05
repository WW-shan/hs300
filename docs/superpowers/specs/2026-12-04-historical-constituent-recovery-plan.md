# 历史成分股 K 线 + 复权因子恢复：可执行方案设计

> 研究编号：`R580-RP2`（recovery plan；v2 supersedes `R580-RP`/台账 seq 212，仅补 runner 契约声明）
> 上游证据：`R579-RF`（`data/factor_research/research/r579_historical_constituent_recovery_feasibility_2026-12-04_result.json`，台账 seq 209）
> 本文性质：**纯设计 + 只读勘察。不抓取、不写入任何 K 线/复权因子数据。**
> 生成时间：2026-12-04

---

## §1 范围与目标

### 1.1 要解决的问题

R526 统一 PIT 名单窗口内出现过 **460** 只股票，当前 HS300 名单只有 **300** 只，两者之差 **160** 只即「历史成分股」。
现有 K 线库对其中 **159 只完全没有干净分区数据**，导致任何以当前名单为宇宙的回测都存在幸存者偏差（R578 的横截面中位覆盖仅 248/300）。

本方案的目标：**设计一条可在未来分阶段执行的恢复链**，把 160 只历史成分股的日 K（不复权）与复权因子补齐到各自退出日，并明确每一步的门禁、写入契约、验收判据与回滚方式。

### 1.2 明确不做

- 本轮**不发出任何会写入 K 线 store 的请求**。
- 本轮**不修改 `backend/app/**`**（代码改动需用户单独审批，见 §9）。
- 本轮**不改任何冻结的历史 runner**（`r530/r547/r568/r579*` 的产物字节被台账 `evidence_sha256` 绑定）。
- 本轮**不删除、不覆盖**现有 6 个异常分区（理由见 §5）。

### 1.3 数据窗口

| 项 | 值 | 依据 |
| --- | --- | --- |
| 恢复目标窗口 | `[2020-12-31, exit_date]` | R526 `query_date` 范围 2020-12-31 → 2026-11-05（实测） |
| 因子预热窗口 | 每只 symbol 首次入选前 **60 个交易日** | 因子依赖 `ma60`/`momentum_60d`（`pipeline.py` `_INDICATOR_DEPS`） |
| 复权因子窗口 | 从最早可得事件到 `exit_date`（前复权需完整事件链） | `_apply_adj_factor` 依赖「该日期之后所有事件」的累积链 |

---

## §2 现状勘察（实测）

> 以下所有数字均为本代理在 2026-12-04 对磁盘真实数据的独立复算，不是引用上游文档。

### 2.1 名单与缺失规模

| 项 | 实测值 | 与 R579-RF 对比 |
| --- | ---: | --- |
| R526 行数 / distinct symbol / distinct query_date | 424200 / 460 / 1414 | 一致 |
| R526 query_date 范围 | 2020-12-31 → 2026-11-05 | 一致 |
| 当前 HS300 名单 | 300 | 一致 |
| 历史成分（R526 − 当前） | **160** | 一致 |
| 历史成分中「有干净 K 线」 | **1**（`601059.SH`） | 一致 |
| 历史成分中「无干净 K 线」 | **159** | 一致 |
| 历史成分中「连污染分区也无数据」 | **9** | 一致 |
| 历史成分的名单 member-days 合计 | **86533** | 一致 |
| exit_date 去重个数 | **14** | 一致 |

`exit_date` 定义（严格按数据）：**该 symbol 在 R526 快照中最后一次出现的 `query_date`**。14 个日期全部是 `kline_index_daily` 中存在的真实交易日（实测，无一例外）。

```
2021-07-16:20  2022-01-14:18  2022-06-10:26  2023-03-17:10  2023-06-09:6
2023-12-08:14  2024-06-14:11  2024-12-13:16  2025-03-07:1   2025-06-13:6
2025-09-05:1   2025-12-12:11  2026-06-12:19  2026-10-16:1
```

### 2.2 分区规模

| 项 | 实测值 |
| --- | ---: |
| `kline_daily` 分区数 / `kline_daily_enriched` 分区数 | 2163 / 2163（集合完全相同） |
| 干净分区 | 2157 |
| 已知污染分区 | 6 |
| 正常分区行数区间 | 228 ~ 301（端点：2018-01-23…01-29 各 228；2026-09-07…09-11 各 301） |
| 异常分区 | 见 §5 |
| `kline_daily` 分区日期范围 | 2018-01-02 → 2026-12-02 |
| `kline_index_daily` 分区数 / 范围 | 2154 / 2018-01-02 → 2026-11-20 |

### 2.3 复权因子覆盖（第二个硬约束）

| 项 | 实测值 |
| --- | ---: |
| `data/adj_factor/all.parquet` distinct symbol | **295** |
| 160 历史成分中已有复权因子 | **1**（`601059.SH`） |
| 160 历史成分中缺复权因子 | **159** |
| 当前 300 中缺复权因子 | **6**（`000792.SZ 002294.SZ 688047.SH 688506.SH 688521.SH 688981.SH`） |

当前 6 只缺失是**正常的退化路径**，不是缺陷：均为 2020 年后新股/科创板，`raw_close == close`（实测 002294.SZ 2026-10-15 行 `open=30.02 / close=30.58 / raw_close=30.58`）。

### 2.4 第三、第四条依赖（本代理新增发现，R579-RF 未覆盖）

| 依赖 | 实测 | 影响 |
| --- | --- | --- |
| `data/instruments/instruments.parquet` | 160 历史成分中仅 **79** 只在维表，**81 只缺失** | 缺维表 → `limit_up/limit_down/float_shares` 为 null |
| `data/financials/shares/part.parquet` | distinct symbol 恰好 **300**（当前名单），160 历史成分中仅 **1** 只（601059.SH） | 缺历史股本 → `turnover_rate` 为 null |

代码依据：
- `pipeline.py:802-810`：`turnover_rate = volume(手) * 10000 / float_shares`，`float_shares` 缺失时写 `null`。
- `pipeline.py:1001-1005`：`name/float_shares/limit_up/limit_down/listing_date` 只用于计算、不落 enriched；缺失即静默降级。
- `share_capital.py:13-24`：股本表缺失时返回空表，不报错。

**结论：只补价格 + 复权因子还不够；价格和因子可以恢复 K 线，但换手率/涨跌停类因子在这 81+159 只上仍会是 null，除非同步补维表与股本。**

### 2.5 复权退化路径（实测代码定位）

`pipeline.py:259-260`：
```python
if factors.is_empty():
    return raw
```
`pipeline.py:1077-1078`：
```python
if factors is not None and not factors.is_empty():
    raw = _apply_adj_factor(raw, factors)
```
`pipeline.py:305-306`：
```python
ratio = pl.col("cum_factor").fill_null(1.0) / pl.col("total_factor").fill_null(1.0)
```

即：**因子表整体为空 → 全部不复权；因子表非空但某 symbol 无事件 → 该 symbol 的 `cum_factor/total_factor` 为 null → 比值 1.0 → 该 symbol 不复权，其他 symbol 正常。** 这是「逐 symbol 静默退化」，不会有任何告警。

### 2.6 上游可取性（只读实测）

R579-RF 的 10 只探针（含全部 9 只「完全无 K 线」标的）：

| 指标 | 结果 |
| --- | --- |
| `hist_decoded_ok` | **10/10** |
| `hfq_factor_ok` | **10/10** |
| `amount_null_payload` | **10/10**（85 字节 null body） |
| `akshare_daily_ok` | **0/10** |

本代理追加实测（2026-12-04，只读 HTTP，不落盘）：Sina hist 解码后的真实列是

```
['date', 'prevclose', 'open', 'high', 'low', 'close', 'volume', 'amount']
```

**`amount` 在 hist 载荷里，不需要那个返回 null 的 share-amount 端点。** 这推翻了「拿不到 amount 就只能放弃」的隐含假设：`demjson.decode` 崩溃只影响 `outstanding_share`（换手率），不影响 OHLCV+amount。

本代理追加实测的第二个发现——**Sina hist 尾部覆盖不全**：

| symbol | exit_date | Sina hist 最后一天 | 缺口（交易日，按指数日历） |
| --- | --- | --- | ---: |
| `600837.SH` | 2025-03-07 | 2025-02-05 | **22** |
| `601989.SH` | 2025-09-05 | 2025-08-12 | **18** |
| `601059.SH` | 2026-10-16 | 2026-09-14 | **17** |

10 只中 3 只在 exit_date 前就断流。**这是价格链必须内建「逐 symbol 覆盖校验」的直接证据**，不能假设「hist 有数据 = 覆盖到退出日」。

### 2.7 名单并非单一区间（本代理新增发现）

160 只中有 **5 只存在名单缺口（退出后再入选）**：`601298.SH`、`600161.SH`、`000723.SZ`、`601989.SH`、`688169.SH`。
因此「首入日 → exit_date」的单一区间不足以描述名单；恢复价格应覆盖**完整价格序列**（而非只覆盖入选日），名单区间由 R526 单独提供。

### 2.8 恢复写入量级（实测估算）

| 口径 | 需写行数（去重前） |
| --- | ---: |
| 仅名单 member-days | 86,533 |
| `[首入日, exit_date]` 全价格 | 87,619 |
| 加 60 交易日预热 | **97,219** |
| 加 120 交易日预热 | 106,819 |

推荐口径：**97,219 行**（逐 symbol `[首入日 − 60 交易日, exit_date]`）。按 `kline_daily` 单行约 60~80 字节估算，新增 parquet 总量约 6~8 MB，分区数不变（复用既有日期分区）。

---

## §3 两条独立恢复链

### §3.1 价格链

#### 3.1.1 现状

`backend/app/plugins/akshare/provider.py:628 get_daily()` **没有任何 HS300 过滤**（实测：`grep -A70 "def get_daily"` 中无 `hs300/membership/members` 命中）。它唯一的问题是：`ak.stock_zh_a_daily(adjust="")` 内部在 share-amount 端点拿到 null body 时抛 `JSONDecodeError`，整个 symbol 0 行。

因此价格链**不需要放开任何门禁**，只需要一个 **provider 层 fallback**。

#### 3.1.2 Fallback 设计（provider 层，不 monkey-patch 第三方库）

在 `provider.py` 内新增一个私有函数，例如：

```python
def _sina_hist_fallback_rows(symbol: str, start: date, end: date) -> list[dict[str, Any]]:
    """当 stock_zh_a_daily 因 share-amount null body 失败时，直接解码 Sina hist 载荷。

    返回规范化的 (symbol, date, open, high, low, close, volume, amount)，
    volume 由「股」转为「手」（与 _volume_in_hands 同口径）。
    """
```

内部实现（全部已验证可用）：
1. `requests.get(zh_sina_a_stock_hist_url.format(src), headers=_SINA_HEADERS, timeout=...)`
2. `py_mini_racer.MiniRacer().eval(hk_js_decode)`（`from py_mini_racer import py_mini_racer` 不可用；正确写法是 `import py_mini_racer`，再 `py_mini_racer.MiniRacer()`——本代理实测修正）
3. `js.call("d", r.text.split("=")[1].split(";")[0].replace('"', ""))`
4. 逐行取 `date/open/high/low/close/volume/amount`，**`volume = math.floor(shares / 100)`（复用 `_volume_in_hands`）**
5. 按 `[start, end]` 过滤，缺 OHLC 的行丢弃

接入点：`get_daily()` 的 `except Exception` 分支内，**先尝试 fallback，成功则纳入 output；失败才计入 failures**。这样对正常标的完全无行为变化（零成本），对退市标的增加一次额外请求。

**明确禁止**：
- 不得 `monkey-patch` `akshare.stock.stock_zh_a_sina.demjson`、`requests.get` 或整个函数；
- 不得把 `demjson` 替换成 `demjson3`；
- 不得修改 site-packages。

#### 3.1.3 写入契约

- 目标表：`kline_daily`（**不是** enriched；enriched 由 §3.3 的管道派生）。
- 目标分区：`data/kline_daily/date=YYYY-MM-DD/part.parquet`。
- 合并语义：`unique(subset=["symbol","date"], keep="last")`（`repository.py:2938-2942`）。
- 原子写：`_atomic_write_parquet`（`kline_sync.py:75`；临时文件 + `replace_with_retry`）。
- **幂等/不覆盖**：写入前对每只 symbol 先读已有分区，做 anti-join，**只插入缺失的 `(symbol, date)`**，绝不替换已有权威行。理由：现有 6 个异常分区含全市场快照，覆盖会破坏「唯一包含历史成分的完整 PIT 横截面」这条证据链。
- **公开 API 缺口**：`_write_daily_partition` 是私有方法（`repository.py:2872`）。设计上要求新增一个公开包装 `merge_daily_asset(asset_type: str, df: pl.DataFrame) -> None`（把现有 `merge_live_daily_asset` 的多日期版本化），**不直接调用私有方法**。

#### 3.1.4 `quote_ts` 语义（关键）

`data_integrity.py:199-207`：`quote_ts` 非空且时间早于 15:00 → 判为「盘中快照缺陷」；`quote_ts` 为 null **或列不存在** → 判为权威历史。

实测：干净日分区**根本没有 `quote_ts` 列**（`2026-09-11` schema 为 8 列，无 quote_ts）；6 个污染分区有 `quote_ts` 列且全为 null。

因此：
- 恢复行**不要写 `quote_ts` 列**；若合入已有 `quote_ts` 列的分区（5 个全市场快照），新行自然为 null —— 正确。
- **绝不能**给恢复行写真实时时间戳，否则整分区会被判为 snapshot 并触发修复逻辑。

### §3.2 复权因子链（第二个硬约束，独立成节）

#### 3.2.1 现状：路径已存在，只差门禁

`provider.py:902-908`：
```python
membership = _current_hs300_symbols()
...
candidates = sorted(requested & membership)
```

但**下游转换逻辑已经实现且正确**：`provider.py:442-473 _factor_rows()` 把 Sina 的累积 `qfq_factor` 序列转成面板契约要求的**单事件比值 `ex_factor`**：

```python
event_factor = previous / current      # provider.py:467
```

`provider.py:915-945` 调用的端点是 `stock_zh_a_daily(adjust="qfq-factor")`。

**所以复权因子链不需要新写适配器，只需要让 160 只历史成分通过 `:908` 的门禁。**

#### 3.2.2 门禁放开设计（显式 opt-in）

`get_adj_factors()` 新增关键字参数：

```python
def get_adj_factors(self, symbols, start_time, end_time, asset_type="stock",
                    on_chunk_done=None, *, include_non_members: bool = False):
    ...
    candidates = sorted(requested) if include_non_members else sorted(requested & membership)
```

- 默认 `False` → 现有行为完全不变。
- `membership` 仍要解析（fail-closed）：即使 `include_non_members=True`，`_current_hs300_symbols()` 不可用也应抛错，避免「名单坏了反而放开全市场」。
- 调用方必须显式传 `provider_name`，**不得临时覆盖全局偏好**（与 `sync_and_persist_daily_batch(provider_name=...)` 的既有契约一致）。

#### 3.2.3 写入契约

`kline_sync.py:683-715 _merge_adj_factor_store()`：
- 单文件 `data/adj_factor/all.parquet`
- `unique(subset=["symbol","trade_date"], keep="last")`
- 原子替换
- 返回 `(新增行数, ex_factor 发生变化的 symbol 列表)` —— **第二个返回值必须用于触发 enriched 局部重算**

#### 3.2.4 门禁之外的缺口：`sync_adj_factor` 没有 provider 覆盖参数

实测签名（`kline_sync.py:718-723`）：

```python
def sync_adj_factor(symbols, repo, capset, start_time=None, end_time=None,
                    on_chunk_done=None, asset_type="stock")
```

而 `sync_and_persist_daily_batch` **有** `provider_name` 覆盖参数（`kline_sync.py:365`）。设计上要求给 `sync_adj_factor` 补一个同名关键字参数，语义与日 K 完全一致（「单次调用覆盖，不修改全局偏好」）。这是本次设计中**唯一需要新增的最小改动点**。

### §3.3 派生链（enriched）

价格 + 因子落盘后，**必须**对受影响 symbol 局部重算 enriched：

```python
run_pipeline(data_dir, symbols=recovered_symbols, new_dates_only=False)
```
（`pipeline.py:1579-1582`）

- `symbols` 限定 → 只重算这 160 只，不触发全市场重建。
- enriched 分区沿用 merge-upsert，只替换这些 symbol 的行。
- 重算后 `turnover_rate` 在缺维表/股本的 symbol 上仍为 null（见 §2.4），必须写进已知限制。

---

## §4 门禁放开方案（汇总）

| 位置 | 现状 | 方案 | 默认值 |
| --- | --- | --- | --- |
| `provider.py:628 get_daily()` | **无 HS300 过滤** | **不改门禁**；只加 fallback（§3.1.2） | n/a |
| `provider.py:902,908 get_adj_factors()` | `requested & membership` | 新增 `include_non_members: bool = False` | 保持现状 |
| `provider.py:1040-1041 get_share_history()/share_change` | `requested & hs300_universe` | 新增同款 `include_non_members: bool = False`（用于补 §2.4 股本） | 保持现状 |
| `kline_sync.py:718 sync_adj_factor()` | 无 provider 覆盖 | 新增 `provider_name: str \| None = None` | 沿用偏好 |
| `backtest/factor.py:168 _current_hs300_symbols()` | `hs300=True` 且 `symbols is None` 时限定当前 300（`:247`、`:324`） | **本轮不改**；研究侧通过显式 `symbols=` 或 PIT 名单 join 绕过 | 保持现状 |

关于 `backtest/factor.py` 的准确表述：它只限制**因子面板的请求宇宙**，不是数据抓取门禁。放开抓取不会自动改变回测宇宙；要用上恢复的数据，回测必须显式传 `symbols`（或未来引入 PIT 宇宙模式）。

**事实纠正（必须保留在文档中）**：`get_daily()` 从来不是拦截点。把它写成「第三个门禁」是错误说法。

---

## §5 伪交易日与分区隔离的交互

### 5.1 6 个异常分区（实测）

| date | 行数 | 判定 |
| --- | ---: | --- |
| 2026-10-15 | 1 | **伪交易日**：`kline_index_daily` 无该分区（前后为 10-14、10-16）；R526 当日 0 成员；唯一行 `002294.SZ` `quote_ts=null` |
| 2026-10-16 | 5570 | 全市场快照（∩ 当日 R526 PIT 成员 299/300，缺 `601059.SH`） |
| 2026-10-19 | 5563 | 全市场快照（300/300） |
| 2026-10-20 | 5567 | 全市场快照（300/300） |
| 2026-10-21 | 5566 | 全市场快照（300/300） |
| 2026-10-22 | 5567 | 全市场快照（300/300） |

### 5.2 处置原则

1. **不得删除**：5 个全市场快照是**全库唯一包含当日全部历史成分的完整 PIT 横截面**，删除会让幸存者偏差更严重。
2. **不得改写**：分区字节是既有研究证据链的一部分。
3. **读取层显式隔离**：新增隔离模块（T2 已交付设计 + 红测试，见 `docs/superpowers/specs/2026-12-04-kline-partition-quarantine-design.md`），默认 `allow_quarantined=False`。
4. **恢复链必须避免再造伪交易日**：所有写入日期必须来自 `kline_index_daily` 的真实交易日集合，**禁止**用 `kline_daily` 目录名推断交易日历。

---

## §6 分阶段执行计划

### Phase 0 — 只读 dry-run（零写入）

- 输入：R526 160 只 + 指数日历。
- 动作：对 160 只逐一计算 `[首入日−60交易日, exit_date]` 的应有交易日集合；对每只做一次只读 hist 探测（限速，复用 `_call_sina_symbol` 的串行间隔）。
- 产出：`planned_rows`（预计 97,219）、`covered_symbols`、`short_tail_symbols`（如 §2.6 的 3 只）、`missing_instruments`（81）、`missing_shares`（159）。
- 验收判据：160/160 有探测结论；short tail 清单非空时必须显式列出；0 次写盘。
- 回滚：无（无写入）。

### Phase 1 — 小样本 3~5 只（写入 pilot 分区，可回滚）

- 样本建议：1 只正常覆盖（`000627.SZ`）、1 只 short tail（`600837.SH`）、1 只「完全无 K 线」（`601989.SH`）、1 只带名单缺口（`601989.SH` 同时满足）、1 只当前仍在名单附近（`601059.SH`）。
- 动作：fallback 抓取 → anti-join 写入 `kline_daily` → 复权因子写入 → `run_pipeline(symbols=pilot)`。
- 验收判据：
  - 写入行数 == 计划行数（逐 symbol）；
  - 每行 `quote_ts` 缺失或 null；
  - `raw_close == close`（无因子行）或 `raw_close != close`（有因子行）符合预期；
  - `inspect_daily_partition(..., deep=True)` 对受影响分区返回 `None`；
  - `turnover_rate` 缺失情况与 §2.4 预测一致。
- 回滚：按 `(symbol, date)` 精确删除 pilot 行（用 `pathlib` 重写分区，保留其余行）；删掉对应 `adj_factor` 行；重算 enriched。

### Phase 2 — 全量 160 只（≈97,219 行）

- 前置：Phase 1 全部判据通过；用户已批准抓取。
- 动作：批量执行价格链 → 复权链 → `run_pipeline(symbols=160)`。
- 验收判据：
  - 160 只中「有至少 N 个交易日」的比例 ≥ 阈值（建议 ≥95% 覆盖到 exit_date 前）；
  - 6 个异常分区字节的 SHA-256 **不变**；
  - `adj_factor` distinct symbol 从 295 增至接近 460；
  - 无新增伪交易日分区（`kline_daily` 日期集合 ⊆ 指数日历 ∪ 已知 6 个异常日）。
- 回滚：整体按 `(symbol, date)` 删除新增行；恢复 `adj_factor/all.parquet` 备份；重算 enriched。

### Phase 3 — 下游重建（需用户单独审批）

- 受影响下游：`kline_daily_enriched`（自动）、`data/regime_history`（**需单独重建**）、任何以「全市场」为宇宙的缓存视图。
- **不重建**：R578/R579 的冻结结果（新增 amendment 才能重跑）。
- 验收判据：`pipeline` 全量重算后 `inspect_daily_partition` 全绿；`regime_history` 重建前后差异已量化并留档。

---

## §7 风险与不做清单

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| fallback 触发 Sina 限流/封 IP | 部分 symbol 0 行 | 复用 `_call_sina_symbol` 全局串行间隔；分批 + 可续跑 |
| Sina hist 尾部断流（实测 3/10） | exit_date 前若干日缺失 | Phase 0 全量探测；short tail 显式入 known_limits；必要时第二数据源 |
| 维表缺 81 只、股本缺 159 只 | `turnover_rate`/涨跌停为 null | 单独设计股本补抓（`include_non_members`），本轮不执行 |
| 复权因子链不完整（前复权需要「未来」事件） | 历史价格复权比例错误 | `_apply_adj_factor` 使用全量事件链 + `join_asof`；缺失时该 symbol 退化为不复权（已知限制） |
| 写分区破坏既有证据 | 冻结研究失效 | anti-join 只插入缺失；6 个异常分区先备份 SHA-256 再执行 |
| enriched 发布标记残留 | 读写阻塞 | `run_pipeline` 包装层已有 abandon/commit 语义（`pipeline.py:1579-1590`） |

**一律不改**：`r530`、`r547`、`r568`、`r579*` 的 runner 与产物字节。

---

## §8 已知限制

1. 干净分区排除 6 个已知污染分区（1 个伪交易日 + 5 个全市场快照）。
2. 本方案不抓数据；执行需要单独审批。
3. 上游探测是**时点只读观察**，不是永久可用性保证。
4. Sina hist 尾部可能存在断流（实测 3/10），恢复后仍可能有 exit_date 前的短缺口。
5. 81 只历史成分不在 `instruments` 维表，159 只不在 `financials/shares`，换手率/涨跌停类因子在这部分标的上为 null。
6. 5 只历史成分存在名单缺口（退出后再入选），「单一区间」模型不适用。
7. 复权因子缺失时该 symbol 静默退化为不复权（`pipeline.py:259, 305-306`），无告警。
8. `exit_date` 是数据定义（R526 最后一次出现），不是交易所公告语义。

---

## §9 待用户审批清单

| # | 动作 | 需审批理由 |
| --- | --- | --- |
| 1 | 修改 `backend/app/**`（fallback、opt-in 参数、`merge_daily_asset`、`sync_adj_factor` 覆盖参数） | 生产代码变更 |
| 2 | 发起外部抓取（Sina hist / qfq-factor / share-change） | 网络访问 + 上游限流风险 |
| 3 | 写入 `data/kline_daily` / `data/adj_factor` | 数据不可逆变更（需先备份） |
| 4 | 重建 `data/regime_history` | 下游派生数据变更 |
| 5 | 补维表/股本（81 + 159 只） | 额外数据源与契约变更 |
| 6 | 新增研究 amendment 重跑 R578 类回测 | 会生成新结果，不能覆盖原 SHA-256 |

---

## 附：本设计的实测证据命令

```bash
# 1) 名单与缺失规模
backend/.venv/bin/python -c "import polars as pl,json; r=pl.read_parquet('data/factor_research/research/r526_unified_pit_bundle_window/daily_snapshots.parquet'); ..."
# 2) 分区分布
# 3) adj_factor 覆盖
# 4) instruments / shares 覆盖
# 5) Sina hist 解码列与尾部
# 6) 写入量级（warmup 0/60/120）
```

（完整脚本见 `scripts/research_r580_historical_constituent_recovery_plan.py` 的 `measure()`。）
