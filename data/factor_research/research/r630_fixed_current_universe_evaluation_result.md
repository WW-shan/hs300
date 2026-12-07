# R630 — 固定当前成分池下的因子与组合重新评估

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`；research_gate_conclusion=`rejected_on_fixed_current_universe`；mirror=`static_equal_rejected_on_fixed_current_universe`。

## 结论摘要

- 固定池：当前 300 只 → 有 kline 行 297 只 → 覆盖 ≥95% 入选 283 只；剔除 17 只。
- `conditional_equal` primary：14 条 gate 11 通过 / 3 失败；失败条目：`full_beats_static_control`, `recent_beats_static_control`, `validation_excess_noise_floor`。
- `static_equal` mirror：14 条 gate 12 通过 / 2 失败；失败条目：`validation_beats_conditional_control`, `validation_excess_noise_floor`。
- primary 全样本 2x 年化超额：+14.87%；近期：+6.91%；验证期：-5.07%。
- control static 全样本 2x 年化超额：+14.93%；近期：+7.21%；验证期：-14.35%。
- 固定池上谁更优：mixed: full=static_equal, recent=static_equal, validation=conditional_equal。

## 固定池构建与覆盖

- `current_members.json`：`data/hs300/current_members.json`，as_of `2026-12-07`，source `csindex`，fetch `2026-12-08T03:17:05+08:00`，count 300。
- coverage window `2022-01-05..2024-12-31`，725 sessions；阈值 ≥95%。
- 入选 283 只；selected_min_coverage=97.52%，median=100.00%，mean=99.90%，full-725=256。
- 固定池 symbol list SHA-256：`ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`；coverage table SHA-256：`258b1db360b292031933b0cec9539cfc42b8ec2074f1936884619b16abbfe3af`；excluded table SHA-256：`102b33b10e37df346280f8aacd8e15e4775fcf00b85ef599e92ce826f2b90210`。
- 零覆盖 3 只：001280.SZ, 002294.SZ, 600930.SH。

### 剔除名单与原因

| symbol | name | train_rows | coverage | first_kline_date | last_kline_date | reason |
| --- | --- | ---: | ---: | --- | --- | --- |
| 001280.SZ | 中国铀业 | 0 | +0.00% | null | null | no_kline_rows_in_coverage_window |
| 001391.SZ | 国货航 | 2 | +0.28% | 2024-12-30 | 2024-12-31 | train_coverage_below_95pct |
| 002294.SZ | 信立泰 | 0 | +0.00% | null | null | no_kline_rows_in_coverage_window |
| 301165.SZ | 锐捷网络 | 514 | +70.90% | 2022-11-21 | 2024-12-31 | train_coverage_below_95pct |
| 301236.SZ | 软通动力 | 681 | +93.93% | 2022-03-15 | 2024-12-31 | train_coverage_below_95pct |
| 301269.SZ | 华大九天 | 589 | +81.24% | 2022-07-29 | 2024-12-31 | train_coverage_below_95pct |
| 301308.SZ | 江波龙 | 584 | +80.55% | 2022-08-05 | 2024-12-31 | train_coverage_below_95pct |
| 600930.SH | 华电新能 | 0 | +0.00% | null | null | no_kline_rows_in_coverage_window |
| 600938.SH | 中国海油 | 656 | +90.48% | 2022-04-21 | 2024-12-31 | train_coverage_below_95pct |
| 601136.SH | 首创证券 | 491 | +67.72% | 2022-12-22 | 2024-12-31 | train_coverage_below_95pct |
| 603296.SH | 华勤技术 | 340 | +46.90% | 2023-08-08 | 2024-12-31 | train_coverage_below_95pct |
| 688041.SH | 海光信息 | 579 | +79.86% | 2022-08-12 | 2024-12-31 | train_coverage_below_95pct |
| 688047.SH | 龙芯中科 | 614 | +84.69% | 2022-06-24 | 2024-12-31 | train_coverage_below_95pct |
| 688072.SH | 拓荆科技 | 657 | +90.62% | 2022-04-20 | 2024-12-31 | train_coverage_below_95pct |
| 688271.SH | 联影医疗 | 573 | +79.03% | 2022-08-22 | 2024-12-31 | train_coverage_below_95pct |
| 688472.SH | 阿特斯 | 380 | +52.41% | 2023-06-09 | 2024-12-31 | train_coverage_below_95pct |
| 688506.SH | 百利天恒 | 481 | +66.34% | 2023-01-06 | 2024-12-31 | train_coverage_below_95pct |

## 设计与执行

- primary：`conditional_equal`（R578 73-pair 宏观门控 score）；control：`static_equal`（13 因子 rank percentile 等权均值 core_score）。
- mirror：`static_equal` 作为 primary，`conditional_equal` 作为 control；阈值完全相同，仅角色互换。
- 执行：max_positions=10，industry_cap=3，max_hold_days=60，stop_loss=-0.12，trailing_stop=None，equal sizing，entry/exit=70/40，top_rank=20，open_t+1，无杠杆，最大敞口 100%。
- run 矩阵：两 variant × full/train/validation/recent × 2x/3x（16 run）+ full 5x 两 variant（2 run）= 18 run。
- windows：full 2022-05-05..2026-11-05；train 2022-05-05..2024-12-31；validation 2025-01-01..2025-10-13；recent 2025-10-14..2026-11-05。

## 14 条 admission gate 双向判定

| # | check（primary 语义） | conditional primary | static mirror |
| ---: | --- | --- | --- |
| 1 | `downside_capture_max` | PASS：-0.8620 (PASS by +1.8620) | PASS：-1.2910 (PASS by +2.2910) |
| 2 | `excess_sharpe_min` | PASS：+1.0257 (PASS by +0.6257) | PASS：+1.0547 (PASS by +0.6547) |
| 3 | `formal_evidence_all_passed` | PASS：true (PASS) | PASS：true (PASS) |
| 4 | `full_beats_static_control` | FAIL：+14.87% vs +14.93% (spread -0.06%) (FAIL by -0.0006) | PASS：+14.93% vs +14.87% (spread +0.06%) (PASS by +0.0006) |
| 5 | `full_excess_annual_min` | PASS：+14.87% (PASS by +0.0687) | PASS：+14.93% (PASS by +0.0693) |
| 6 | `no_leverage_max_exposure` | PASS：0.9853 (PASS by +0.0147) | PASS：0.9853 (PASS by +0.0147) |
| 7 | `primary_core_excess` | PASS：true (PASS) | PASS：true (PASS) |
| 8 | `primary_symmetric_capture_diagnostic` | PASS：true (PASS) | PASS：true (PASS) |
| 9 | `recent_beats_static_control` | FAIL：+6.91% vs +7.21% (spread -0.30%) (FAIL by -0.0030) | PASS：+7.21% vs +6.91% (spread +0.30%) (PASS by +0.0030) |
| 10 | `recent_excess_annual_positive` | PASS：+6.91% (PASS by +0.0691) | PASS：+7.21% (PASS by +0.0721) |
| 11 | `stress_3x_excess_annual_min` | PASS：+14.03% (PASS by +0.0803) | PASS：+14.20% (PASS by +0.0820) |
| 12 | `upside_capture_min_defensive` | PASS：+1.4484 (PASS by +1.4484) | PASS：+1.0898 (PASS by +1.0898) |
| 13 | `validation_beats_static_control` | PASS：-5.07% vs -14.35% (spread +9.28%) (PASS by +0.0928) | FAIL：-14.35% vs -5.07% (spread -9.28%) (FAIL by -0.0928) |
| 14 | `validation_excess_noise_floor` | FAIL：-5.07% (FAIL by -0.0307) | FAIL：-14.35% (FAIL by -0.1235) |

## 两 variant 各窗口各成本表现（2x/3x 全部；full 含 5x）

### conditional_equal

| window | cost | annual_return | sharpe | excess_hs300_annual | excess_sharpe | downside_capture | upside_capture | max_drawdown | trades | avg_exposure |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +15.22% | +1.0500 | +14.87% | +1.0257 | -0.8620 | +1.4484 | -15.07% | 216 | +0.9834 |
| full | 3x | +14.39% | +1.0000 | +14.03% | +0.9747 | -0.7890 | +1.3973 | -15.66% | 216 | +0.9836 |
| full | 5x | +12.83% | +0.9100 | +12.45% | +0.8827 | -0.6495 | +1.3017 | -16.56% | 216 | +0.9833 |
| train | 2x | +23.83% | +1.4300 | +24.39% | +1.4636 | -1.4089 | +2.8714 | -10.32% | 128 | +0.9811 |
| train | 3x | +22.99% | +1.3900 | +23.56% | +1.4244 | -1.3319 | +2.8038 | -10.39% | 128 | +0.9811 |
| validation | 2x | +18.01% | +1.5300 | -5.07% | -0.4309 | null | +0.7360 | -5.50% | 42 | +0.9714 |
| validation | 3x | +17.11% | +1.4700 | -5.92% | -0.5084 | null | +0.7001 | -5.61% | 42 | +0.9718 |
| recent | 2x | -2.28% | -0.1300 | +6.91% | null | -0.0884 | -0.1859 | -17.43% | 53 | +0.9771 |
| recent | 3x | -2.97% | -0.1900 | +6.22% | null | -0.0280 | -0.1889 | -17.74% | 53 | +0.9763 |

### static_equal

| window | cost | annual_return | sharpe | excess_hs300_annual | excess_sharpe | downside_capture | upside_capture | max_drawdown | trades | avg_exposure |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +15.29% | +1.0800 | +14.93% | +1.0547 | -1.2910 | +1.0898 | -16.08% | 196 | +0.9851 |
| full | 3x | +14.56% | +1.0400 | +14.20% | +1.0142 | -1.2294 | +1.0419 | -16.53% | 196 | +0.9850 |
| full | 5x | +13.10% | +0.9400 | +12.71% | +0.9124 | -1.1001 | +0.9509 | -17.51% | 196 | +0.9853 |
| train | 2x | +26.06% | +1.6100 | +26.62% | +1.6443 | -2.2535 | +2.2864 | -13.37% | 120 | +0.9796 |
| train | 3x | +25.20% | +1.5700 | +25.75% | +1.6044 | -2.1778 | +2.2118 | -13.59% | 120 | +0.9795 |
| validation | 2x | +8.22% | +0.7300 | -14.35% | -1.2744 | null | +0.3398 | -6.13% | 40 | +0.9731 |
| validation | 3x | +7.39% | +0.6700 | -15.13% | -1.3721 | null | +0.3059 | -6.15% | 40 | +0.9727 |
| recent | 2x | -1.98% | -0.1000 | +7.21% | null | -0.1168 | -0.1859 | -15.49% | 51 | +0.9807 |
| recent | 3x | -2.64% | -0.1500 | +6.54% | null | -0.0594 | -0.1889 | -15.76% | 51 | +0.9803 |

## 与 R626D/R627A（PIT 池）逐窗口 excess 对照（2x）

| window | variant | R626D PIT excess | R627A PIT excess | R630 fixed excess | Δ vs R627A | R626D≡R627A | PIT excess Sharpe | fixed excess Sharpe |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| full | conditional_equal | +11.59% | +11.59% | +14.87% | +3.28% | yes | +0.8218 | +1.0257 |
| full | static_equal | +13.53% | +13.53% | +14.93% | +1.40% | yes | +0.9538 | +1.0547 |
| train | conditional_equal | null | +23.20% | +24.39% | +1.19% | — | +1.3838 | +1.4636 |
| train | static_equal | null | +26.32% | +26.62% | +0.30% | — | +1.6033 | +1.6443 |
| validation | conditional_equal | -6.09% | -6.09% | -5.07% | +1.02% | yes | -0.5109 | -0.4309 |
| validation | static_equal | -17.36% | -17.36% | -14.35% | +3.01% | yes | -1.6529 | -1.2744 |
| recent | conditional_equal | +2.59% | +2.59% | +6.91% | +4.31% | yes | null | null |
| recent | static_equal | +5.90% | +5.90% | +7.21% | +1.31% | yes | null | null |

解读（自动阈值规则）：

- conditional_equal：validation 变化有限：覆盖缺口不是主要解释。
- static_equal：validation 变化有限：覆盖缺口不是主要解释。

## 固定池上 conditional vs static

| 指标 | conditional_equal | static_equal |
| --- | ---: | ---: |
| full 2x 年化超额 | +14.87% | +14.93% |
| recent 2x 年化超额 | +6.91% | +7.21% |
| validation 2x 年化超额 | -5.07% | -14.35% |
| full excess Sharpe | +1.0257 | +1.0547 |
| downside capture | -0.8620 | -1.2910 |
| upside capture | +1.4484 | +1.0898 |

## 子时段（2x）

| period | conditional | static | hs300 | conditional excess | static excess | conditional - static |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022H2 | +1.52% | +8.23% | -13.68% | +15.19% | +21.91% | -6.72% |
| 2023 | +9.20% | +22.00% | -11.38% | +20.58% | +33.37% | -12.79% |
| 2024 | +40.75% | +32.43% | +14.68% | +26.06% | +17.74% | +8.32% |
| 2025 | +6.11% | +2.82% | +17.66% | -11.56% | -14.84% | +3.28% |
| 2026YTD | +1.50% | +0.13% | -11.16% | +12.66% | +11.28% | +1.38% |

- conditional 在 3/5 个子时段跑赢 static；合计 spread -6.53%。

## 绑定快照与来源

- `kline_daily_enriched` 完整树：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`（2166 partitions）
- `kline_daily_enriched` <=2026-11-05 树：`f2bdfb14cbd6e1e1a002d104b13717bd2ea84991acf197292d0ed28c806a7de3`
- `v3_timeseries` 树：`735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f`
- membership：`3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d`
- industry：`4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f`
- 73 pair hash：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`
- current_members.json：`10249d5ed94ffd03fb2802013bf22da35ff2bb2300d478c3da606fa285403139`
- fixed pool symbols：`ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`（283 只）
- runtime code_sha256：`e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`

### KLINE 逐窗口树

| 窗口 | load_start | load_end | partitions | tree_sha256 |
| --- | --- | --- | ---: | --- |
| full | 2022-01-05 | 2026-11-05 | 1170 | `b5f7ebaf1eefb5e24bdd636a0aadff6938047654e9ffc75ce99e1efb003a1e98` |
| train | 2022-01-05 | 2024-12-31 | 725 | `4e696bcc21f5109799a6a8cfa1eb9c281782269f8493b798f6e2e5135ba0b9a6` |
| validation | 2024-09-03 | 2025-10-13 | 265 | `1099c2a15214245218ee5603ad10a4e66bc8e6d9cd83a648318825892e28647b` |
| recent | 2025-06-16 | 2026-11-05 | 339 | `ceca67292f32dab4417942a5bdea6751422ad9b63b9f6472da3ff2f08f21194b` |

### Prepared matrix 指纹

| 窗口 | symbols | dates | rows | start | end | close_sha256 |
| --- | ---: | ---: | ---: | --- | --- | --- |
| full | 283 | 1169 | 330827 | 2022-01-05 | 2026-11-05 | `fce34220b6aff42c35547d6d8c7e05c5eb0c1c053013635a7f15bc46dd45d7cf` |
| train | 283 | 725 | 205175 | 2022-01-05 | 2024-12-31 | `9edb9af1f08dc64c0777bdf4a341077c1ce7e7f2d64819c85f49f70d5bedd627` |
| validation | 283 | 265 | 74995 | 2024-09-03 | 2025-10-13 | `f5c66333274e65bec8495f657b7d58d6a3ffc862757f9a5796f64c61a87e50f8` |
| recent | 283 | 338 | 95654 | 2025-06-16 | 2026-11-05 | `426f10cadc6b65444d5039a54324ecbb206e0ab5726fd0d0eb8b48d110d032e2` |

### 来源三件套

- R578：prereg=`4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e`，result=`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`，md=`02413c4853358e5e66725d625eed63ddec16ad515d0010c2cb67790db039e52a`，runner=`11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3`
- R626D：prereg=`b489e31677d1b283ffc7767209d86a107de7237db14bc46d54970b5c08b2261f`，result=`57147e8feb76630248791ade0ddc330dc7d480fabaaae2467fa4a53eb10bc4b2`，md=`d2ae471ff1a5e17fbdc63c232c39873eb82c66973bd303d96302f42bd6c96eda`，runner=`a5ab35fad77b6bc3ef9af68e3f6690d0d77d74f8d5a64aaac02409984d0b0599`
- R627A：prereg=`ea1cec7ad00465c4341dbbb0ace1356b5c317b272b3d1de2ee2c2912fb57b815`，result=`4883ef0c0d05c1d71204d19be24755a1c01af3ea63266a4546e8a6ec0fbda1e2`，md=`70f78b06681812db455c8f9c9d5c4f66bd7f4bb2d25cecf2a02a067335a8e0fc`，runner=`ec81cab56bf78ad4b89742843012e3106e5f6aff5e542c86cecda72ddcc466d0`
- R629C：prereg=`dc657d349873c441ac1b1ccc07a72858e89841825f670df832e4ae74ef8e3516`，result=`b2e67cea45514c62a71cd5457257b3f0e31888cd46d7e1870d074703b9a783c8`，md=`39b54269f3c5e7832772d002329980c4319594d3940f30b77fabd830e996c0da`，runner=`afb4490a180f10a24cc6401ae2b0e0ae9eaf7e5079a12e3595fc754c8dff8e85`

## 已知限制

- R630 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池来自 data/hs300/current_members.json（as_of=2026-12-07，source=csindex，fetched_at=2026-12-08T03:17:05+08:00）的 300 只，按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 筛选；297 只有任意行，283 只入选，17 只剔除。
- 3 只无任何覆盖的当前成员为 001280.SZ 中国铀业、002294.SZ 信立泰、600930.SH 华电新能；另有 14 只因 2022-2024 覆盖不足 95% 剔除，全部为较晚上市或早期样本不足的当前成员。
- 用当前成分回溯历史存在明确选池前视偏差：2022-2024 期间尚未指数化、后来被剔除或退市的股票不在固定池中；绝对收益/超额不能解释为历史可实现 PIT 收益。
- 与 R626D/R627A（PIT 池）的逐窗口差值是 universe construction + coverage completeness 的联合效应，不是纯覆盖缺口的因果估计；PIT 缺失成员的历史价格本地不存在，无法补回。
- R630 不是 R629C 重开条件 #2 所要求的 forward OOS shadow/paper 证据；它只做固定当前成分池的历史可行性/诊断检验，没有前向 OOS，不构成 active 或生产准入。
- Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。
- 行业历史来自 r526 industry_history 的重建 proxy，不是严格发布时点 vintage；行业中性/行业上限结果对行业分类修订敏感。
- R578 的 73-pair 宏观门控、13 因子方向/权重、宏观训练期切分与 14 条 admission gate 阈值全部冻结复用；R630 不调参、不搜索、不放宽任何阈值。
- 固定池 283 只中 256 只在 2022-01-05..2024-12-31 为 725/725 全覆盖，其余 27 只覆盖 707-724 日（>=95%）；停牌/缺失日由回测引擎按可得数据推进，可能影响交易执行。
- R630 的 18 个 run 都通过 run_with_evidence 生成正式回测证据；但结果类型是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- R578/R626D/R627A/R629C 已发布文件字节保持不变；R630 只新增证据，不修改旧 admission 或旧结论。
- 若 conditional 未过 gate，失败条目原样保留；若 static 镜像通过而 conditional 不通过，只能说明固定池上 static 相对更优，不构成任何 active 准入。
