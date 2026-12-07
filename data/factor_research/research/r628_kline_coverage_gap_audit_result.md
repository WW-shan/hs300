# R628 — K-line 分区覆盖缺口审计

> 研究类型：`attribution`。纯历史 PIT，PIT end=`2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`diagnostic_only`；diagnostic_only 覆盖审计完成。
> R578/R625/R626D/R627A/R579 已发布字节均不修改；R628 只新增证据。

## 结论摘要

- 复核：train prepared matrix 298 / PIT 412 / 缺失 138 / 非 PIT 24；validation 299 / 325 / 54 / 28；recent 451 / 332 / 1 / 120。
- 机制：train 的 725 个 membership session 均有 kline 分区（725 个，缺分区 0 个），但每日分区只有 281-298 只当前名单股票，PIT 实际覆盖仅 203-263 只（缺失率 12.33%-32.33%）。
- 偏差性质：train 缺失 138 只全部非当前名单（138/138），其中 135 只在 PIT end 前只有 2026-10-16..22 五个全市场快照行、3 只全历史无 kline；这是未来指数退出的幸存者选择，不是随机缺失。
- 前视判定：matrix 的 24/28/120 个非窗口 PIT 成员不构成前视；R578 score panel 已按逐日 PIT 成员 inner join，非成员 score null/0，低于 entry_score=70，不能进入 entry。但 matrix 的可得列本身是当前 300 名单回溯面板（+601059.SH），属于数据层幸存者选择。
- 影响：validation 6 个 2x 对照 run（全期/高缺失 Q1/低缺失 Q2-Q3）；全期 static -17.36%、conditional -6.09%，高缺失 Q1 static +5.98%、conditional +3.42%，低缺失 Q2-Q3 static -26.94%、conditional -25.41%。validation 结论仍建立在 299/325 prepared coverage 上，存在未知偏差；若幸存者偏差方向为真，观察到的超额反而偏乐观，gate 拒绝更稳健。
- 合规：R578 prereg 无 `universe_policy`/`known_limits`，result known_limits 无 301/138/54；该 'Clean K-line coverage contains only 301 symbols' 表述实际出现在 R584/R586；R579-SB 已披露 301 clean symbols / 159 of 160 missing / median 52/300。R628 是首次给出 138/54/1 的 per-window 量级和分区级机制，不是首次发现幸存者偏差类别。

## 1. 复核数字（prepared matrix 口径）

| 窗口 | load_start..end | matrix symbols | 窗口内 PIT | PIT 有但无 kline | kline 有但非 PIT | score-bearing symbols | member-day coverage |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2022-01-05..2026-11-05 | 451 | 440 | 3 | 14 | 301 | 82.33% |
| train | 2022-01-05..2024-12-31 | 298 | 412 | 138 | 24 | 274 | 76.11% |
| validation | 2024-09-03..2025-10-13 | 299 | 325 | 54 | 28 | 271 | 87.14% |
| recent | 2025-06-16..2026-11-05 | 451 | 332 | 1 | 120 | 301 | 93.97% |

说明：matrix symbols = `runtime['symbols']`（r526 全历史 PIT union，460）∩ 窗口 load range 内 parquet 实际出现过的 symbols；不是逐窗口 PIT 成员集。score-bearing symbols 是实际 R578 score panel 在该窗口出现过的 symbols（逐日 PIT membership inner join 后）。

## 2. 机制定位：分区全在，行级缺席

- `pre_full_universe`：2026-10-16 前（排除 2026-10-15 残留）kline distinct symbols = 301；当前 300 名单 = 300；pre-full − current = ['601059.SH']；current − pre-full = []。
- train：membership sessions=725，kline partitions=725，missing partition dates=[]；每日 kline row 数 281-298，PIT 覆盖 203-263，缺失 37-97。
- validation：missing rate 10.00%-17.67%，>20% 天数=0；missing count 30-53。
- recent：missing rate 0.00%-10.67%；2026-10-15 单行残留=1；5 个全市场快照行数=[5570, 5563, 5567, 5566, 5567]。
- train 缺失最严重区间：2022-01-05..2024-06-14（590 sessions，max 32.33%）；2022 年均缺失率 28.34%，2023 25.03%，2024 18.31%。

### train 缺失月分布（节选）

| 月份 | sessions | min missing | max missing | avg miss rate |
| --- | ---: | ---: | ---: | ---: |
| 2022-01 | 18 | 91 | 97 | 31.33% |
| 2022-02 | 16 | 91 | 91 | 30.33% |
| 2022-03 | 23 | 91 | 91 | 30.33% |
| 2022-04 | 19 | 91 | 92 | 30.46% |
| 2022-05 | 19 | 91 | 92 | 30.35% |
| 2022-06 | 21 | 80 | 91 | 27.89% |
| 2024-07 | 23 | 51 | 52 | 17.13% |
| 2024-08 | 22 | 51 | 52 | 17.12% |
| 2024-09 | 19 | 52 | 53 | 17.49% |
| 2024-10 | 18 | 51 | 52 | 17.04% |
| 2024-11 | 21 | 51 | 51 | 17.00% |
| 2024-12 | 22 | 37 | 51 | 14.45% |

## 3. 偏差性质：未来退出 = 非随机幸存者选择

- train 缺失组成：{'total': 138, 'current': 0, 'noncurrent': 138, 'no_kline_anywhere': 3, 'only_full_market_5d': 135, 'has_kline_before_2026_10_16': 0, 'exit_histogram': {'2022-01-14': 18, '2022-06-10': 26, '2023-03-17': 10, '2023-06-09': 6, '2023-12-08': 14, '2024-06-14': 11, '2024-12-13': 16, '2025-03-07': 1, '2025-06-13': 6, '2025-09-05': 1, '2025-12-12': 11, '2026-06-12': 18}}
- validation 缺失组成：{'total': 54, 'current': 0, 'noncurrent': 54, 'no_kline_anywhere': 2, 'only_full_market_5d': 52, 'has_kline_before_2026_10_16': 0, 'exit_histogram': {'2024-12-13': 16, '2025-03-07': 1, '2025-06-13': 6, '2025-09-05': 1, '2025-12-12': 11, '2026-06-12': 19}}
- recent 缺失组成：{'total': 1, 'current': 0, 'noncurrent': 1, 'no_kline_anywhere': 1, 'only_full_market_5d': 0, 'has_kline_before_2026_10_16': 0, 'exit_histogram': {'2025-09-05': 1}}

### 缺失组 vs 存在组：唯一共同可观测的 5 日全市场快照 proxy

| 窗口 | group | n | cum5 mean | cum5 median | cum5 std | daily mean | daily std |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| train | missing | 135 | -1.78% | -2.11% | 4.06% | -0.44422% | 2.22040% |
| train | present | 273 | -2.08% | -2.09% | 4.15% | -0.52535% | 2.09031% |
| validation | missing | 52 | -1.79% | -1.70% | 4.43% | -0.44964% | 2.29390% |
| validation | present | 270 | -2.00% | -2.05% | 4.14% | -0.50561% | 2.07285% |

- train missing−present mean cum5=+0.3075%，Welch t=+0.72；validation missing−present mean cum5=+0.2192%，Welch t=+0.33。
- 5 日样本极短、统计功效低；但缺失身份 100% 是未来指数退出，已经足够证明非随机。

### shadow core_score（全 300 PIT 成员横截面代理）

| 窗口 | missing mean/median | present mean/median | missing top10/day | missing top20/day | missing share core>=70 | present share core>=70 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| train | 47.51 / 47.51 | 50.56 / 50.81 | 0.39 | 1.43 | 5.36% | 11.98% |
| validation | 48.08 / 46.80 | 50.31 / 51.26 | 0.42 | 0.61 | 3.26% | 9.72% |

shadow score 说明：实际 score panel 只从 PIT∩kline 行起步；shadow 用全 PIT member × 扩展因子表复算，仅用于判断缺失符号的选择相关性，不是实际可回测 score。

## 4. 前视偏差判定（代码行号证据）

| file:line | verified | role |
| --- | --- | --- |
| `backend/app/backtest/matrix.py:865` | ✅ | matrix 过滤表达式只由 date 范围和请求 symbols 构成 |
| `backend/app/backtest/matrix.py:874` | ✅ | 请求池之外不引入任何 score/价格覆盖条件 |
| `backend/app/backtest/matrix.py:928` | ✅ | prepared matrix 构建时执行上述过滤 |
| `backend/app/backtest/matrix.py:929` | ✅ | 实际 axes 来自 parquet 扫描结果，而非请求池 |
| `backend/app/backtest/matrix.py:2058` | ✅ | _collect_parquet_axes 对区间内任意一天出现过的 symbol 取并集 |
| `scripts/research_r545_stable7_risk_budget.py:392` | ✅ | 请求池 = runtime['symbols']（r526 全历史 PIT union，460 symbols） |
| `scripts/research_r547_incremental_factor_screen.py:283` | ✅ | score 候选 panel 只保留逐日 PIT 成员∩价格行（inner join） |
| `scripts/research_r578_macro_gated_portfolio.py:470` | ✅ | R578.build_score_panel 从逐日 PIT∩价格 panel 起步 |
| `scripts/research_r578_macro_gated_portfolio.py:474` | ✅ | score frame 仅由 candidate_panel 的 symbol/date 构造 |
| `scripts/research_factor_increment_p5.py:962` | ✅ | score/core_score 以 left join 注入 matrix skeleton；非 PIT 成员得到 null |
| `backend/app/backtest/matrix.py:4045` | ✅ | null/非有限 score 被置为 0 |
| `backend/app/strategy/research/factor_rank_research.py:136` | ✅ | entry universe 基于价格有效性，但非 PIT 成员 score 为 0 |
| `backend/app/strategy/research/factor_rank_research.py:146` | ✅ | entry_score=70；score=0 的非 PIT 成员不能进入 entry |
| `backend/app/strategy/research/factor_rank_research.py:147` | ✅ | top_rank 只在 score>=70 的 entry 集合内排序 |

- **非 PIT 成员本身不构成前视**：非窗口 PIT 成员确实进入 matrix 列轴，但 R578.build_score_panel 的 candidate_panel 经 R547._load_price_panel 的 prices.join(membership, how='inner') 已限定为逐日 PIT 成员；_extend_prepared_with_panel 用 left join 注入 score/core_score，非成员得到 null；build_matrix_score 把 null 置 0，低于 entry_score=70，不能进入 entry/top_rank。因此 24/28/120 个非 PIT matrix 列本身不构成前视。
- **但 matrix 可得列是幸存者选择**：但 matrix 的可得列不是全历史 PIT 成员：pre-2026-10-16 分区只包含当前 300 名单（+601059.SH），所有 train/validation PIT-only 缺失符号都是后来退出指数的历史成分。这不是非 PIT 行的前视，而是数据可得性层面的幸存者选择：策略在历史上只能在未来仍存活的名单中选股。

## 5. 影响评估：6 个 validation 2x 对照 run

| window | variant | annual_return | excess_hs300_annual | excess_sharpe | trades |
| --- | --- | ---: | ---: | ---: | ---: |
| validation | static_equal | +5.04% | -17.36% | -1.6529 | 40 |
| validation | conditional_equal | +16.93% | -6.09% | -0.5109 | 41 |
| validation_high_missing | static_equal | +0.41% | +5.98% | +1.3135 | 11 |
| validation_high_missing | conditional_equal | -2.04% | +3.42% | null | 12 |
| validation_low_missing | static_equal | +6.81% | -26.94% | -2.2153 | 31 |
| validation_low_missing | conditional_equal | +8.63% | -25.41% | -1.8847 | 32 |

- baseline validation 与 R626D/R627A 完全一致：True；static=-17.36%，conditional=-6.09%。
- validation 全期 299/325 prepared coverage（271/325 score-bearing，87.1% member-day）存在结构性 PIT 缺口；缺失率 10.0%-17.7% 在全期均匀，无 >20% 日期，无法用剔除单一子区间隔离。6 个 2x 对照 run 中至少一个高/低缺失子区间的 static 或 conditional 超额不为负，因此不能排除子区间/市场状态差异对 validation gate 失败的影响；validation 结论建立在缺失样本上，存在未知偏差，不能把 gate 失败全部归因于缺失或全部归因于策略。

## 6. R578 披露合规判定

| 项目 | 结果 |
| --- | --- |
| R578 prereg 有 universe_policy | False |
| R578 prereg parameters 有 known_limits | False |
| R578 prereg/result 含 301 | False / False |
| R578 result known_limits 提及 clean K-line / 301 | False / False |
| R579-SB clean K-line symbols | 301 |
| R579-SB 历史成分缺 clean K-line | 159 / 460 |
| R579-SB median missing | 52.0 / 300 |

- R578 prereg 没有 universe_policy，也没有 parameters.known_limits；result.known_limits 只有泛泛的 reconstruction proxy 表述，没有 301/138/54 或覆盖数字。
- R579-SB 已披露 clean K-line 301 symbols、159/160 历史成分缺 clean K-line、R578 窗口 median missing 52/300，并明确方向是 R578 收益被高估；R584/R586 prereg/result 也使用同一 'Clean K-line coverage contains only 301 symbols' 表述。
- R628 新增的是 138/54/1 的 per-window PIT 缺口量级、分区级机制（分区全在、行级缺席）以及 prepared matrix eligibility 的直接证据；不是首次发现幸存者偏差类别。

## 7. 绑定快照

- K-line full tree：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`（2166 partitions）
- matrix generation：`aea2b77d48994a9cb96498a4c453bc7a`
- v3 timeseries：`735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f`
- membership：`3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d`
- industry：`4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f`

### KLINE 逐窗口树哈希

| window | load_start..load_end | partitions | tree_sha256 |
| --- | --- | ---: | --- |
| full | 2022-01-05..2026-11-05 | 1170 | `b5f7ebaf1eefb5e24bdd636a0aadff6938047654e9ffc75ce99e1efb003a1e98` |
| recent | 2025-06-16..2026-11-05 | 339 | `ceca67292f32dab4417942a5bdea6751422ad9b63b9f6472da3ff2f08f21194b` |
| train | 2022-01-05..2024-12-31 | 725 | `4e696bcc21f5109799a6a8cfa1eb9c281782269f8493b798f6e2e5135ba0b9a6` |
| validation | 2024-09-03..2025-10-13 | 265 | `1099c2a15214245218ee5603ad10a4e66bc8e6d9cd83a648318825892e28647b` |
| validation_high_missing | 2024-09-03..2025-03-31 | 136 | `31c9bf677b6e5a5f2c38900bbe4e6eaaf5c4cd185f0d0daf4b18a08d3517c417` |
| validation_low_missing | 2024-12-02..2025-10-13 | 208 | `f158a999ecf849fcd2300f1e81905b32656f2445c8c478221b810bd8457dc8f8` |

### Prepared matrix 全指纹

| window | symbols | dates | rows | start..end | close_sha256 |
| --- | ---: | ---: | ---: | --- | --- |
| full | 451 | 1170 | 527670 | 2022-01-05..2026-11-05 | `3849133ac18edc99cc7ac22e8feff498cc31e8a4998758d1f73e6ec9b1f7c741` |
| train | 298 | 725 | 216050 | 2022-01-05..2024-12-31 | `30f6415afb3df0f449e78840de9d3fe669b40f326e6246b3b1b0b1a0cb49b519` |
| validation | 299 | 265 | 79235 | 2024-09-03..2025-10-13 | `0d070dac4bb5af3b75192d2f9abae2bbfcdc6e127747380b4918c3beb537cb32` |
| recent | 451 | 339 | 152889 | 2025-06-16..2026-11-05 | `231a915d7495771150fe85c7b4c62d25e5c3bf5c0c5d96ff158ec5b919d22d0d` |
| validation_high_missing | 299 | 136 | 40664 | 2024-09-03..2025-03-31 | `e623a41a148fb916fb056bb41060120fd50d2fdb5b4aceb5c87a9aad870dffdd` |
| validation_low_missing | 299 | 208 | 62192 | 2024-12-02..2025-10-13 | `fb3e410d95493029fc9d1eb28e5d38aeafda8a2a87b08f6e20db3a990debc749` |

- runtime code bundle：`e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`

### 来源绑定

- R578：prereg=`4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e`，result=`d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb`，md=`02413c4853358e5e66725d625eed63ddec16ad515d0010c2cb67790db039e52a`，runner=`11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3`
- R625：prereg=`8b113c9f96a549762603c309aaea56f4f529abb4d0e590c6e4a3ef394aa35813`，result=`9615bfdf4628400261aefd288525de7009edf0a52b4fa49a4c69bea28b8c5871`，md=`c81f0b0f46ae194246203c03a6ecd02a8234c0ce2bc3e2eca30f66821d9608cc`，runner=`0ef9e883d3d33729323ef73bcd11c076c34b80715ec9f7b4fe8bbe3cef80f600`
- R626D：prereg=`b489e31677d1b283ffc7767209d86a107de7237db14bc46d54970b5c08b2261f`，result=`57147e8feb76630248791ade0ddc330dc7d480fabaaae2467fa4a53eb10bc4b2`，md=`d2ae471ff1a5e17fbdc63c232c39873eb82c66973bd303d96302f42bd6c96eda`，runner=`a5ab35fad77b6bc3ef9af68e3f6690d0d77d74f8d5a64aaac02409984d0b0599`
- R627A：prereg=`ea1cec7ad00465c4341dbbb0ace1356b5c317b272b3d1de2ee2c2912fb57b815`，result=`4883ef0c0d05c1d71204d19be24755a1c01af3ea63266a4546e8a6ec0fbda1e2`，md=`70f78b06681812db455c8f9c9d5c4f66bd7f4bb2d25cecf2a02a067335a8e0fc`，runner=`ec81cab56bf78ad4b89742843012e3106e5f6aff5e542c86cecda72ddcc466d0`
- R579：prereg=`808f2b1f47a265dba553055f3a07cc1ec9b2cf93e03c07d999b16112e4943997`，result=`318db40457e341cbb2641abf7b7ebbed1b9b65cc0ca79cba48939299633b9509`，md=`aa7707764be825047c5479a249fac68b5de0622e2f4ad04ee88c7ceb59615916`，runner=`0ae398e7df7e0f5621b90cb5df83976284d7a5cedc981ec5c3e95e77812a7f60`

## 8. 已知限制

- R628 是纯历史只读 attribution：PIT end=2026-11-05，不采集、不同步、不定时、不联网、不生成订单或 active version。
- R628 不修改 R578/R625/R626D/R627A/R579 任何已发布字节；只新增覆盖审计证据。
- clean K-line universe 是当前 300 名单的回溯面板（+601059.SH）；159 个 R526 历史成分无 clean K-Line，只有 5 个全市场快照日能观测到其中 150 个。
- train 的 138 只 PIT 缺失不是整段分区缺失：725 个 membership session 均有 kline 分区，但每日分区只有 281-298 只当前名单股票，导致 PIT 覆盖率仅 203-263/300。
- validation 的 54 只 PIT 缺失在 265 个 session 中均匀存在（缺失率 10.0%-17.7%，无 >20% 日期），无法用剔除单个子区间隔离；validation 结论建立在 299/325 prepared coverage（271/325 score-bearing symbols，87.1% member-day coverage）上，存在未知偏差。
- 5 个全市场快照仅用于缺失组 vs 存在组的 5 日收益/波动 proxy；样本期极短，不能替代完整历史反事实。
- R578 自身 prereg 没有 universe_policy/known_limits 字段，result known_limits 未披露 301/138/54；R579-SB/R584/R586 已在项目层面披露 301 clean symbols / 159 of 160 historical constituents missing clean K-line / median missing 52/300。
- R628 的 6 个 2x 对照 run 只检验 validation 全期与缺失率高/低两段的描述性差异，不构成因果识别，也不改变 R626D/R627A 的 gate 判定。
- prepared matrix 和 sensitivity prepared matrix 的全部 fingerprint 在任何收益 run 之前绑定；runtime code per-file sha256 绑定。
- output_policy 全 false/null。
