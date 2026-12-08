# R640D — 指数趋势条件化的上行参与（beta 预算管理，attempts 继续）

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`，`survivorship_bias=acknowledged`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> 结论：`rejected`；research_gate_conclusion=`rejected_on_fixed_current_universe`；mirror=`static13_rejected_on_fixed_current_universe`。

## 结论摘要

- 选中点：`t0p0_r40`（T=+0.0，upside top_rank=40）。
- train 2x 年化超额 HS300：+28.52%；train 2x excess Sharpe：+1.7432。
- validation 2x 年化超额：-14.35%；recent：+9.88%；full：+17.21%。
- static13 control（R630 static 原样重跑）full：+14.93%；validation：-14.35%；recent：+7.21%。
- 14 条 gate：primary 12 通过 / 2 失败；失败：`validation_beats_static_control`, `validation_excess_noise_floor`。
- mirror（static13 作 primary）：10 通过 / 4 失败；失败：`full_beats_conditional_control`, `recent_beats_conditional_control`, `validation_beats_conditional_control`, `validation_excess_noise_floor`。
- 更换机制：validation 年化超额 -14.35% vs control -14.35%，改善 +0.00%。

## 引擎支持性与实现

- `StrategyBacktestConfig` 的 `params/overrides` 是整段静态的；`regime_filter` 只按日过滤入场日期，不支持逐日切换 top_rank / entry_score / industry_cap。
- R640D 在 runner 内实现 `RegimeConditionalFactorRankMatrixStrategy`：复用项目 matrix-native strategy 接口，在一次连续 `run_with_evidence` 内按日生成 entry/exit 掩码。
- 因此没有分段拼接，也没有跨段持仓处理；回测是单一连续组合。该逻辑只存在于 runner 中，未修改 `backend/app/`。
- 适配器静态等价自检（最终 pipeline 信号，回测真正消费的层级）：operational=True、pipeline_entry=True、pipeline_exit=True、score=True；raw strategy entry=False（预期为 false，因为适配器内部预执行了 basic filter 与第二次 industry cap）。

## market_trend_score 量纲与 T 的定义

- 原始 `market_trend_score` 量纲：0..100，均值 49.4965、标准差 20.9919；它不是 z。上游是 `regime_builder` 的 0-100 trend 维度分。
- R578/R576 `state_frame`：macro 值先 `shift(1)` 成 T-1 可用值，再用训练窗中位数做 high/low；R640 复用同一个 T-1 序列。
- R640 z：`z_t = (state_value_t - mean_train) / std_train`；mean_train=49.5439137134，std_train=20.8964598595。validation/recent/full 不重估。
- T=0.0 表示训练窗均值以上；T=0.5 / 1.0 表示 +0.5σ / +1σ。缺失 z 归入 defensive。

### validation 日数占比（各 T）

| T | validation 总日 | 趋势强日 | 非趋势日 | 趋势强占比 |
| ---: | ---: | ---: | ---: | ---: |
| +0.0 | 186 | 108 | 78 | +58.06% |
| +0.5 | 186 | 82 | 104 | +44.09% |
| +1.0 | 186 | 48 | 138 | +25.81% |

## 6 点网格（2x）

| 参数 | T | upside rank | train 年化超额 | train excess Sharpe | validation 年化超额 | recent 年化超额 | full 年化超额 | BH q |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `t0p0_r40` | +0.0 | 40 | +28.52% | +1.7432 | -14.35% | +9.88% | +17.21% | +0.6047 |
| `t0p0_r60` | +0.0 | 60 | +28.52% | +1.7432 | -14.35% | +9.88% | +17.21% | +0.6047 |
| `t0p5_r40` | +0.5 | 40 | +25.58% | +1.5741 | -14.35% | +7.21% | +12.67% | +0.6047 |
| `t0p5_r60` | +0.5 | 60 | +25.58% | +1.5741 | -14.35% | +7.21% | +12.67% | +0.6047 |
| `t1p0_r40` | +1.0 | 40 | +26.63% | +1.6953 | -14.35% | +7.21% | +13.04% | +0.6047 |
| `t1p0_r60` | +1.0 | 60 | +26.63% | +1.6953 | -14.35% | +7.21% | +13.04% | +0.6047 |

## 6 点 × 窗口 × 成本数字表

| 参数 | 窗口 | 成本 | 年化收益 | 总收益 | Sharpe | MDD | 平均敞口 | 交易数 | 年化超额 HS300 | excess Sharpe | 下行 capture | 上行 capture |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `t0p0_r40` | full | 2x | +17.54% | +101.56% | +1.2100 | -15.66% | +98.66% | 197 | +17.21% | +1.1871 | -1.4867 | +1.2478 |
| `t0p0_r40` | full | 3x | +16.79% | +96.07% | +1.1600 | -16.11% | +98.63% | 197 | +16.45% | +1.1368 | -1.4209 | +1.2017 |
| `t0p0_r40` | full | 5x | +15.36% | +85.82% | +1.0700 | -16.98% | +98.61% | 197 | +15.00% | +1.0450 | -1.2932 | +1.1139 |
| `t0p0_r40` | train | 2x | +27.98% | +88.77% | +1.7100 | -10.31% | +98.33% | 119 | +28.52% | +1.7432 | -2.0979 | +2.8165 |
| `t0p0_r40` | train | 3x | +27.13% | +85.57% | +1.6600 | -10.50% | +98.34% | 119 | +27.68% | +1.6936 | -2.0198 | +2.7491 |
| `t0p0_r40` | validation | 2x | +8.22% | +6.00% | +0.7300 | -6.13% | +97.31% | 40 | -14.35% | -1.2744 | null | +0.3398 |
| `t0p0_r40` | validation | 3x | +7.39% | +5.40% | +0.6700 | -6.15% | +97.27% | 40 | -15.13% | -1.3721 | null | +0.3059 |
| `t0p0_r40` | recent | 2x | +0.69% | +0.71% | +0.1200 | -13.73% | +97.82% | 51 | +9.88% | +1.7186 | -0.3698 | -0.1859 |
| `t0p0_r40` | recent | 3x | +0.00% | +0.00% | +0.0600 | -14.02% | +97.84% | 51 | +9.19% | null | -0.3098 | -0.1889 |
| `t0p0_r60` | full | 2x | +17.54% | +101.56% | +1.2100 | -15.66% | +98.66% | 197 | +17.21% | +1.1871 | -1.4867 | +1.2478 |
| `t0p0_r60` | full | 3x | +16.79% | +96.07% | +1.1600 | -16.11% | +98.63% | 197 | +16.45% | +1.1368 | -1.4209 | +1.2017 |
| `t0p0_r60` | full | 5x | +15.36% | +85.82% | +1.0700 | -16.98% | +98.61% | 197 | +15.00% | +1.0450 | -1.2932 | +1.1139 |
| `t0p0_r60` | train | 2x | +27.98% | +88.77% | +1.7100 | -10.31% | +98.33% | 119 | +28.52% | +1.7432 | -2.0979 | +2.8165 |
| `t0p0_r60` | train | 3x | +27.13% | +85.57% | +1.6600 | -10.50% | +98.34% | 119 | +27.68% | +1.6936 | -2.0198 | +2.7491 |
| `t0p0_r60` | validation | 2x | +8.22% | +6.00% | +0.7300 | -6.13% | +97.31% | 40 | -14.35% | -1.2744 | null | +0.3398 |
| `t0p0_r60` | validation | 3x | +7.39% | +5.40% | +0.6700 | -6.15% | +97.27% | 40 | -15.13% | -1.3721 | null | +0.3059 |
| `t0p0_r60` | recent | 2x | +0.69% | +0.71% | +0.1200 | -13.73% | +97.82% | 51 | +9.88% | +1.7186 | -0.3698 | -0.1859 |
| `t0p0_r60` | recent | 3x | +0.00% | +0.00% | +0.0600 | -14.02% | +97.84% | 51 | +9.19% | null | -0.3098 | -0.1889 |
| `t0p5_r40` | full | 2x | +13.06% | +70.28% | +0.9300 | -20.07% | +98.75% | 198 | +12.67% | +0.9024 | -1.1399 | +0.9284 |
| `t0p5_r40` | full | 3x | +12.38% | +65.90% | +0.8800 | -20.52% | +98.72% | 198 | +11.99% | +0.8521 | -1.0788 | +0.8877 |
| `t0p5_r40` | full | 5x | +10.95% | +56.92% | +0.7900 | -22.04% | +98.73% | 198 | +10.53% | +0.7600 | -0.9504 | +0.8000 |
| `t0p5_r40` | train | 2x | +25.03% | +77.76% | +1.5400 | -10.63% | +98.25% | 118 | +25.58% | +1.5741 | -2.1505 | +2.2001 |
| `t0p5_r40` | train | 3x | +24.29% | +75.07% | +1.5000 | -10.81% | +98.24% | 118 | +24.85% | +1.5345 | -2.0812 | +2.1427 |
| `t0p5_r40` | validation | 2x | +8.22% | +6.00% | +0.7300 | -6.13% | +97.31% | 40 | -14.35% | -1.2744 | null | +0.3398 |
| `t0p5_r40` | validation | 3x | +7.39% | +5.40% | +0.6700 | -6.15% | +97.27% | 40 | -15.13% | -1.3721 | null | +0.3059 |
| `t0p5_r40` | recent | 2x | -1.98% | -2.02% | -0.1000 | -15.49% | +98.07% | 51 | +7.21% | null | -0.1168 | -0.1859 |
| `t0p5_r40` | recent | 3x | -2.64% | -2.70% | -0.1500 | -15.76% | +98.03% | 51 | +6.54% | null | -0.0594 | -0.1889 |
| `t0p5_r60` | full | 2x | +13.06% | +70.28% | +0.9300 | -20.07% | +98.75% | 198 | +12.67% | +0.9024 | -1.1399 | +0.9284 |
| `t0p5_r60` | full | 3x | +12.38% | +65.90% | +0.8800 | -20.52% | +98.72% | 198 | +11.99% | +0.8521 | -1.0788 | +0.8877 |
| `t0p5_r60` | full | 5x | +10.95% | +56.92% | +0.7900 | -22.04% | +98.73% | 198 | +10.53% | +0.7600 | -0.9504 | +0.8000 |
| `t0p5_r60` | train | 2x | +25.03% | +77.76% | +1.5400 | -10.63% | +98.25% | 118 | +25.58% | +1.5741 | -2.1505 | +2.2001 |
| `t0p5_r60` | train | 3x | +24.29% | +75.07% | +1.5000 | -10.81% | +98.24% | 118 | +24.85% | +1.5345 | -2.0812 | +2.1427 |
| `t0p5_r60` | validation | 2x | +8.22% | +6.00% | +0.7300 | -6.13% | +97.31% | 40 | -14.35% | -1.2744 | null | +0.3398 |
| `t0p5_r60` | validation | 3x | +7.39% | +5.40% | +0.6700 | -6.15% | +97.27% | 40 | -15.13% | -1.3721 | null | +0.3059 |
| `t0p5_r60` | recent | 2x | -1.98% | -2.02% | -0.1000 | -15.49% | +98.07% | 51 | +7.21% | null | -0.1168 | -0.1859 |
| `t0p5_r60` | recent | 3x | -2.64% | -2.70% | -0.1500 | -15.76% | +98.03% | 51 | +6.54% | null | -0.0594 | -0.1889 |
| `t1p0_r40` | full | 2x | +13.42% | +72.68% | +0.9800 | -19.88% | +98.67% | 200 | +13.04% | +0.9525 | -1.0036 | +1.1192 |
| `t1p0_r40` | full | 3x | +12.70% | +67.94% | +0.9300 | -20.26% | +98.67% | 200 | +12.31% | +0.9013 | -0.9398 | +1.0730 |
| `t1p0_r40` | full | 5x | +11.27% | +58.92% | +0.8400 | -21.13% | +98.66% | 200 | +10.86% | +0.8097 | -0.8147 | +0.9835 |
| `t1p0_r40` | train | 2x | +26.08% | +81.65% | +1.6600 | -13.51% | +98.22% | 120 | +26.63% | +1.6953 | -1.9753 | +2.6043 |
| `t1p0_r40` | train | 3x | +25.24% | +78.53% | +1.6200 | -13.73% | +98.24% | 120 | +25.79% | +1.6555 | -1.8967 | +2.5373 |
| `t1p0_r40` | validation | 2x | +8.22% | +6.00% | +0.7300 | -6.13% | +97.31% | 40 | -14.35% | -1.2744 | null | +0.3398 |
| `t1p0_r40` | validation | 3x | +7.39% | +5.40% | +0.6700 | -6.15% | +97.27% | 40 | -15.13% | -1.3721 | null | +0.3059 |
| `t1p0_r40` | recent | 2x | -1.98% | -2.02% | -0.1000 | -15.49% | +98.07% | 51 | +7.21% | null | -0.1168 | -0.1859 |
| `t1p0_r40` | recent | 3x | -2.64% | -2.70% | -0.1500 | -15.76% | +98.03% | 51 | +6.54% | null | -0.0594 | -0.1889 |
| `t1p0_r60` | full | 2x | +13.42% | +72.68% | +0.9800 | -19.88% | +98.67% | 200 | +13.04% | +0.9525 | -1.0036 | +1.1192 |
| `t1p0_r60` | full | 3x | +12.70% | +67.94% | +0.9300 | -20.26% | +98.67% | 200 | +12.31% | +0.9013 | -0.9398 | +1.0730 |
| `t1p0_r60` | full | 5x | +11.27% | +58.92% | +0.8400 | -21.13% | +98.66% | 200 | +10.86% | +0.8097 | -0.8147 | +0.9835 |
| `t1p0_r60` | train | 2x | +26.08% | +81.65% | +1.6600 | -13.51% | +98.22% | 120 | +26.63% | +1.6953 | -1.9753 | +2.6043 |
| `t1p0_r60` | train | 3x | +25.24% | +78.53% | +1.6200 | -13.73% | +98.24% | 120 | +25.79% | +1.6555 | -1.8967 | +2.5373 |
| `t1p0_r60` | validation | 2x | +8.22% | +6.00% | +0.7300 | -6.13% | +97.31% | 40 | -14.35% | -1.2744 | null | +0.3398 |
| `t1p0_r60` | validation | 3x | +7.39% | +5.40% | +0.6700 | -6.15% | +97.27% | 40 | -15.13% | -1.3721 | null | +0.3059 |
| `t1p0_r60` | recent | 2x | -1.98% | -2.02% | -0.1000 | -15.49% | +98.07% | 51 | +7.21% | null | -0.1168 | -0.1859 |
| `t1p0_r60` | recent | 3x | -2.64% | -2.70% | -0.1500 | -15.76% | +98.03% | 51 | +6.54% | null | -0.0594 | -0.1889 |

## static13 control（R630 static 原样 9 run 重跑）

| 窗口 | 成本 | 年化收益 | Sharpe | MDD | 交易数 | 年化超额 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| full | 2x | +15.29% | +1.0800 | -16.08% | 196 | +14.93% |
| full | 3x | +14.56% | +1.0400 | -16.53% | 196 | +14.20% |
| full | 5x | +13.10% | +0.9400 | -17.51% | 196 | +12.71% |
| train | 2x | +26.06% | +1.6100 | -13.37% | 120 | +26.62% |
| train | 3x | +25.20% | +1.5700 | -13.59% | 120 | +25.75% |
| validation | 2x | +8.22% | +0.7300 | -6.13% | 40 | -14.35% |
| validation | 3x | +7.39% | +0.6700 | -6.15% | 40 | -15.13% |
| recent | 2x | -1.98% | -0.1000 | -15.49% | 51 | +7.21% |
| recent | 3x | -2.64% | -0.1500 | -15.76% | 51 | +6.54% |

- control 逐位校验：9/9 run 的 stats/trade_count/metrics 字段与 R630 result `76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b` 完全一致。

## 选中点 14 条 gate

| check | 结果 | 阈值/对照 | 说明 |
| --- | --- | --- | --- |
| `downside_capture_max` | PASS | 1.0 | -1.4867；PASS by +2.4867 |
| `excess_sharpe_min` | PASS | 0.4 | +1.1871；PASS by +0.7871 |
| `formal_evidence_all_passed` | PASS | True | true；PASS |
| `full_beats_static_control` | PASS | 0.0 | +17.21% vs +14.93% (spread +2.28%)；PASS by +0.0228 |
| `full_excess_annual_min` | PASS | 0.08 | +17.21%；PASS by +0.0921 |
| `no_leverage_max_exposure` | PASS | 1.0 | 0.9866；PASS by +0.0134 |
| `primary_core_excess` | PASS | True | true；PASS |
| `primary_symmetric_capture_diagnostic` | PASS | True | true；PASS |
| `recent_beats_static_control` | PASS | 0.0 | +9.88% vs +7.21% (spread +2.67%)；PASS by +0.0267 |
| `recent_excess_annual_positive` | PASS | 0.0 | +9.88%；PASS by +0.0988 |
| `stress_3x_excess_annual_min` | PASS | 0.06 | +16.45%；PASS by +0.1045 |
| `upside_capture_min_defensive` | PASS | 0.0 | +1.2478；PASS by +1.2478 |
| `validation_beats_static_control` | FAIL | 0.0 | -14.35% vs -14.35% (spread +0.00%)；FAIL by +0.0000 |
| `validation_excess_noise_floor` | FAIL | -0.02 | -14.35%；FAIL by -0.1235 |

## 趋势 / 非趋势分档超额（选中点，2x）

口径：按持有日 HS300 收益分组；strategy / HS300 为该组交易日内复合收益，excess=复合收益差；capture=日均策略收益/日均指数收益。

| 窗口 | 档 | 日数 | 占比 | 策略复合 | HS300 复合 | 复合超额 | 日均超额 | capture |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | strong | 525 | +48.08% | +51.72% | +15.30% | +36.42% | +0.05% | +2.4914 |
| full | defensive | 567 | +51.92% | +32.85% | -11.04% | +43.89% | +0.07% | -3.5791 |
| train | strong | 310 | +47.84% | +55.79% | +9.67% | +46.12% | +0.11% | +3.9374 |
| train | defensive | 338 | +52.16% | +21.17% | -10.53% | +31.70% | +0.09% | -2.1267 |
| validation | strong | 108 | +58.06% | +5.07% | +12.91% | -7.84% | -0.07% | +0.4151 |
| validation | defensive | 78 | +41.94% | +0.89% | +3.40% | -2.51% | -0.04% | +0.2966 |
| recent | strong | 106 | +41.25% | -3.48% | -5.76% | +2.28% | +0.02% | +0.6187 |
| recent | defensive | 151 | +58.75% | +4.34% | -3.84% | +8.18% | +0.05% | -1.6761 |

## beta_excess（NW20 HAC）变化

模型：`excess_t = alpha + beta_excess * r_index,t + eps_t`，Bartlett Newey-West lag=20；beta_strategy=beta_excess+1。

| 窗口 | selected beta_excess | control beta_excess | Δ(selected-control) | selected beta t |
| --- | ---: | ---: | ---: | ---: |
| full | -0.5280 | -0.5295 | +0.0015 | -6.17 |
| train | -0.3558 | -0.3564 | +0.0006 | -5.43 |
| validation | -0.4506 | -0.4506 | +0.0000 | -5.98 |
| recent | -1.0049 | -0.9954 | -0.0094 | -13.22 |

## 2025-08 / 2025-09 最差月改善

| 月 | selected 策略 | HS300 | selected 超额 | control 超额 | 改善 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025-08 | +4.98% | +10.33% | -5.35% | -5.35% | +0.00% |
| 2025-09 | -3.02% | +3.20% | -6.22% | -6.22% | +0.00% |

- 两月改善合计：+0.00%。

## 与 R630 static 对照

| 指标 | R640 选中点 | R630 static13 | 变化 |
| --- | ---: | ---: | ---: |
| full 年化超额 | +17.21% | +14.93% | +2.28% |
| validation 年化超额 | -14.35% | -14.35% | +0.00% |
| recent 年化超额 | +9.88% | +7.21% | +2.67% |

## 运行、绑定与哈希

- run 数：63（6 点 × 9 + static13 control × 9）。
- runner sha256：`33555afcdea8d70b93921e2450fd4661ec5135682313f589bc0853674a7c74f9`。
- preregistration sha256：`3574fb04dba3950301e42fda8c1080c9a8dc80ecef87c8505e00f2d44ec619d7`。
- result / markdown sha256 见 sidecar；台账 record_id 见运行输出。
- kline full tree：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`。
- v3 timeseries tree：`735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f`。
- market_trend_score definition sha256：`0344c8c9f2767fdb97f1eb2384fcff4dc1d2148113c99ded39d6ed5d8bcd5322`。
- prepared matrix full close：`fce34220b6aff42c35547d6d8c7e05c5eb0c1c053013635a7f15bc46dd45d7cf`。
- runtime code bundle：`e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec`。

## 已知限制

- R640A 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- R640 attempt1 在 63 个 run 已完成后因 runner 内一个 points 计数断言（sum(len(window-dict)) != 6）失败；该断言不触碰任何回测字节或收益。R640A 仅修复该 runner 断言并重跑同一冻结设计，R640 preregistration 与 attempt1 证据保持不可变。
- R640A attempt1 在 63 个 run 已完成后因 Markdown 渲染读取旧键 entry_equal（已改名为 raw_strategy_entry_equal）失败；失败发生在结果发布前，未改动任何结果字节。R640B 仅修复该发布层键名并重跑同一冻结设计，R640/R640A 的 preregistration、attempt1 与 runner 证据保持不可变。
- R640B attempt1 在 63 个 run 已完成后因 Markdown 渲染把 recent 成本字典当作单行读取（row['recent']['metrics']）失败；失败发生在结果发布前，未改动任何结果字节。R640C 仅修复该发布层访问并重跑同一冻结设计，R640/R640A/R640B 的 preregistration、attempt1 与 runner 证据保持不可变。
- R640C 已发布 rejected 结果，但其 metrics.grid_table 在 train/validation 3x 行误用了 row[window]（2x 行），导致该表这两列重复 2x；gate 与 points 内的 train_3x/validation_3x 数值是正确的，run 证据本身未受影响。R640D 只修复该发布层表格访问并重跑同一冻结设计，R640C 的 preregistration/result/markdown/runner 字节保持不可变。
- 固定池严格复用 R630 build_fixed_universe：current_members.json 300 只按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 筛出 283 只；symbol hash 必须为 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。
- 评分严格只用 R630 static_equal 的 core_score（13 因子 rank percentile 等权均值），不读取 conditional score，不改变任何因子方向或权重。
- market_trend_score 原始量纲是 0-100 regime score（不是 z）。R640A 的 T ∈ {0.0,0.5,1.0} 定义为训练窗 T-1 值的 z 阈值（z=(value_{t-1}-mean_train)/std_train）：0.0=均值、0.5=+0.5σ、1.0=+1σ；validation/recent/full 不重估 μ/σ。
- R578/R576 的 state_frame 已 shift(1) 使用 T-1 值；R640A 的逐日 regime 映射也只使用该序列，entry 仍为 open_t+1，严禁前视。
- R640A 的 top_rank/entry_score 放宽不会改变 max_positions=10 的持仓上限；它只是扩大候选集/降低门槛，不能假设组合会变得更分散或 beta 会机械上升。
- industry_cap=6 相对 3 是放宽行业集中限制，可能提高单一行业暴露而不是提高分散度；行业历史来自 r526 industry_history 的重建 proxy，不是严格发布时点 vintage。
- 项目引擎没有原生 per-day execution-parameter 调度；R640A 用 runner 内 matrix-native strategy 适配器在单次连续 run 内按日生成 entry 信号，未修改 backend/app，未做分段拼接或跨段持仓处理。
- 所有 63 个 run 走项目 engine 的 run_with_evidence + require_formal_evidence；formal_evidence 仅用于诊断证据，不是 project_formal 准入声明。
- Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。
- 5x 成本是压力诊断，不是硬否决；3x full >= 6% 是硬 gate，无杠杆且最大平均敞口 <= 100%。
- R640A 不是 forward OOS、shadow 或 paper 证据；固定当前成分池历史结果不构成 active、订单或生产准入。
- R630/R637A/R578/R601 已发布文件字节保持不变；R640A 只新增证据，不修改旧 admission 或旧结论。

## 未尽事项

- R640 只测试 6 个冻结点；没有事后扩展 T/rank 网格。
- top_rank/entry_score 放宽不等于增加 max_positions；若 beta 没改善，需要下一轮直接研究仓位/杠杆 beta 预算，而不是继续调选股门槛。
- 固定当前成分池的 survivorship bias 无法在本地补回；不可将结果解释为历史 PIT alpha。
- 本结果不是 forward OOS/shadow/paper 证据，不可升级 active。
