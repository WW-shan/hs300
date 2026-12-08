# R646 B_K6 子时段稳健性与时间集中度审计

- Research ID：`R646`
- Research type：`attribution`（derived attribution，只读冻结结果）
- 结论分级：`time_concentrated`
- Gate：`PASS`
- CSV/网络/定时任务：未使用；active/orders/paper/production 均未产生。

## 1. 核心结论

- B_K6 validation 累计超额：+0.20%；按 R644 gate 同口径年化为 +0.27%。同期 static_equal 累计/年化 -10.75%/-14.35%，conditional_equal 累计/年化 -3.75%/-5.07%。
- validation 月度正超额：6/10；季度正超额：3/4。
- 最差月为 2025-09（-6.13%），最好月为 2025-05（+4.69%）。
- 正向月超额集中度：top2 占比 50.3%，HHI=0.205077，归一化 HHI=0.116753。
- Bootstrap（block=20，paths=2000，seed=64620261208）的年化日均超额 95% CI：[-34.26%, +27.37%]；P(>0)=39.1%，P(>=-2%)=43.1%。
- 预注册分级：`time_concentrated`。月度与季度覆盖过半且 top2 集中度不高，但 bootstrap 正概率远低于稳健门槛；预注册二分类仍为 time_concentrated，实质是日超额均值不稳定，应做前向 OOS 重点核查。

> 口径提醒：上述 bootstrap 统计量是 `252 × 重采样日超额算术均值`，不是 validation 累计复利超额。B_K6 validation 累计超额为正（年化口径即 R644 的 +0.27%），但日超额算术均值年化为 -4.30%；两者受策略与指数不同复利路径影响，不可混同。

## 2. 源结果、manifest 与曲线重建

| 项目 | SHA-256 |
| --- | --- |
| R644 result | `0752d8959d280c708020305772a32b9a81026c9a3366016e7de880e09907beca` |
| R644 preregistration | `db9f6a6f01da2207fe035e6b5b6ab5e753870ffca31e85ff32293e3e27b39e2c` |
| R644 runner | `ff28aca7b31522c01c7fcffd2f7264ce9655d6253aaaab49e31948595364ab1e` |
| R630 result | `76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b` |
| R630 preregistration | `2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da` |
| R630 runner | `f16e03ab531dd9cd2ca072ee1acadd2ef1cc68f362e7cf1d863c1bc449defd1e` |
| Kline full tree | `5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b` |
| Industry history | `4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f` |
| HS300 index daily | `7f441931721c0c23c0f0cb0262fa298d468c1c42b38061e105c1d71e6de7902c` |
| HS300 index enriched | `19c2432932abf3d7ed08985ff1e65a62032c70fbf9379963acdfb4c78a2513d1` |

schema_version=1 回测 manifest 不持久化逐日 equity_curve。本 runner 按冻结 config 与 R644 prepared matrix 在内存中重建曲线，并将 canonical curve SHA-256 与冻结 result 对账；不调用 `run_with_evidence`，不写新 manifest。

| variant | window | run_id | curve points | trades | curve sha256 匹配 |
| --- | --- | --- | ---: | ---: | --- |
| R630 static_equal | full | `475d806b37` | 1093 | 196 | ✅ |
| R630 static_equal | train | `6d5b8c5052` | 649 | 120 | ✅ |
| R630 static_equal | validation | `6784310ece` | 186 | 40 | ✅ |
| R630 static_equal | recent | `e924799ece` | 258 | 51 | ✅ |
| R630 conditional_equal | full | `979b63130e` | 1093 | 216 | ✅ |
| R630 conditional_equal | train | `01860eb190` | 649 | 128 | ✅ |
| R630 conditional_equal | validation | `5404ecdf4b` | 186 | 42 | ✅ |
| R630 conditional_equal | recent | `7bf269fd3d` | 258 | 53 | ✅ |
| R644 B_K6 | full | `0b7ecbed82` | 1093 | 210 | ✅ |
| R644 B_K6 | train | `a947898f97` | 649 | 125 | ✅ |
| R644 B_K6 | validation | `dfc884be0c` | 186 | 41 | ✅ |
| R644 B_K6 | recent | `e67040336a` | 258 | 52 | ✅ |

- 曲线哈希匹配：12/12。
- R644 27 个、R630 18 个源 manifest 均逐一核对文件 SHA-256 与 run_id。
- 运行前后 backtest manifest 数量：4788 → 4788，新增 0。

## 3. Validation 逐月超额

月度区间沿用 R644/R619 的 `start < trading_day <= end` 复利口径，因此 2025-08/09 与 R644 已披露值逐位一致。

| month | B_K6 策略 | HS300 | B_K6 超额 | static 超额 | conditional 超额 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025-01 | +0.42% | -2.99% | +3.42% | +3.40% | +3.42% |
| 2025-02 | -2.54% | +1.91% | -4.45% | -3.01% | -4.45% |
| 2025-03 | +2.34% | -0.07% | +2.41% | +0.56% | +2.41% |
| 2025-04 | +0.32% | -3.01% | +3.33% | -0.80% | +3.33% |
| 2025-05 | +6.54% | +1.85% | +4.69% | +0.11% | +2.99% |
| 2025-06 | +3.42% | +2.50% | +0.93% | +1.23% | +0.30% |
| 2025-07 | +2.30% | +3.37% | -1.06% | -2.47% | -0.63% |
| 2025-08 | +5.36% | +10.90% | -5.54% | -6.11% | -6.42% |
| 2025-09 | -3.54% | +2.59% | -6.13% | -5.78% | -6.19% |
| 2025-10 | +0.33% | -1.01% | +1.33% | +1.83% | +1.34% |

### 3.1 B_K6 月度摘要

- 正/负/零月：6/4/0；正超额月占比 60.0%。
- 月度超额算术和：-1.07%；正超额合计：+16.11%。
- 最好月：2025-05 +4.69%；最差月：2025-09 -6.13%。
- top2 正向月：2025-01, 2025-03；top2 正向贡献占比 50.3%。
- HHI（正向月份额平方和）=0.205077；归一化 HHI=0.116753。

## 4. Validation 子时段（季度）

四段按自然季度切分；2025Q4 仅覆盖冻结 validation 截止日 2025-10-13。子段收益同样使用 `start < day <= end` 复利口径（沿用 R619 子时段思想）。

| 子时段 | 区间 | B_K6 策略 | HS300 | B_K6 超额 | static 超额 | conditional 超额 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2025Q1 | 2025-01-01..2025-03-31 | +0.17% | -1.21% | +1.38% | +1.00% | +1.38% |
| 2025Q2 | 2025-04-01..2025-06-30 | +10.54% | +1.24% | +9.29% | +0.48% | +6.86% |
| 2025Q3 | 2025-07-01..2025-09-30 | +4.38% | +17.70% | -13.32% | -14.97% | -14.30% |
| 2025Q4_to_cutoff | 2025-10-01..2025-10-13 | +0.33% | -1.01% | +1.33% | +1.83% | +1.34% |

- B_K6 正超额子段：3/4（2025Q1, 2025Q2, 2025Q4_to_cutoff）。
- 最好子段：2025Q2 +9.29%；最差子段：2025Q3 -13.32%。

## 5. Full 窗口逐年超额

| year | B_K6 策略 | HS300 | B_K6 超额 | static 超额 | conditional 超额 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2022 | +13.02% | -3.46% | +16.47% | +14.89% | +15.15% |
| 2023 | +16.28% | -11.38% | +27.66% | +33.37% | +20.58% |
| 2024 | +43.35% | +14.68% | +28.67% | +17.74% | +26.06% |
| 2025 | +5.62% | +17.66% | -12.05% | -14.84% | -11.56% |
| 2026YTD | -1.72% | -11.16% | +9.43% | +11.28% | +12.66% |

- B_K6 正超额年份：4/5（2022, 2023, 2024, 2026YTD）。
- 与 full 窗口正号一致的年份：4/5；唯一反向年份为 2025（-12.05%）。

## 6. 滚动 252 日超额分布

| variant | n | p05 | p50 | p95 | 均值 | 正值比例 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R630 static_equal | 840 | -25.40% | +11.97% | +45.26% | +11.31% | 66.9% |
| R630 conditional_equal | 840 | -20.93% | +17.06% | +28.82% | +9.94% | 68.7% |
| R644 B_K6 | 840 | -28.34% | +18.20% | +33.82% | +11.76% | 68.7% |

滚动分布已与 R644/R630 冻结 `rolling_252d.excess_hs300` 的 p05/p50/p95、n 与正值比例逐项对账。

## 7. Bootstrap 稳健性

| 指标 | 数值 |
| --- | ---: |
| statistic | `annualized_arithmetic_mean_daily_excess` |
| observations | 185 |
| block / paths / seed | 20 / 2000 / 64620261208 |
| observed annualized mean daily excess | -4.30% |
| bootstrap mean | -4.32% |
| 95% CI | [-34.26%, +27.37%] |
| median | -4.91% |
| P(mean > 0) | 39.1% |
| P(mean >= -2%) | 43.1% |

## 8. 结论分级与前向 OOS 要求

- **time_concentrated**：正超额月度 6/10、季度 3/4，覆盖达到多数；但 bootstrap P(>0)=39.1% 远低于预注册的 90% 稳健门槛，且 2025 年全年超额为 -12.05%。
- 因此不能把 R644 披露的 validation 年化 +0.27% 解读为时间上稳健。更准确的描述是：正超额覆盖略过半，但分布不足以抵消 2025-08/09 的大幅落后与日超额均值的不稳定。
- 前向 OOS 必须在冻结 R646 后另起研究，唯一候选仍为 B_K6；不得按 OOS 结果回选 K=5/7、窗口或阈值。
- 前向 OOS 至少覆盖四个连续季度，并显式包含高 beta/指数急涨情景；主统计口径仍用日超额均值 bootstrap，同时披露累计复利超额，避免把两者混同。
- 继续保持 R643B 4 点 family 的 BH q 披露；R646 不改变 q=0.2474236536、不产生晋升。

## 9. 门禁与限制

- Gate checks：14/14 通过；failed=[]。
- 所有结果来自冻结权益曲线与冻结 HS300 指数日线；没有网络、采集、定时任务、新 run_id、选参或新晋升。
- R646 是 attribution / derived_analysis_only，不是 project_formal、策略准入或前向 OOS。
- 所有分析只读取 R644/R630 冻结结果；曲线由冻结 config 与 prepared matrix 在内存中重建，不调用 run_with_evidence，不新增 backtest run_id。
- R644/R630 使用固定当前 HS300 成分池，存在幸存者偏差；子时段切片均来自同一历史样本，不是独立样本。
- BH q=0.2474236536>0.20 的统计边际不会因本归因改变；bootstrap 仅描述冻结 validation 日超额的条件重采样分布。
- validation 的 2025Q4_to_cutoff 只含 2025-10-01..2025-10-13，权重低于完整季度。
- 滚动 252 日分布使用 R554 同口径的交易日复利策略收益减 HS300 收益，不声称可交易实现。
- 月度、季度、年度与 bootstrap 数字均依赖冻结曲线和 HS300 指数日线；指数或成分数据修订会使输入哈希失配。
- 不产生 active 版本、订单、纸面目标、网络采集、定时任务或生产启用。

## 10. 冻结源哈希清单

### 10.1 使用的 12 条 manifest 与 curve

| variant | window | run_id | manifest sha256 | curve sha256 |
| --- | --- | --- | --- | --- |
| R644 B_K6 | full | `0b7ecbed82` | `d832eacffe74603a85b9edd5cc26f0fc6a7f16e911719b6e8b7141ce11f311c7` | `66f9b525956bbb1507a68112b7da2d6a6abe02d79636e8327ccbf34d9b0fae47` |
| R644 B_K6 | recent | `e67040336a` | `b19f67dca0d56d98d339d448b46c92be476a2503530e28779718e1c62ba89cd6` | `b3ea726cfed47c426c6052313464399176025d3461c1e863b03fbeeb3540a362` |
| R644 B_K6 | train | `a947898f97` | `03da64abc3a6d307da8d3bbd0a8a519fd2c161b9e04c0ac654c12cfed7548c62` | `f299710d970615a3ab05f2788c0af34888c1a8b54a0bce98a26a081986ab1f96` |
| R644 B_K6 | validation | `dfc884be0c` | `eddb614a79893f1f208388a77535e8cc6c5c95f8baaf939f8ea7afa63996cea1` | `a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df` |
| R630 conditional_equal | full | `979b63130e` | `3042ffef272b51249026d4645d30fc4394009835194a70c3cf5cef7d8f855996` | `327fe540c51e76757e8047fc64b1b09d3947b6343e1521b374e6d7a484ccaec5` |
| R630 conditional_equal | recent | `7bf269fd3d` | `617ff1a507a3f77cf57e3d697c0cf37b3c63de582954b68f8354e68eea85fb11` | `45c3904ff4babf5945b82fd00f8138fed9a20faddc49cbfcf6199e4e3f7298ec` |
| R630 conditional_equal | train | `01860eb190` | `6dc9bc6cf29cd2bc72234b5ee93967b9f1978340e55441e8d52b0afa5de8c8ab` | `6201dffe559586431fd26deddb7bbd2b4fc26453813066f27f23b3cb2729ae14` |
| R630 conditional_equal | validation | `5404ecdf4b` | `23e9e45a3e4cd6c0544fa6602582c66a24e10ef17823fc4e9c8da60c9e1552e8` | `674cdf2ed65a513eac32bafa2c4032ee55fdaaa897c24bb9ced24fa2a650c94c` |
| R630 static_equal | full | `475d806b37` | `66cc06821454bcccc07a114954d43a2cd47bd703d829a6cfd7e56812399365c8` | `cbf143815b6c4c6ff78d608083cea6168827098ec162e5abcb843da067c82e06` |
| R630 static_equal | recent | `e924799ece` | `48cc3620c2f7483307b894dbebe7bfd0699382b3ee15cc654b985a057c16493a` | `98a42f78925d748d5c45a4f10160db7d6a1f7517a7d1914aac7ae86f16531907` |
| R630 static_equal | train | `6d5b8c5052` | `e3e229d8374cc819753b069563c46d2d1cb6b81ba48e5f53b36909d55a9b7976` | `36fce8e534c286e9b846218f2de373d15b6cee0184a918f6947f2bc261ae5fac` |
| R630 static_equal | validation | `6784310ece` | `082c9333631fc97d3d8ca994b88ab3ef0e4e2e45bb8a2860814130aba7beeddc` | `4fcd5bcf92037bb6769c51b9d8ecb3c18693ccb5724ae6600f3488159d752da4` |
