# R626 — R578 原始 admission gate 当前快照重验

> 研究类型：`diagnostic_simulation`。纯历史 PIT，PIT end=`2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`；research_gate_conclusion=`rejected_on_current_snapshot`。
> R578 原 result：`admitted_for_research`（原始字节不改）；R626 不继承其状态，只按原始阈值重验。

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

## 三 variant × 窗口 × 成本

> 每个 run 的 excess/sharpe/capture 均按该 run 自己的 curve/comparison 计算；R578 的 3x/5x comparison 字段复用 2x 的展示缺陷未在此沿用。

| variant | window | cost | annual_return | excess_hs300_annual | excess_sharpe | downside_capture | upside_capture | trades |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| conditional_equal | full | 2x | +11.99% | +11.59% | +0.8218 | -0.5176 | +1.3375 | 217 |
| conditional_equal | full | 3x | +11.24% | +10.84% | +0.7712 | -0.4489 | +1.2944 | 217 |
| conditional_equal | full | 5x | +9.71% | +9.28% | +0.6784 | -0.3099 | +1.2020 | 217 |
| conditional_equal | validation | 2x | +16.93% | -6.09% | -0.5109 | null | +0.6928 | 41 |
| conditional_equal | recent | 2x | -6.55% | +2.59% | null | +0.2379 | -0.2365 | 52 |
| conditional_equal | recent | 3x | -7.13% | +2.01% | null | +0.2887 | -0.2396 | 52 |
| conditional_equal | recent | 5x | -8.44% | +0.69% | null | +0.4028 | -0.2474 | 52 |
| static_equal | full | 2x | +13.90% | +13.53% | +0.9538 | -1.0702 | +1.1261 | 202 |
| static_equal | full | 3x | +13.16% | +12.78% | +0.9128 | -1.0049 | +1.0793 | 202 |
| static_equal | full | 5x | +11.70% | +11.30% | +0.8209 | -0.8722 | +0.9902 | 202 |
| static_equal | validation | 2x | +5.04% | -17.36% | -1.6529 | null | +0.2092 | 40 |
| static_equal | recent | 2x | -3.25% | +5.90% | null | -0.0789 | -0.2365 | 52 |
| static_equal | recent | 3x | -3.89% | +5.26% | null | -0.0224 | -0.2396 | 52 |
| static_equal | recent | 5x | -5.34% | +3.80% | null | +0.1049 | -0.2474 | 52 |
| conditional_vol14 | full | 2x | +8.75% | +8.30% | +0.7116 | -0.3467 | +0.9901 | 217 |
| conditional_vol14 | validation | 2x | +13.94% | -8.93% | -0.8267 | null | +0.5723 | 41 |
| conditional_vol14 | recent | 2x | -6.60% | +2.55% | null | +0.2427 | -0.2365 | 52 |

## 14 条 admission gate 新旧对照

| # | gate | 旧发布值 | 当前值 | 阈值 | 旧判定 | 新判定 | 差距 |
| ---: | --- | ---: | ---: | ---: | --- | --- | ---: |
| 1 | downside_capture_max | -0.6185 | -0.5176 | +1.0000 | PASS | PASS | PASS by +1.5176 |
| 2 | excess_sharpe_min | +0.8530 | +0.8218 | +0.4000 | PASS | PASS | PASS by +0.4218 |
| 3 | formal_evidence_all_passed | true | true | true | PASS | PASS | PASS |
| 4 | full_beats_static_control | +12.23% vs +7.93% | +11.59% vs +13.53% | +0.0000 | PASS | FAIL | FAIL by -0.0194 |
| 5 | full_excess_annual_min | +0.1223 | +0.1159 | +0.0800 | PASS | PASS | PASS by +0.0359 |
| 6 | no_leverage_max_exposure | 0.8289 | 0.9861 | +1.0000 | PASS | PASS | PASS by +0.0139 |
| 7 | primary_core_excess | true | true | true | PASS | PASS | PASS |
| 8 | primary_symmetric_capture_diagnostic | true | true | true | PASS | PASS | PASS |
| 9 | recent_beats_static_control | +10.76% vs +7.56% | +2.59% vs +5.90% | +0.0000 | PASS | FAIL | FAIL by -0.0331 |
| 10 | recent_excess_annual_positive | +0.1076 | +0.0259 | +0.0000 | PASS | PASS | PASS by +0.0259 |
| 11 | stress_3x_excess_annual_min | +0.1154 | +0.1084 | +0.0600 | PASS | PASS | PASS by +0.0484 |
| 12 | upside_capture_min_defensive | +1.2394 | +1.3375 | +0.0000 | PASS | PASS | PASS by +1.3375 |
| 13 | validation_beats_static_control | -0.68% vs -16.32% | -6.09% vs -17.36% | +0.0000 | PASS | PASS | PASS by +0.1126 |
| 14 | validation_excess_noise_floor | -0.0068 | -0.0609 | -0.0200 | PASS | FAIL | FAIL by -0.0409 |

## 失败条目与差距

- `full_beats_static_control`: 旧 0.04301358 -> 当前 -0.01936929；阈值 0.0；FAIL by -0.0194。
- `recent_beats_static_control`: 旧 0.03197045 -> 当前 -0.03307887；阈值 0.0；FAIL by -0.0331。
- `validation_excess_noise_floor`: 旧 -0.00679441 -> 当前 -0.06091683；阈值 -0.02；FAIL by -0.0409。

## R578 原始 16 个 gate 字段判定

| prereg gate | threshold | old_pass | new_pass | carried_by |
| --- | ---: | --- | --- | --- |
| downside_capture_max | 1.0 | True | True | downside_capture_max |
| excess_sharpe_min | 0.4 | True | True | excess_sharpe_min |
| five_x_hard_rejection | False | True | True | policy_disabled_not_an_admission_gate |
| formal_evidence_required | True | True | True | formal_evidence_all_passed |
| full_beats_static_control | True | True | False | full_beats_static_control |
| full_excess_annual_min | 0.08 | True | True | full_excess_annual_min |
| max_exposure_pct | 1.0 | True | True | no_leverage_max_exposure |
| no_leverage | True | True | True | no_leverage_max_exposure |
| primary_core_excess | True | True | True | primary_core_excess |
| primary_symmetric_capture_diagnostic | True | True | True | primary_symmetric_capture_diagnostic |
| recent_beats_static_control | True | True | False | recent_beats_static_control |
| recent_excess_annual_positive | True | True | True | recent_excess_annual_positive |
| stress_3x_excess_annual_min | 0.06 | True | True | stress_3x_excess_annual_min |
| upside_capture_min_defensive | 0.0 | True | True | upside_capture_min_defensive |
| validation_beats_static_control | True | True | True | validation_beats_static_control |
| validation_excess_noise_floor | -0.02 | True | False | validation_excess_noise_floor |

## R578 / R625 来源绑定

- R578：prereg=`4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e`，result=`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`，md=`02413c4853358e5e66725d625eed63ddec16ad515d0010c2cb67790db039e52a`，runner=`11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3`
- R625：prereg=`8b113c9f96a549762603c309aaea56f4f529abb4d0e590c6e4a3ef394aa35813`，result=`9615bfdf4628400261aefd288525de7009edf0a52b4fa49a4c69bea28b8c5871`，md=`c81f0b0f46ae194246203c03a6ecd02a8234c0ce2bc3e2eca30f66821d9608cc`，runner=`0ef9e883d3d33729323ef73bcd11c076c34b80715ec9f7b4fe8bbe3cef80f600`
- R626：prereg=`7671fc206d36902d6abd17ce11323dcad577ab6c68d388db335e2055269825fd`，attempt=`c2db22604938e42441d7aff584027b71a13c67b0bf945a094effc7649dfa30ca`，runner=`ca43368b15e75baed4856abe1385eac57e8f28adf812bd286a550e23a99e2b16`
- R626A：prereg=`25d260324e8c1dea867a39cfc00778662331c785e3fa9cdaedbfbde039f7517f`，result=`7b28dc2957081bdba1ab15a32dbb1f163e576093f3c750ab3c6e8561772f77f6`，md=`62b4770e83ca8a6b65c2a8dbfc9dac0b85b8776b6037a7041099fb01c2194813`，runner=`9b1e8917b0695e0c647dc95364cf87f5816426d68d918994f2ec87d1bd193b42`
- R626B：prereg=`93a8617a6393ff939c870e22ac423368ae12612ef7e4bd91c96f6e5dc49fd6fc`，attempt=`4b343ea052f74690cee073890df0599cbdfc64cd59fd810375c6f7b8f387a465`，runner=`4fa15c3e72fc7a41737552c39edb25e5ebc170b3b470666eedbe8a946e6428a2`
- R626C：prereg=`ff856e459b76291b13ad3c25138c1832da82344f2ffd0695b34e418973b07124`，attempt=`006db83152bd5ab60509932315b43b4566a5eade60935fad0810faf87e1dede7`，runner=`3418a9c88c6efa4efe8daebc471f86c038535f0c9a052b4002de1c939f38d621`

## 已知限制

- R626D 是 R626→R626A→R626B→R626C 之后的绑定完备重验：R626 attempt1 在结果发布前因展示层 KeyError 失败；R626A 已发布为 rejected，但其 prereg 未绑定 prepared matrix 的 rows/close_sha256 与 runtime code per-file sha256；R626B/R626C 冻结完整绑定但分别在 run 前因 full 窗口映射和 prepared full 矩阵缺失失败；R626D 保留前序字节，修复后按同一数据、阈值与 17-run 矩阵重跑。
- R626 是当前本地快照（kline_daily_enriched 完整树哈希与逐窗口树哈希均已绑定，PIT end=2026-11-05）上的纯历史诊断重验，不是对 R578 旧价格快照的逐字节复现。
- R578 原始 preregistration/result/markdown 字节与其 `admitted_for_research` 状态保持不变；R626 只新增自己的证据，不改写或回滚任何已发布文件。
- R626 逐条照搬 R578 preregistration 的原始 admission gate 阈值；不放宽、不新增、不替换阈值，也不因当前结果改变 gate 定义。
- 当前快照的 HS300 成员与行业历史是当前名单回溯投影的重建代理，存在幸存者偏差；R626 的绝对水平只对当前快照成立。
- prepared matrix 已在任何收益回测前绑定每窗口 symbols/dates/rows/start/end/close_sha256；runtime code 已绑定逐文件 sha256 与完整 code bundle。
- R626 为 diagnostic_simulation，不构成 project_formal 准入、策略激活、交易建议或前向 OOS 证据；output_policy 全为 false/null。
- R626 只读本地历史数据；不采集、不同步、不定时、不联网、不生成订单或 active version。
- 若当前结果未通过 R578 原 gate，说明该 gate 在当前快照上被证伪；不得用参数搜索或阈值调整挽救。
