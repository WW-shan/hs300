# R647 K6/w1.5 子时段稳健性与时间集中度审计

- Research ID：`R647`
- Research type：`attribution`（derived attribution，只读冻结结果）
- 结论分级：`time_concentrated`
- Gate：`PASS`
- CSV/网络/定时任务：未使用；active/orders/paper/production 均未产生。

## 1. 核心结论

- R645 选中变体 K6/w1.5 validation 累计超额：+0.20%；按 R645 gate 同口径年化为 +0.27%。同期 static_equal 累计/年化 -10.75%/-14.35%，conditional_equal 累计/年化 -3.75%/-5.07%。
- **validation 曲线一致性**：K6/w1.5 与 R646 审计的 B_K6 validation 2x canonical curve SHA-256 均为 `a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df`，逐位相同（hash 相同即字节序列相同）；月度、四个季度与 bootstrap 全部逐项一致。
- validation 月度正超额：6/10；季度正超额：3/4。
- 最差月为 2025-09（-6.13%），最好月为 2025-05（+4.69%）。
- 正向月超额集中度：top2 占比 50.3%，HHI=0.205077，归一化 HHI=0.116753。
- Bootstrap（block=20，paths=2000，seed=64620261208）的年化日均超额 95% CI：[-34.26%, +27.37%]；P(>0)=39.1%，P(>=-2%)=43.1%。
- 预注册分级：`time_concentrated`。月度与季度覆盖过半且 top2 集中度不高，但 bootstrap 正概率远低于稳健门槛；预注册二分类仍为 time_concentrated，实质是日超额均值不稳定，应做前向 OOS 重点核查。
- **核心答案**：validation 稳健性与 B_K6 完全一致（同为 `time_concentrated`）；K6/w1.5 的 full 年化超额 +18.91%（B_K6 +16.38%）、train 年化超额 +33.18%（B_K6 +28.93%）更强，但不能改变 validation 时间集中。

> 口径提醒：上述 bootstrap 统计量是 `252 × 重采样日超额算术均值`，不是 validation 累计复利超额。K6/w1.5 validation 累计超额为正（年化 +0.27%），但日超额算术均值年化为 -4.30%；两者受策略与指数不同复利路径影响，不可混同。

## 2. 源结果、manifest 与曲线重建

| 项目 | SHA-256 |
| --- | --- |
| R645 result | `baea373f9109cd0eccc44eb096387bd86d1040f913dacb4948551464053bfb5e` |
| R645 preregistration | `9145f85797fe073c113165388b9700af0165585cd091012be5e7a013bbbb16fc` |
| R645 runner | `8b18d2137de9259e187152057610b0656c307c46ea3c06c3c578a04cc8b22d81` |
| R646 result（对照审计） | `aa82e6ee408931d9bb568c01721cb1764c2f156226339438acd8d7bec5d9704d` |
| R646 preregistration | `40a429c28d8e6eb94c17cd7c0697847b263e91096ca00b59f94c8a98d327fe4d` |
| R646 runner | `bd823e8a87f9f5f9f156784a49c60ae81f33facd1ed690d7635bf09acd1ae376` |
| R630 result | `76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b` |
| R630 preregistration | `2e8f4de218239d92a3ba259a9fb1fcfa12551786b0cc2234c416a3709997f6da` |
| R630 runner | `f16e03ab531dd9cd2ca072ee1acadd2ef1cc68f362e7cf1d863c1bc449defd1e` |
| Kline full tree | `5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b` |
| Industry history | `4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f` |
| HS300 index daily | `7f441931721c0c23c0f0cb0262fa298d468c1c42b38061e105c1d71e6de7902c` |
| HS300 index enriched | `19c2432932abf3d7ed08985ff1e65a62032c70fbf9379963acdfb4c78a2513d1` |

schema_version=1 回测 manifest 不持久化逐日 equity_curve。本 runner 按冻结 config 与 R645 prepared matrix 在内存中重建曲线，并将 canonical curve SHA-256 与冻结 result 对账；不调用 `run_with_evidence`，不写新 manifest。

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
| R645 K6/w1.5 | full | `1614d2665b` | 1093 | 210 | ✅ |
| R645 K6/w1.5 | train | `3ab68136b4` | 649 | 126 | ✅ |
| R645 K6/w1.5 | validation | `5e805b8c21` | 186 | 41 | ✅ |
| R645 K6/w1.5 | recent | `e613b7379a` | 258 | 53 | ✅ |

- 重建曲线：12/12 条，全部 curve_sha256 匹配；运行前后 backtest manifest 数量 4788→4788，新增 0。
- R645 全部 90 条、R630 全部 18 条、R646 引用的 12 条曲线 manifest 哈希与 run_id 均已核对。

## 3. K6/w1.5 vs B_K6 validation 曲线一致性

| 项目 | K6/w1.5 | R646 B_K6 | 一致 |
| --- | ---: | ---: | --- |
| validation 2x curve sha256 | `a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df` | `a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df` | ✅ |
| strategy_return | +16.95% | +16.95% | ✅ |
| hs300_return | +16.75% | +16.75% | ✅ |
| excess（累计） | +0.20% | +0.20% | ✅ |
| excess_hs300_annual | +0.27% | +0.27% | ✅ |
| mean_daily_excess | -0.0171% | -0.0171% | ✅ |
| observations | 185 | 185 | ✅ |

- `curve_sha256_identical`：✅
- `validation_window_metrics_identical`：✅
- `monthly_rows_identical`：✅
- `monthly_summary_identical`：✅
- `subperiod_rows_identical`：✅
- `subperiod_summary_identical`：✅
- `bootstrap_identical`：✅
- `classification_identical`：✅

> 结论：K6/w1.5 与 B_K6 的 validation 曲线在 canonical SHA-256 层面完全相同（同一 186 点权益曲线、185 个日收益观测），因此两者的 validation 月度、季度、bootstrap 与时间集中度结论必然相同；这是字节级同一性，不是近似相似。

## 4. Validation 逐月超额

| 月份 | 观测日 | K6/w1.5 策略 | HS300 | K6/w1.5 超额 | B_K6 超额 | 差异 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2025-01 | 17 | +0.42% | -2.99% | +3.42% | +3.42% | +0.00% |
| 2025-02 | 18 | -2.54% | +1.91% | -4.45% | -4.45% | +0.00% |
| 2025-03 | 21 | +2.34% | -0.07% | +2.41% | +2.41% | +0.00% |
| 2025-04 | 20 | +0.32% | -3.01% | +3.33% | +3.33% | +0.00% |
| 2025-05 | 19 | +6.54% | +1.85% | +4.69% | +4.69% | +0.00% |
| 2025-06 | 20 | +3.42% | +2.50% | +0.93% | +0.93% | +0.00% |
| 2025-07 | 22 | +2.30% | +3.37% | -1.06% | -1.06% | +0.00% |
| 2025-08 | 20 | +5.36% | +10.90% | -5.54% | -5.54% | +0.00% |
| 2025-09 | 21 | -3.54% | +2.59% | -6.13% | -6.13% | +0.00% |
| 2025-10 | 3 | +0.33% | -1.01% | +1.33% | +1.33% | +0.00% |

- 正超额月：6/10（2025-01, 2025-03, 2025-04, 2025-05, 2025-06, 2025-10）；负超额月：4/10（2025-02, 2025-07, 2025-08, 2025-09）。
- 月超额净和：-1.07%；正超额和：+16.11%；top2 月份：2025-01, 2025-03，top2 正占比 50.3%。

## 5. Validation 子时段超额

| 子段 | 区间 | 观测日 | K6/w1.5 策略 | HS300 | K6/w1.5 超额 | B_K6 超额 | 差异 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2025Q1 | 2025-01-01..2025-03-31 | 56 | +0.17% | -1.21% | +1.38% | +1.38% | +0.00% |
| 2025Q2 | 2025-04-01..2025-06-30 | 59 | +10.54% | +1.24% | +9.29% | +9.29% | +0.00% |
| 2025Q3 | 2025-07-01..2025-09-30 | 65 | +4.38% | +17.70% | -13.32% | -13.32% | +0.00% |
| 2025Q4_to_cutoff | 2025-10-01..2025-10-13 | 3 | +0.33% | -1.01% | +1.33% | +1.33% | +0.00% |

- 正超额子段：3/4（2025Q1, 2025Q2, 2025Q4_to_cutoff）。
- 最好子段：2025Q2 +9.29%；最差子段：2025Q3 -13.32%。

## 6. Full 窗口逐年超额

| year | K6/w1.5 策略 | HS300 | K6/w1.5 超额 | B_K6 超额 | 差异 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2022 | +15.39% | -3.46% | +18.84% | +16.47% | +2.37% |
| 2023 | +21.11% | -11.38% | +32.49% | +27.66% | +4.83% |
| 2024 | +46.75% | +14.68% | +32.07% | +28.67% | +3.40% |
| 2025 | +3.58% | +17.66% | -14.09% | -12.05% | -2.04% |
| 2026YTD | +0.94% | -11.16% | +12.09% | +9.43% | +2.66% |

- K6/w1.5 正超额年份：4/5（2022, 2023, 2024, 2026YTD）。
- 与 full 窗口正号一致的年份：4/5。

## 7. 滚动 252 日超额分布

| variant | n | p05 | p50 | p95 | 均值 | 正值比例 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R630 static_equal | 840 | -25.40% | +11.97% | +45.26% | +11.31% | 66.9% |
| R630 conditional_equal | 840 | -20.93% | +17.06% | +28.82% | +9.94% | 68.7% |
| R645 K6/w1.5 | 840 | -26.60% | +21.44% | +40.68% | +14.66% | 68.2% |
| R646 B_K6 | 840 | -28.34% | +18.20% | +33.82% | +11.76% | 68.7% |

滚动分布已与 R645/R630 冻结 `rolling_252d.excess_hs300` 的 p05/p50/p95、n 与正值比例逐项对账；B_K6 为 R646 冻结结果。

## 8. Bootstrap 稳健性

| 指标 | K6/w1.5 | R646 B_K6 |
| --- | ---: | ---: |
| statistic | `annualized_arithmetic_mean_daily_excess` | `annualized_arithmetic_mean_daily_excess` |
| observations | 185 | 185 |
| block / paths / seed | 20 / 2000 / 64620261208 | 20 / 2000 / 64620261208 |
| observed annualized mean daily excess | -4.30% | -4.30% |
| bootstrap mean | -4.32% | -4.32% |
| 95% CI | [-34.26%, +27.37%] | [-34.26%, +27.37%] |
| median | -4.91% | -4.91% |
| P(mean > 0) | 39.1% | 39.1% |
| P(mean >= -2%) | 43.1% | 43.1% |

## 9. 月度集中度

| 指标 | K6/w1.5 | R646 B_K6 |
| --- | ---: | ---: |
| positive_months | 6/10 | 6/10 |
| negative_months | 4/10 | 4/10 |
| net_excess_sum | -1.07% | -1.07% |
| positive_excess_sum | +16.11% | +16.11% |
| best_month | 2025-05 +4.69% | 2025-05 +4.69% |
| worst_month | 2025-09 -6.13% | 2025-09 -6.13% |
| top2_positive_share | 50.3% | 50.3% |
| hhi_positive | 0.20507728 | 0.20507728 |
| hhi_positive_normalized | 0.11675253 | 0.11675253 |

## 10. 与 R646 的对照：相同与不同

| 窗口 | K6/w1.5 excess_hs300_annual | B_K6 excess_hs300_annual | 差异 | K6/w1.5 累计超额 | B_K6 累计超额 |
| --- | ---: | ---: | ---: | ---: | ---: |
| full | +18.91% | +16.38% | +2.53% | +111.82% | +92.97% |
| train | +33.18% | +28.93% | +4.25% | +108.93% | +92.21% |
| validation | +0.27% | +0.27% | +0.00% | +0.20% | +0.20% |
| recent | +7.50% | +9.31% | -1.81% | +7.65% | +9.50% |

- **相同**：validation 曲线 canonical SHA-256 相同；validation 的逐月、四个季度、bootstrap、集中度与分级全部相同，结论均为 `time_concentrated`。
- **不同**：full 年化超额 K6/w1.5 +18.91% vs B_K6 +16.38%（差 +2.53%）；train +33.18% vs +28.93%（差 +4.25%）；recent +7.50% vs +9.31%（差 -1.81%）。
- 这些 full/train/recent 差异来自 K6/w1.5 的 w_max=1.5 在非 validation 区间改变仓位权重，而 validation 区间两条曲线完全相同；因此 full/train 更强不是 validation 稳健性的证据。

## 11. BH 显著性与稳健性的关系

| 指标 | R645 K6/w1.5 | R646 B_K6 |
| --- | ---: | ---: |
| BH p-value | 2.96727e-05 | 0.1475528358 |
| BH q-value | 8.99293e-05 | 0.2474236536 |
| q <= 0.20 | 是 | 否 |
| validation 稳健分级 | `time_concentrated` | `time_concentrated` |

BH q 来自 R645 train 2x 日超额对 HS300 的 Newey-West 单侧检验，再对 10 个候选做 Benjamini-Hochberg 校正；它回答的是 train 窗口均值是否显著为正，不回答 validation 正超额是否均匀分布于各月各季。K6/w1.5 的 q=8.99293e-05 显著，而 R646 B_K6 的 q=0.247424 不显著，但两者 validation 曲线完全相同——这正说明 BH 显著性差异主要来自 train/full 表现，不能用来推翻或放宽 validation 时间集中结论。

## 12. 结论分级与前向 OOS 要求

- **time_concentrated**：正超额月度 6/10、季度 3/4，覆盖达到多数；但 bootstrap P(>0)=39.1% 远低于预注册的 90% 稳健门槛；top2 正占比 50.3% 未超过 80%。
- 因此不能把 R645 披露的 validation 年化 +0.27% 解读为时间上稳健。更准确的描述是：正超额覆盖略过半，但分布不足以抵消 2025-08/09 的大幅落后与日超额均值的不稳定。
- 由于 validation 曲线与 R646 B_K6 完全相同，R646 的 `time_concentrated` 结论原样适用于 K6/w1.5；full/train 更强不改变这一结论。
- 前向 OOS 必须在冻结 R647 后另起研究，唯一候选仍为 K6/w1.5；不得按 OOS 结果回选 K=5/7、w_max 或阈值。
- 前向 OOS 至少覆盖四个连续季度，并显式包含高 beta/指数急涨情景；主统计口径仍用日超额均值 bootstrap，同时披露累计复利超额，避免把两者混同。
- 继续保持 R645 10 点 family 的 BH q 披露；R647 不改变 q=8.99293e-05、不产生晋升。

## 13. 门禁与限制

- Gate checks：17/17 通过；failed=[]。
- 所有结果来自冻结权益曲线与冻结 HS300 指数日线；没有网络、采集、定时任务、新 run_id、选参或新晋升。
- R647 是 attribution / derived_analysis_only，不是 project_formal、策略准入或前向 OOS。
- 所有分析只读取 R645/R646/R630 冻结结果；曲线由冻结 config 与 R645 prepared matrix 在内存中重建，不调用 run_with_evidence，不新增 backtest run_id。
- R645/R630 使用固定当前 HS300 成分池，存在幸存者偏差；子时段切片均来自同一历史样本，不是独立样本。
- R645 BH q=8.99293e-05 来自 train 2x 日超额 Newey-West 单侧检验并经 10 点 BH 校正；它不是 validation 时间稳健性检验，不能替代本归因的预注册门槛。
- R645 K6/w1.5 与 R644 B_K6 的 validation 2x 曲线 canonical SHA-256 相同；因此 validation 逐月、子时段与 bootstrap 结果必然相同，full/train/recent 更强不改变 validation 时间集中结论。
- validation 的 2025Q4_to_cutoff 只含 2025-10-01..2025-10-13，权重低于完整季度。
- 滚动 252 日分布使用 R554 同口径的交易日复利策略收益减 HS300 收益，不声称可交易实现。
- 月度、季度、年度与 bootstrap 数字均依赖冻结曲线和 HS300 指数日线；指数或成分数据修订会使输入哈希失配。
- 不产生 active 版本、订单、纸面目标、网络采集、定时任务或生产启用。

## 14. 冻结源哈希清单

### 14.1 使用的 12 条重建 manifest 与 curve

| variant | window | run_id | manifest sha256 | curve sha256 |
| --- | --- | --- | --- | --- |
| R630 conditional_equal | full | `979b63130e` | `3042ffef272b51249026d4645d30fc4394009835194a70c3cf5cef7d8f855996` | `327fe540c51e76757e8047fc64b1b09d3947b6343e1521b374e6d7a484ccaec5` |
| R630 conditional_equal | recent | `7bf269fd3d` | `617ff1a507a3f77cf57e3d697c0cf37b3c63de582954b68f8354e68eea85fb11` | `45c3904ff4babf5945b82fd00f8138fed9a20faddc49cbfcf6199e4e3f7298ec` |
| R630 conditional_equal | train | `01860eb190` | `6dc9bc6cf29cd2bc72234b5ee93967b9f1978340e55441e8d52b0afa5de8c8ab` | `6201dffe559586431fd26deddb7bbd2b4fc26453813066f27f23b3cb2729ae14` |
| R630 conditional_equal | validation | `5404ecdf4b` | `23e9e45a3e4cd6c0544fa6602582c66a24e10ef17823fc4e9c8da60c9e1552e8` | `674cdf2ed65a513eac32bafa2c4032ee55fdaaa897c24bb9ced24fa2a650c94c` |
| R645 K6/w1.5 | full | `1614d2665b` | `254af3a42c08d5b19b26941da8fee7bd238a67362561326c966b25c07fe23250` | `8a967e921892d465244edbf68b357906cb2d34381010aef51210162c48919e67` |
| R645 K6/w1.5 | recent | `e613b7379a` | `eb9d00ceade0503d5cf0465572b9295e366926b6b0a52fa60fac0369999d65e3` | `9ad44a7e811fed886d119fe0bbeca561b470bee94ce86340449e11753af780e0` |
| R645 K6/w1.5 | train | `3ab68136b4` | `52ccc8abec6fe7e30c3d4b3ba83a44fb2c57cf0bae19d98201cdb0917f2b8ab9` | `8cbe69a040af04a01a6336ce42d183b15b5602db5d2aaaa7a99e0515501b9342` |
| R645 K6/w1.5 | validation | `5e805b8c21` | `62e3d51416eb78121b9ded2898a966acd354c31203944798e3649412a627cfd1` | `a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df` |
| R630 static_equal | full | `475d806b37` | `66cc06821454bcccc07a114954d43a2cd47bd703d829a6cfd7e56812399365c8` | `cbf143815b6c4c6ff78d608083cea6168827098ec162e5abcb843da067c82e06` |
| R630 static_equal | recent | `e924799ece` | `48cc3620c2f7483307b894dbebe7bfd0699382b3ee15cc654b985a057c16493a` | `98a42f78925d748d5c45a4f10160db7d6a1f7517a7d1914aac7ae86f16531907` |
| R630 static_equal | train | `6d5b8c5052` | `e3e229d8374cc819753b069563c46d2d1cb6b81ba48e5f53b36909d55a9b7976` | `36fce8e534c286e9b846218f2de373d15b6cee0184a918f6947f2bc261ae5fac` |
| R630 static_equal | validation | `6784310ece` | `082c9333631fc97d3d8ca994b88ab3ef0e4e2e45bb8a2860814130aba7beeddc` | `4fcd5bcf92037bb6769c51b9d8ecb3c18693ccb5724ae6600f3488159d752da4` |

### 14.2 R645 K6/w1.5 完整 9 条 cost ladder manifest

| window | cost | run_id | manifest sha256 |
| --- | --- | --- | --- |
| full | 2x | `1614d2665b` | `254af3a42c08d5b19b26941da8fee7bd238a67362561326c966b25c07fe23250` |
| full | 3x | `4ca0557606` | `d7b481d416cbeb1f20d30ef207587fa1c0ecec323f1b7ba41003dbdcdcd855ad` |
| full | 5x | `c020feb09c` | `25032853b3af4d1020c97d1ae1df08420e03bb9f88679ba0142d83db8a3fa19b` |
| recent | 2x | `e613b7379a` | `eb9d00ceade0503d5cf0465572b9295e366926b6b0a52fa60fac0369999d65e3` |
| recent | 3x | `920b0b4cc4` | `f73ad1c5897258b85ea18d719be76bba261c4eb9b676b05b7ede0a02bf866979` |
| train | 2x | `3ab68136b4` | `52ccc8abec6fe7e30c3d4b3ba83a44fb2c57cf0bae19d98201cdb0917f2b8ab9` |
| train | 3x | `0999f265d3` | `9fba0c8d931a818c87fcf4786296d7d0a4eef6dad1318eab7101e8e28590cff5` |
| validation | 2x | `5e805b8c21` | `62e3d51416eb78121b9ded2898a966acd354c31203944798e3649412a627cfd1` |
| validation | 3x | `7d1175fe17` | `43be890574a8d6e2365dbf2b5b5035615e37e030137dfdbbbb26a054eb32bbc5` |
