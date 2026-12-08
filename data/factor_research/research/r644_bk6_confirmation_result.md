# R644 — B_K6 单候选预注册确认 + K 阈值稳健性

> 研究类型：`diagnostic_simulation`。`universe_policy=fixed_current_constituents`，`historical_pit_claim=false`，`survivorship_bias=acknowledged`。
> 纯历史数据截止 `2026-11-05`；无前向采集、同步、定时、网络、订单或 active version。
> Primary：`conditional_state_ep_b_k6`（K=6, w_max=1，唯一预注册候选）。结论：`diagnostic_only` / `admitted_on_fixed_current_universe_diagnostic_only`。

## 结论摘要

- 固定池直接复用 R630：283 只；symbol hash `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`。
- **B_K6 9 run 与 R643B 已发布 B_K6 逐位一致**：`True`（mismatches=[]）。
- **B_K6 n_active<6 的 score 与 R630 conditional_equal 一致**（EP 退出期=纯门控）：`True`（227039 行，null_mismatch=0）。
- R630 static13 control 9 run 与 R636 已验证 static13_control 交叉核对：`True`。
- **B_K6 14 条 gate：通过 `14` / 失败 `0`**；结论 `admitted_on_fixed_current_universe_diagnostic_only`。
- validation 2x 超额 `+0.27%`（距 -2% 底线 `+2.27%`）；full `+16.38%`；recent `+9.31%`；train `+28.93%`。
- K 稳健性：K=5 与 K=7 均满足 validation >= -2% 底线：机制对 K 阈值稳健（稳健性披露，非 gate、非选参）。
- BH-FDR 诚实披露：B_K6 在 R643B 4 点 family 中 p=0.1475528358、q=0.2474236536 > 0.20；本轮单候选确认不改变该 family 的 q。统计显著性未达 q<=0.20，本候选是 gate-passing 但统计边际，不得声称显著。

## 结构校验（必须先过）

| check | pass | compared runs/rows | mismatches |
| --- | --- | ---: | --- |
| B_K6 vs R643B published B_K6（9 run 逐位） | True | 9 | [] |
| B_K6 n_active<6 vs R630 conditional_equal（分数级） | True | 227039 | 0 null |
| R630 static vs R636 static13_control | True | 9 | [] |

## Primary B_K6 — 14 gate 逐条判定

| # | gate | 判定 | 数值 | 差距 |
| ---: | --- | --- | --- | --- |
| 1 | downside_capture_max | PASS | -1.0611 | PASS by +2.0611 |
| 2 | excess_sharpe_min | PASS | +1.0876 | PASS by +0.6876 |
| 3 | formal_evidence_all_passed | PASS | true | PASS |
| 4 | full_beats_static_control | PASS | +16.38% vs +14.93% (spread +1.45%) | PASS by +0.0145 |
| 5 | full_excess_annual_min | PASS | +16.38% | PASS by +0.0838 |
| 6 | no_leverage_max_exposure | PASS | 0.9853 | PASS by +0.0147 |
| 7 | primary_core_excess | PASS | true | PASS |
| 8 | primary_symmetric_capture_diagnostic | PASS | true | PASS |
| 9 | recent_beats_static_control | PASS | +9.31% vs +7.21% (spread +2.10%) | PASS by +0.0210 |
| 10 | recent_excess_annual_positive | PASS | +9.31% | PASS by +0.0931 |
| 11 | stress_3x_excess_annual_min | PASS | +15.59% | PASS by +0.0959 |
| 12 | upside_capture_min_defensive | PASS | +1.5139 | PASS by +1.5139 |
| 13 | validation_beats_static_control | PASS | +0.27% vs -14.35% (spread +14.62%) | PASS by +0.1462 |
| 14 | validation_excess_noise_floor | PASS | +0.27% | PASS by +0.0227 |

- gate 表行数：`14`；prereg gate key 数：`15`（15 个字段承载 14 条 admission check，与 R578/R630 原样一致）。
- stress gate 3x full 年化超额：`+15.59%`；max avg exposure（全部 full run）：`0.9853`。

## K 稳健性披露（K∈{5,6,7}，非选参、非 gate）

| K | variant | validation excess | full excess (2x) | recent excess (2x) | excess Sharpe | train excess (2x) | validation >= -2% |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 5 | conditional_state_ep_b_k5 | +0.46% | +18.35% | +9.31% | +1.2185 | +28.83% | True |
| 6 | conditional_state_ep_b_k6 | +0.27% | +16.38% | +9.31% | +1.0876 | +28.93% | True |
| 7 | conditional_state_ep_b_k7 | +0.27% | +18.01% | +10.50% | +1.1790 | +32.46% | True |

- K=5 与 K=7 均满足 validation >= -2% 底线：机制对 K 阈值稳健（稳健性披露，非 gate、非选参）。

## 变体 × 窗口 × 成本数字

| variant | window | cost | total_return | annual_return | sharpe | max_drawdown | excess_hs300_annual | excess_hs300_recent | validation_excess_hs300_annual | excess_sharpe | downside_capture | upside_capture |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| conditional_state_ep_b_k5 | full | 2x | +110.07% | +18.67% | +1.2400 | -16.88% | +18.35% | null | null | +1.2185 | -1.1694 | +1.6716 |
| conditional_state_ep_b_k5 | full | 3x | +104.04% | +17.87% | +1.2000 | -17.38% | +17.54% | null | null | +1.1781 | -1.1013 | +1.6207 |
| conditional_state_ep_b_k5 | full | 5x | +92.44% | +16.29% | +1.1100 | -18.27% | +15.95% | null | null | +1.0866 | -0.9571 | +1.5273 |
| conditional_state_ep_b_k5 | train | 2x | +89.95% | +28.29% | +1.6400 | -9.11% | +28.83% | null | null | +1.6714 | -1.8448 | +3.2010 |
| conditional_state_ep_b_k5 | train | 3x | +86.67% | +27.43% | +1.6000 | -9.19% | +27.97% | null | null | +1.6315 | -1.7663 | +3.1294 |
| conditional_state_ep_b_k5 | validation | 2x | +17.09% | +23.83% | +1.8800 | -5.35% | +0.46% | null | null | +0.0366 | null | +0.9676 |
| conditional_state_ep_b_k5 | validation | 3x | +16.40% | +22.84% | +1.8100 | -5.46% | -0.48% | null | null | -0.0377 | null | +0.9285 |
| conditional_state_ep_b_k5 | recent | 2x | +0.13% | +0.12% | +0.0700 | -14.32% | +9.31% | null | null | +5.4333 | -0.3158 | -0.1859 |
| conditional_state_ep_b_k5 | recent | 3x | -0.73% | -0.72% | +0.0000 | -14.78% | +8.47% | null | null | null | -0.2415 | -0.1889 |
| conditional_state_ep_b_k6 | full | 2x | +95.55% | +16.72% | +1.1100 | -19.77% | +16.38% | null | null | +1.0876 | -1.0611 | +1.5139 |
| conditional_state_ep_b_k6 | full | 3x | +89.94% | +15.94% | +1.0700 | -20.20% | +15.59% | null | null | +1.0467 | -0.9959 | +1.4622 |
| conditional_state_ep_b_k6 | full | 5x | +79.00% | +14.37% | +0.9700 | -21.12% | +14.00% | null | null | +0.9449 | -0.8505 | +1.3702 |
| conditional_state_ep_b_k6 | train | 2x | +90.33% | +28.39% | +1.6100 | -11.53% | +28.93% | null | null | +1.6406 | -1.9752 | +3.0527 |
| conditional_state_ep_b_k6 | train | 3x | +87.06% | +27.53% | +1.5700 | -11.72% | +28.07% | null | null | +1.6010 | -1.8979 | +2.9810 |
| conditional_state_ep_b_k6 | validation | 2x | +16.95% | +23.63% | +1.9200 | -4.89% | +0.27% | null | null | +0.0222 | null | +0.9595 |
| conditional_state_ep_b_k6 | validation | 3x | +16.32% | +22.73% | +1.8600 | -5.02% | -0.58% | null | null | -0.0478 | null | +0.9239 |
| conditional_state_ep_b_k6 | recent | 2x | +0.13% | +0.12% | +0.0700 | -14.32% | +9.31% | null | null | +5.4333 | -0.3158 | -0.1859 |
| conditional_state_ep_b_k6 | recent | 3x | -0.73% | -0.72% | +0.0000 | -14.78% | +8.47% | null | null | null | -0.2415 | -0.1889 |
| conditional_state_ep_b_k7 | full | 2x | +107.52% | +18.33% | +1.2000 | -20.28% | +18.01% | null | null | +1.1790 | -1.2563 | +1.6179 |
| conditional_state_ep_b_k7 | full | 3x | +101.30% | +17.50% | +1.1500 | -20.72% | +17.17% | null | null | +1.1285 | -1.1867 | +1.5631 |
| conditional_state_ep_b_k7 | full | 5x | +89.92% | +15.94% | +1.0600 | -21.60% | +15.59% | null | null | +1.0367 | -1.0446 | +1.4686 |
| conditional_state_ep_b_k7 | train | 2x | +104.17% | +31.94% | +1.7500 | -8.63% | +32.46% | null | null | +1.7787 | -2.1889 | +3.4820 |
| conditional_state_ep_b_k7 | train | 3x | +100.42% | +30.99% | +1.7000 | -8.63% | +31.52% | null | null | +1.7292 | -2.1050 | +3.4019 |
| conditional_state_ep_b_k7 | validation | 2x | +16.95% | +23.63% | +1.9200 | -4.89% | +0.27% | null | null | +0.0222 | null | +0.9595 |
| conditional_state_ep_b_k7 | validation | 3x | +16.32% | +22.73% | +1.8600 | -5.02% | -0.58% | null | null | -0.0478 | null | +0.9239 |
| conditional_state_ep_b_k7 | recent | 2x | +1.34% | +1.30% | +0.1700 | -14.32% | +10.50% | null | null | +1.3729 | -0.4280 | -0.1859 |
| conditional_state_ep_b_k7 | recent | 3x | +0.45% | +0.44% | +0.1000 | -14.78% | +9.63% | null | null | +2.1881 | -0.3515 | -0.1889 |

## 四方对照（validation / full / recent）

| row | full excess | validation excess | recent excess | gap to -2% | excess Sharpe | downside | upside |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| R630 static13 | +14.93% | -14.35% | +7.21% | -12.35% | +1.0547 | -1.2910 | +1.0898 |
| R630 conditional_equal | +14.87% | -5.07% | +6.91% | -3.07% | +1.0257 | -0.8620 | +1.4484 |
| R636 conditional_ep | +17.08% | -10.67% | +5.16% | -8.67% | +1.0989 | -0.6894 | +1.8557 |
| R643B A_wmax1 (R643B selected) | +17.76% | -4.21% | +6.75% | -2.21% | +1.1885 | -1.1474 | +1.6143 |
| R644 conditional_state_ep_b_k6 (primary) | +16.38% | +0.27% | +9.31% | +2.27% | +1.0876 | -1.0611 | +1.5139 |

- validation 差：vs R630 conditional `+5.35%`；vs R636 conditional_ep `+10.94%`；vs R643B A_wmax1 `+4.48%`。

## n_active 分布与 EP 权重（额外披露）

### validation 期 n_active 分布

| n_active | rows |
| ---: | ---: |
| 1 | 4528 |
| 2 | 24303 |
| 3 | 5363 |
| 4 | 9613 |
| 5 | 3959 |
| 6 | 1130 |
| 7 | 2830 |
| 8 | 283 |
| 9 | 566 |

### EP 平均权重 w_t（按窗口；B_K6 的均值即 EP 开启日占比）

| window | conditional_state_ep_b_k5 | conditional_state_ep_b_k6 | conditional_state_ep_b_k7 |
| --- | ---: | ---: | ---: |
| full | 0.5601 | 0.4850 | 0.3907 |
| train | 0.7814 | 0.6889 | 0.5702 |
| validation | 0.1668 | 0.0915 | 0.0700 |
| recent | 0.2867 | 0.2557 | 0.1704 |
- fallback 频率：full=5658/309005 (1.83%); train=564/183498 (0.31%); validation=4528/52575 (8.61%); recent=566/72932 (0.78%)。

## beta/alpha（NW20）validation 分解

- 模型：日超额 = alpha + beta_excess × HS300 日收益，Bartlett Newey-West HAC lag=20。
- `conditional_state_ep_b_k5`：beta_excess=`-0.5213`，alpha_cum=`+7.06%`，beta_cum=`-10.06%`，NW20 t(beta)=`-9.9715`。
- `conditional_state_ep_b_k6`：beta_excess=`-0.5382`，alpha_cum=`+7.23%`，beta_cum=`-10.38%`，NW20 t(beta)=`-9.7296`。
- `conditional_state_ep_b_k7`：beta_excess=`-0.5382`，alpha_cum=`+7.23%`，beta_cum=`-10.38%`，NW20 t(beta)=`-9.7296`。

## 2025-08 / 2025-09 月度改善（B_K6 validation 2x）

| month | strategy return | HS300 return | excess |
| --- | ---: | ---: | ---: |
| 2025-08 | +5.36% | +10.90% | -5.54% |
| 2025-09 | -3.54% | +2.59% | -6.13% |

## BH-FDR 诚实披露

- 来源：R643B 4 点 family（conditional_state_ep_a_wmax1, conditional_state_ep_a_wmax2, conditional_state_ep_b_k4, conditional_state_ep_b_k6）。
- B_K6 p=`0.1475528358`，q=`0.2474236536`，q<=0.20：`False`。
- B_K6 在 R643B 4 点 family 中 p=0.1475528358、q=0.2474236536 > 0.20；本轮单候选确认不改变该 family 的 q。统计显著性未达 q<=0.20，本候选是 gate-passing 但统计边际，不得声称显著。

## 标准验证

- `standard_validation.gbm.status`：`not_applicable`（required=`False`）。
- `standard_validation.parameter_mc.status`：`not_applicable`（required=`False`）。
- 理由：R644 是全新预注册的单候选确认：primary 固定为 B_K6（K=6, w_max=1），无参数搜索、无 train 选参；K∈{5,6,7} 仅为稳健性披露，不参与选参或 gate，故不适用参数 MC 选择协议。

## Mirror gate 披露（static13_control 为 primary 的反向检查，仅披露）

- pass=`False`，failed=`['full_beats_conditional_state_ep_b_k6_control', 'recent_beats_conditional_state_ep_b_k6_control', 'validation_beats_conditional_state_ep_b_k6_control', 'validation_excess_noise_floor']`；不改变 primary 14 gate 结论。

## 已知限制

- R644 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在明确选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。
- 固定池直接复用 R630：当前 300 成分中按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 选出的 283 只；symbol hash 必须等于 R630 已发布值 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。
- R578 的真实 conditional 语义是逐核心因子的二元选择门控，不是对 core_score 的标量乘数：support = sum(pair votes with null state=0)/该因子 pair 数，support>=0.5 的核心因子进入等权 composite；活跃核心因子 <2 时 fallback 为全部 13 核心权重 1。
- EP 权重 w_t：primary 固定为 B_K6，n_active>=6 时 w_t=1，否则 0，fallback 期（n_active<2）w_t=0；EP rank 为 null 时分子与分母同时跳过。active 期 = (Σ_active core_rank + w_t × ep_rank)/(n_active + w_t)；EP 退出期 composite 退化为纯 13 核心门控（= R630 conditional_equal）。
- K∈{5,6,7} 三变体各 9 run 是稳健性披露（非选参、非 gate）：只披露 validation/full/recent 超额随 K 的变化；K=6 是唯一 primary 候选。
- EP 因子来自 R632B/R635：uf_ep_roe_pb custom file sha256=bc2b5cea..., definition fingerprint=sha256:93f5f75c..., direction=high/sign=+1；不重新定向或调参。
- 结构校验：B_K6 的 9 个 run 必须与 R643B 已发布 B_K6 数字逐位一致（stats/trade_count/metrics/relative_metrics）；B_K6 在 n_active<6 的日子的 score 必须与 R630 conditional_equal score 逐位一致（分数级核对）；任一不一致即 fail-closed，不发布确认结论。
- static13_control 直接采用 R630 static_equal 已发布 9 run（result sha256 76dcd7b4...），并与 R636 已验证的 static13_control 9 run 逐位交叉核对；本 runner 不重跑 static13 控制，以保持 27 run 冻结设计。
- 所有 27 个 run 都经 R578._run_window -> StrategyBacktestService.run_with_evidence + require_formal_evidence；但研究类型仍是 diagnostic_simulation，formal_evidence 不作为 project_formal 准入声明。
- Kline 数据截止 2026-11-05；所有窗口、收益和指标只使用 <=2026-11-05。行业历史来自 r526 重建 proxy，不是严格发布时点 vintage；行业上限结果对分类修订敏感。
- 3x full >=6% 是压力门禁；5x 只作成本压力披露，不作为硬否决条件。无杠杆、max_exposure<=100%。
- BH-FDR 诚实披露：B_K6 在 R643B 4 点 family（A_wmax1/A_wmax2/B_K4/B_K6）中 q=0.2474236536 > 0.20，统计显著性未达；本轮单候选确认不改变该 family 的 q。本候选是 gate-passing 但统计边际，不得声称显著。
- 结果只表示固定当前成分池上的历史诊断和负知识；没有前向 OOS、订单、纸面目标或生产启用。晋升需要前向 OOS。

## 负知识与结论

- B_K6: all 14 primary checks passed (diagnostic only)
- B_K6 9 runs matched R643B published B_K6 bit-for-bit: True
- B_K6 n_active<6 matched R630 conditional score: True
- mirror static13_control full_beats_conditional_state_ep_b_k6_control: fail; FAIL
- mirror static13_control recent_beats_conditional_state_ep_b_k6_control: fail; FAIL
- mirror static13_control validation_beats_conditional_state_ep_b_k6_control: fail; FAIL
- mirror static13_control validation_excess_noise_floor: fail; FAIL
- K=5 与 K=7 均满足 validation >= -2% 底线：机制对 K 阈值稳健（稳健性披露，非 gate、非选参）。
- BH-FDR honesty: B_K6 q=0.247424 > 0.20 in R643B 4-point family; single-candidate confirmation does not change it; statistically marginal, not significant.

- 综合结论：`diagnostic_only` / `admitted_on_fixed_current_universe_diagnostic_only`。这是固定当前成分池上的历史诊断；survivorship_bias=acknowledged、historical_pit_claim=false，不构成 active、订单、纸面目标或生产准入；晋升需要前向 OOS。

生成时间：`2026-12-08T10:20:48+08:00`
