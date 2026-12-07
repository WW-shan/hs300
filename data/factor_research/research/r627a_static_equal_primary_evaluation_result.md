# R627A — static_equal 作为独立 primary 的完整 gate 评估

> 研究类型：`diagnostic_simulation`。纯历史 PIT，PIT end=`2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`；research_gate_conclusion=`rejected_on_current_snapshot`。
> R578 原 result：`admitted_for_research`（原始字节不改）；R627A 只做当前快照下的独立 primary 重验。

## 结论摘要

- 14 条 admission gate：12 通过 / 2 失败。
- primary `static_equal` 全样本 2x 年化超额：+13.53%；近期 2x：+5.90%；验证期 2x：-17.36%。
- control `conditional_equal` 全样本 2x 年化超额：+11.59%；近期 2x：+2.59%；验证期 2x：-6.09%。
- 失败条目：`validation_beats_conditional_control`, `validation_excess_noise_floor`。

## 设计与 gate 语义

- primary：`static_equal`，即 R578 `build_score_panel` 的 `core_score`（13 个因子 rank percentile 的等权均值 ×100；无宏观门控、无 support、无 fallback）。
- control：`conditional_equal`，即 R578 的 `score`（majority-gated composite，equal sizing）。
- 执行参数：max_positions=10，industry_cap=3，max_hold_days=60，stop_loss=-0.12，trailing_stop=None，equal sizing，entry/exit=70/40，top_rank=20。
- `primary_core_excess` 与 `primary_symmetric_capture_diagnostic` 经读 R578 `_gate()` 实现确认：它们不是 score-vs-core_score 的直接比较，而是对 primary 自身 `relative_metrics` 分别做 `defensive` / `symmetric` capture profile 的 `evaluate_gate_policy_excess` 评估。R627 的 primary 就是 core_score/static_equal，因此两条均直接适用，不标 not_applicable。
- 三条 `beats_*_control` 已按任务角色互换：现在均检验 `static_equal` 减 `conditional_equal` 的 spread > 0。

## 绑定快照

- `kline_daily_enriched` 完整树：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`（2166 partitions）
- matrix generation：`aea2b77d48994a9cb96498a4c453bc7a`
- `v3_timeseries` 树：`735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f`
- membership：`3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d`
- industry：`4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f`
- 73 pair hash：`913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c`

### KLINE 逐窗口树哈希（load_start..end）

| 窗口 | load_start | load_end | partitions | tree_sha256 |
| --- | --- | --- | ---: | --- |
| full | 2022-01-05 | 2026-11-05 | 1170 | `b5f7ebaf1eefb5e24bdd636a0aadff6938047654e9ffc75ce99e1efb003a1e98` |
| train | 2022-01-05 | 2024-12-31 | 725 | `4e696bcc21f5109799a6a8cfa1eb9c281782269f8493b798f6e2e5135ba0b9a6` |
| validation | 2024-09-03 | 2025-10-13 | 265 | `1099c2a15214245218ee5603ad10a4e66bc8e6d9cd83a648318825892e28647b` |
| recent | 2025-06-16 | 2026-11-05 | 339 | `ceca67292f32dab4417942a5bdea6751422ad9b63b9f6472da3ff2f08f21194b` |

### Prepared matrix 指纹

| 窗口 | symbols | dates | rows | start | end | close_sha256 |
| --- | ---: | ---: | ---: | --- | --- | --- |
| full | 451 | 1170 | 527670 | 2022-01-05 | 2026-11-05 | `3849133ac18edc99cc7ac22e8feff498cc31e8a4998758d1f73e6ec9b1f7c741` |
| train | 298 | 725 | 216050 | 2022-01-05 | 2024-12-31 | `30f6415afb3df0f449e78840de9d3fe669b40f326e6246b3b1b0b1a0cb49b519` |
| validation | 299 | 265 | 79235 | 2024-09-03 | 2025-10-13 | `0d070dac4bb5af3b75192d2f9abae2bbfcdc6e127747380b4918c3beb537cb32` |
| recent | 451 | 339 | 152889 | 2025-06-16 | 2026-11-05 | `231a915d7495771150fe85c7b4c62d25e5c3bf5c0c5d96ff158ec5b919d22d0d` |

### Runtime code 绑定

- runtime code_sha256（10 文件 bundle）：`e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`

| code file | sha256 |
| --- | --- |
| `backtest/engine.py` | `3a8d49293d6c95a810bd8b7f090fbf7a879ce77bb30d0ede80a4ef3032b49625` |
| `backtest/strategy.py` | `2e8920c4c87655053eee0cd4cbf7f1f0290300a55cc7546afd9e38dd7cc34b75` |
| `backtest/matrix.py` | `ae5a6ff344c8b1471b6db0f112c430e373139f48add6d964de583c2f80543132` |
| `strategy/engine.py` | `18039cf4b0d38366f7820a7c84982ed1ed9cde0faccc94729c6b838640552fe5` |
| `strategy/scoring.py` | `d7619d8434d3dca4a7100f9127d9787598098c8030fa6cd7360ded805f0c7d96` |

## 逐窗口 × 成本：static_equal vs conditional_equal

> 每个 run 的 excess/sharpe/capture 均按该 run 自己的 curve/comparison 计算。

| window | cost | variant | annual_return | excess_hs300_annual | excess_sharpe | downside_capture | upside_capture | trades |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2x | static_equal | +13.90% | +13.53% | +0.9538 | -1.0702 | +1.1261 | 202 |
| full | 3x | static_equal | +13.16% | +12.78% | +0.9128 | -1.0049 | +1.0793 | 202 |
| full | 5x | static_equal | +11.70% | +11.30% | +0.8209 | -0.8722 | +0.9902 | 202 |
| train | 2x | static_equal | +25.77% | +26.32% | +1.6033 | -1.8539 | +2.6950 | 123 |
| train | 3x | static_equal | +24.93% | +25.48% | +1.5639 | -1.7774 | +2.6264 | 123 |
| train | 5x | static_equal | +23.25% | +23.81% | +1.4749 | -1.6186 | +2.4948 | 123 |
| validation | 2x | static_equal | +5.04% | -17.36% | -1.6529 | null | +0.2092 | 40 |
| validation | 3x | static_equal | +4.29% | -18.05% | -1.7675 | null | +0.1784 | 40 |
| validation | 5x | static_equal | +2.71% | -19.55% | -2.0920 | null | +0.1128 | 40 |
| recent | 2x | static_equal | -3.25% | +5.90% | null | -0.0789 | -0.2365 | 52 |
| recent | 3x | static_equal | -3.89% | +5.26% | null | -0.0224 | -0.2396 | 52 |
| recent | 5x | static_equal | -5.34% | +3.80% | null | +0.1049 | -0.2474 | 52 |
| full | 2x | conditional_equal | +11.99% | +11.59% | +0.8218 | -0.5176 | +1.3375 | 217 |
| full | 3x | conditional_equal | +11.24% | +10.84% | +0.7712 | -0.4489 | +1.2944 | 217 |
| full | 5x | conditional_equal | +9.71% | +9.28% | +0.6784 | -0.3099 | +1.2020 | 217 |
| train | 2x | conditional_equal | +22.63% | +23.20% | +1.3838 | -1.2633 | +2.8181 | 128 |
| train | 3x | conditional_equal | +21.86% | +22.44% | +1.3445 | -1.1870 | +2.7628 | 128 |
| train | 5x | conditional_equal | +20.21% | +20.79% | +1.2550 | -1.0259 | +2.6385 | 128 |
| validation | 2x | conditional_equal | +16.93% | -6.09% | -0.5109 | null | +0.6928 | 41 |
| validation | 3x | conditional_equal | +16.08% | -6.91% | -0.5800 | null | +0.6587 | 41 |
| validation | 5x | conditional_equal | +14.34% | -8.56% | -0.7284 | null | +0.5885 | 41 |
| recent | 2x | conditional_equal | -6.55% | +2.59% | null | +0.2379 | -0.2365 | 52 |
| recent | 3x | conditional_equal | -7.13% | +2.01% | null | +0.2887 | -0.2396 | 52 |
| recent | 5x | conditional_equal | -8.44% | +0.69% | null | +0.4028 | -0.2474 | 52 |

## 14 条 admission gate 逐条判定

| # | gate | prereg 字段 | 当前值 | 阈值 | 差距 | 判定 |
| ---: | --- | --- | ---: | ---: | ---: | --- |
| 1 | downside_capture_max | downside_capture_max | -1.0702 | +1.0000 | PASS by +2.0702 | PASS |
| 2 | excess_sharpe_min | excess_sharpe_min | +0.9538 | +0.4000 | PASS by +0.5538 | PASS |
| 3 | formal_evidence_all_passed | formal_evidence_required | true | true | PASS | PASS |
| 4 | full_beats_conditional_control | full_beats_conditional_control | +13.53% vs +11.59% (spread +1.94%) | +0.0000 | PASS by +0.0194 | PASS |
| 5 | full_excess_annual_min | full_excess_annual_min | +13.53% | +0.0800 | PASS by +0.0553 | PASS |
| 6 | no_leverage_max_exposure | max_exposure_pct, no_leverage | 0.9861 | +1.0000 | PASS by +0.0139 | PASS |
| 7 | primary_core_excess | primary_core_excess | true | true | PASS | PASS |
| 8 | primary_symmetric_capture_diagnostic | primary_symmetric_capture_diagnostic | true | true | PASS | PASS |
| 9 | recent_beats_conditional_control | recent_beats_conditional_control | +5.90% vs +2.59% (spread +3.31%) | +0.0000 | PASS by +0.0331 | PASS |
| 10 | recent_excess_annual_positive | recent_excess_annual_positive | +5.90% | +0.0000 | PASS by +0.0590 | PASS |
| 11 | stress_3x_excess_annual_min | stress_3x_excess_annual_min | +12.78% | +0.0600 | PASS by +0.0678 | PASS |
| 12 | upside_capture_min_defensive | upside_capture_min_defensive | +1.1261 | +0.0000 | PASS by +1.1261 | PASS |
| 13 | validation_beats_conditional_control | validation_beats_conditional_control | -17.36% vs -6.09% (spread -11.26%) | +0.0000 | FAIL by -0.1126 | FAIL |
| 14 | validation_excess_noise_floor | validation_excess_noise_floor | -17.36% | -0.0200 | FAIL by -0.1536 | FAIL |

## 失败条目与差距

- `validation_beats_conditional_control`: 当前 -17.36% vs -6.09% (spread -11.26%)；阈值 0.0；FAIL by -0.1126。
- `validation_excess_noise_floor`: 当前 -17.36%；阈值 -0.02；FAIL by -0.1536。

## 子时段对比（full 2x 曲线，2022H2 / 2023 / 2024 / 2025 / 2026YTD）

| 子时段 | static 收益 | conditional 收益 | HS300 收益 | static 超额 | conditional 超额 | static - conditional |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022H2 | +5.38% | +4.16% | -13.68% | +19.06% | +17.84% | +1.22% |
| 2023 | +16.71% | +9.18% | -11.38% | +28.09% | +20.56% | +7.53% |
| 2024 | +38.41% | +40.69% | +14.68% | +23.73% | +26.01% | -2.28% |
| 2025 | -1.99% | +2.57% | +17.66% | -19.65% | -15.09% | -4.56% |
| 2026YTD | +0.31% | -5.29% | -11.16% | +11.47% | +5.87% | +5.60% |

- static 在 3/5 个子时段跑赢 conditional；最佳子时段 2023（spread +7.53%），最差子时段 2025（spread -4.56%）。
- 子时段 spread 合计 +7.51%；最大正 spread 占全部正 spread 的比例 52.47%。
- 解读要求：若 static 的全样本优势集中在少数子时段、而 validation（2025-01-01..2025-10-13）大幅落后，则应视为风格暴露/过拟合风险，而不是稳健 alpha。

## 与 R626D 的当前快照数值核对

| 指标 | R626D static | R626D conditional | R627 static | R627 conditional |
| --- | ---: | ---: | ---: | ---: |
| full 2x 年化超额 | +13.53% | +11.59% | +13.53% | +11.59% |
| recent 2x 年化超额 | +5.90% | +2.59% | +5.90% | +2.59% |
| validation 2x 年化超额 | -17.36% | -6.09% | -17.36% | -6.09% |
| excess Sharpe（full） | +0.9538 | +0.8218 | +0.9538 | +0.8218 |
| downside capture（full） | -1.0702 | -0.5176 | -1.0702 | -0.5176 |
| upside capture（full） | +1.1261 | +1.3375 | +1.1261 | +1.3375 |

## 来源绑定

- R578：prereg=`4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e`，result=`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`，md=`02413c4853358e5e66725d625eed63ddec16ad515d0010c2cb67790db039e52a`，runner=`11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3`
- R625：prereg=`8b113c9f96a549762603c309aaea56f4f529abb4d0e590c6e4a3ef394aa35813`，result=`9615bfdf4628400261aefd288525de7009edf0a52b4fa49a4c69bea28b8c5871`，md=`c81f0b0f46ae194246203c03a6ecd02a8234c0ce2bc3e2eca30f66821d9608cc`，runner=`0ef9e883d3d33729323ef73bcd11c076c34b80715ec9f7b4fe8bbe3cef80f600`
- R626D：prereg=`b489e31677d1b283ffc7767209d86a107de7237db14bc46d54970b5c08b2261f`，result=`57147e8feb76630248791ade0ddc330dc7d480fabaaae2467fa4a53eb10bc4b2`，md=`d2ae471ff1a5e17fbdc63c232c39873eb82c66973bd303d96302f42bd6c96eda`，runner=`a5ab35fad77b6bc3ef9af68e3f6690d0d77d74f8d5a64aaac02409984d0b0599`
- R627：prereg=`d3bacaa141105970f4f960f56c93667e5cfe3dbdaf74fce0eb7410ae964212f7`，attempt=`cdbacf82e665dada37da050e1a1fd13841baf82e89209c72fb2078365beb50bb`，runner=`4a09dd54b0dfc0b4beb4ab7b0b772f8cc17306eb815feeabbe114fb1af4a1532`

## 已知限制

- R627 attempt1 在结果发布前因 negative_knowledge 字段类型违反 ResearchResultEnvelope 约束而失败（未发布 result/markdown）；R627A 仅修复该发布层字段类型，数据、窗口、gate、run 矩阵与全部阈值不变。
- R627A 是 diagnostic_simulation：复用 R578 的纯历史回测链，但不是对 R578 旧价格快照的逐字节复现；不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据。
- R626D 已公开观察到 static_equal validation 年化超额 -17.36%、excess Sharpe -1.65，远差于 conditional_equal 的 -6.09%；R627A 以此为已知风险，不放宽任何 validation 阈值或窗口。
- R578 原始 preregistration/result/markdown 字节与其 admitted_for_research 状态保持不变；R627A 只新增证据。
- R627A 逐条照搬 R578 原始 14 条 admission gate 阈值，仅将 control 角色由 static_equal 换成 conditional_equal；不放宽、不新增、不替换阈值。
- 当前快照的 HS300 成员与行业历史是当前名单回溯投影的重建代理，存在幸存者偏差；R627A 的绝对水平只对当前快照成立。
- prepared matrix 已在任何收益回测前绑定每窗口 symbols/dates/rows/close_sha256；runtime code 已绑定五个关键文件逐文件 sha256 与完整 code bundle。
- static_equal 与 conditional_equal 共享同一 13 因子 rank percentile 输入，差异仅为宏观门控与 support/fallback；两者差异直接对应门控增量。
- R627A 只读本地历史数据；纯历史 PIT 到 2026-11-05，无前向采集、同步、定时或网络，无订单或 active version。
- 若当前结果未通过 R578 原 gate，说明该 gate 在当前快照上被证伪；不得用参数搜索或阈值调整挽救。
