# R648B — EP 阈值开关到现金质量的泛化

> `diagnostic_simulation`；固定当前成分池，非历史 PIT；survivorship bias acknowledged。纯历史截止 2026-11-05。

## 结论

- Train 2x excess Sharpe 选中：`conditional_state_ep_b_k6_w1p5`；14 gate：**True**；结论：`diagnostic_only`。
- EP K6/w_max=1.5 与 R645 9 run 逐位一致：**True**，mismatches=[]。
- cash_quality validation >= -2%：**False**；因此同机制向现金质量泛化：**False**。
- 正式 gate 只评价 train 选中变体；非选中变体的 validation 底线是泛化披露，不冒充完整 14-gate 通过。

## 两因子对照

| factor | train 2x excess | validation 2x excess | full 2x annual excess | recent 2x excess | vs static13 validation | vs R630 conditional validation | validation>=-2% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| uf_ep_roe_pb | +33.18% | +0.27% | +18.91% | +7.49% | +14.62% | +5.35% | True |
| uf_cash_quality | +29.43% | -3.27% | +17.15% | +7.54% | +11.08% | +1.80% | False |

- EP/cash_quality 方向化 rank 日截面 Pearson 均值：`0.07829534`（1093 日；min=-0.06419404，max=0.26162025）；pooled=0.07854232。

## Train 选择与 BH（2 点 family）

| factor | train excess Sharpe | train annual excess | validation annual excess | NW20 p | BH q | q<=0.20 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| ep | +1.8186 | +33.18% | +0.27% | 0.00002967 | 0.00004353 | True |
| cash_quality | +1.6299 | +29.43% | -3.27% | 0.00004353 | 0.00004353 | True |

BH 使用 train 日收益减 HS300 的 NW20 单侧正超额；不参与选择或 gate。

## 选中变体 14 gate

| # | gate | pass | actual | threshold |
| ---: | --- | --- | --- | --- |
| 1 | downside_capture_max | True | -1.4403 | < 1.0 |
| 2 | excess_sharpe_min | True | +1.2201 | >= 0.4 |
| 3 | formal_evidence_all_passed | True | true | == True |
| 4 | full_beats_static_control | True | +18.91% vs +14.93% (spread +3.98%) | spread> 0.0 |
| 5 | full_excess_annual_min | True | +18.91% | >= 0.08 |
| 6 | no_leverage_max_exposure | True | 0.9884 | <= 1.0 |
| 7 | primary_core_excess | True | true | == True |
| 8 | primary_symmetric_capture_diagnostic | True | true | == True |
| 9 | recent_beats_static_control | True | +7.49% vs +7.21% (spread +0.28%) | spread> 0.0 |
| 10 | recent_excess_annual_positive | True | +7.49% | > 0.0 |
| 11 | stress_3x_excess_annual_min | True | +18.11% | >= 0.06 |
| 12 | upside_capture_min_defensive | True | +1.5559 | > 0.0 |
| 13 | validation_beats_static_control | True | +0.27% vs -14.35% (spread +14.62%) | spread> 0.0 |
| 14 | validation_excess_noise_floor | True | +0.27% | >= -0.02 |

## Validation beta / alpha（NW20）

| factor | beta_excess | beta NW t | alpha_cum | status |
| --- | ---: | ---: | ---: | --- |
| ep | -0.5382 | -9.7296 | +7.23% | ok |
| cash_quality | -0.5484 | -9.2989 | +5.16% | ok |

## 两因子 × 窗口 × 成本（18 run）

| factor | window | cost | total return | annual return | max drawdown | excess HS300 annual | excess Sharpe | trades |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ep | full | 2x | +114.40% | +19.22% | -19.90% | +18.91% | +1.2201 | 210 |
| ep | full | 3x | +108.24% | +18.43% | -20.33% | +18.11% | +1.1788 | 210 |
| ep | full | 5x | +96.18% | +16.81% | -21.24% | +16.47% | +1.0875 | 210 |
| ep | train | 2x | +107.05% | +32.66% | -9.94% | +33.18% | +1.8186 | 126 |
| ep | train | 3x | +103.51% | +31.77% | -10.02% | +32.30% | +1.7791 | 126 |
| ep | validation | 2x | +16.95% | +23.63% | -4.89% | +0.27% | +0.0222 | 41 |
| ep | validation | 3x | +16.32% | +22.73% | -5.02% | -0.58% | -0.0478 | 41 |
| ep | recent | 2x | -1.73% | -1.69% | -15.83% | +7.49% | null | 53 |
| ep | recent | 3x | -2.45% | -2.39% | -16.13% | +6.79% | null | 53 |
| cash_quality | full | 2x | +101.14% | +17.48% | -16.21% | +17.15% | +1.1186 | 208 |
| cash_quality | full | 3x | +95.48% | +16.71% | -16.44% | +16.37% | +1.0680 | 208 |
| cash_quality | full | 5x | +84.33% | +15.14% | -17.01% | +14.78% | +0.9765 | 208 |
| cash_quality | train | 2x | +92.25% | +28.89% | -9.97% | +29.43% | +1.6299 | 123 |
| cash_quality | train | 3x | +88.93% | +28.02% | -10.08% | +28.56% | +1.5903 | 123 |
| cash_quality | validation | 2x | +14.34% | +19.90% | -4.88% | -3.27% | -0.2742 | 41 |
| cash_quality | validation | 3x | +13.73% | +19.04% | -5.02% | -4.09% | -0.3437 | 41 |
| cash_quality | recent | 2x | -1.68% | -1.64% | -14.89% | +7.54% | null | 53 |
| cash_quality | recent | 3x | -2.38% | -2.32% | -15.22% | +6.86% | null | 53 |

## R632B 冻结因子属性

| factor | train IC | train one-sided p | validation IC | orientation | definition fingerprint |
| --- | ---: | ---: | ---: | --- | --- |
| uf_ep_roe_pb | 0.037163 | 0.03285672 | 0.007378 | +1 (declared_high) | `sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e` |
| uf_cash_quality | 0.027838 | 0.00173104 | -0.017823 | +1 (declared_high) | `sha256:4c5ee6321450bddc1f797d483d730184bb483cd20831c5e2602e9b31f4795a5f` |

## 标准验证

- parameter_mc required=True，grid_size=2，真调 `select_standard_parameter`；diagnostic selected：`{'parameter': 'conditional_state_ep_b_k6_w1p5', 'params': {'variant': 'conditional_state_ep_b_k6_w1p5', 'scheme': 'B', 'K': 6, 'w_max': 1.5, 'contraction_w': 0.0}, 'train': {'label': 'r648b_conditional_state_ep_b_k6_w1p5_train_2x', 'window': 'train', 'cost': '2x', 'start': '2022-05-05', 'end': '2024-12-31', 'stats': {'total_return': 1.0705, 'annual_return': 0.3266, 'max_drawdown': -0.0994, 'sharpe': 1.79, 'sortino': 2.98, 'win_rate': 0.6429, 'profit_factor': 2.26, 'n_trades': 126.0, 'avg_exposure': 0.9809, 'worst': -0.1241}, 'trade_count': 126, 'metrics': {'excess_hs300_annual': 0.33181188, 'excess_equal_weight_annual': 0.20779237, 'excess_sharpe': 1.81856479, 'downside_capture': -2.46038065, 'upside_capture': 3.2803338, 'strategy_vol_proxy': 0.1824581, 'returns_observations': 648, 'comparison': {'strategy_return': 1.0705, 'hs300_return': -0.01877682, 'equal_weight_hs300_return': 0.44556012, 'excess_hs300': 1.08927682, 'excess_equal_weight': 0.62493988, 'rolling_252d': {'window': 252, 'strategy': {'n': 396, 'p05': 0.16703339, 'p50': 0.27535932, 'p95': 0.46787122, 'mean': 0.28809698, 'positive_ratio': 1.0}, 'excess_hs300': {'n': 396, 'p05': 0.299691, 'p50': 0.35101902, 'p95': 0.46919126, 'mean': 0.3593813, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2022', 'strategy_return': 0.15386136, 'hs300_return': -0.0345558, 'excess_hs300': 0.18841716}, {'year': '2023', 'strategy_return': 0.2111072, 'hs300_return': -0.11378245, 'excess_hs300': 0.32488965}, {'year': '2024', 'strategy_return': 0.48166204, 'hs300_return': 0.14683324, 'excess_hs300': 0.3348288}], 'curve_sha256': '8cbe69a040af04a01a6336ce42d183b15b5602db5d2aaaa7a99e0515501b9342', 'returns_observations': 648}}}, 'validation': {'label': 'r648b_conditional_state_ep_b_k6_w1p5_validation_2x', 'window': 'validation', 'cost': '2x', 'start': '2025-01-01', 'end': '2025-10-13', 'stats': {'total_return': 0.1695, 'annual_return': 0.2363, 'max_drawdown': -0.0489, 'sharpe': 1.92, 'sortino': 2.82, 'win_rate': 0.6829, 'profit_factor': 2.38, 'n_trades': 41.0, 'avg_exposure': 0.9739, 'worst': -0.0823}, 'trade_count': 41, 'metrics': {'excess_hs300_annual': 0.00273556, 'excess_equal_weight_annual': -0.13978727, 'excess_sharpe': 0.02222716, 'downside_capture': None, 'upside_capture': 0.95950268, 'strategy_vol_proxy': 0.12307292, 'returns_observations': 185, 'comparison': {'strategy_return': 0.1695, 'hs300_return': 0.16749248, 'equal_weight_hs300_return': 0.2741509, 'excess_hs300': 0.00200752, 'excess_equal_weight': -0.1046509, 'rolling_252d': {'window': 252, 'count': 0}, 'yearly': [{'year': '2025', 'strategy_return': 0.16947834, 'hs300_return': 0.17663144, 'excess_hs300': -0.0071531}], 'curve_sha256': 'a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df', 'returns_observations': 185}}}, 'recent': {'2x': {'label': 'r648b_conditional_state_ep_b_k6_w1p5_recent_2x', 'window': 'recent', 'cost': '2x', 'start': '2025-10-14', 'end': '2026-11-05', 'stats': {'total_return': -0.0173, 'annual_return': -0.0169, 'max_drawdown': -0.1583, 'sharpe': -0.08, 'sortino': -0.12, 'win_rate': 0.4528, 'profit_factor': 1.14, 'n_trades': 53.0, 'avg_exposure': 0.9779, 'worst': -0.1313}, 'trade_count': 53, 'metrics': {'excess_hs300_annual': 0.07493326, 'excess_equal_weight_annual': -0.0024901, 'excess_sharpe': None, 'downside_capture': -0.14409851, 'upside_capture': -0.18585949, 'strategy_vol_proxy': None, 'returns_observations': 257, 'comparison': {'strategy_return': -0.0173, 'hs300_return': -0.0937755, 'equal_weight_hs300_return': -0.01476056, 'excess_hs300': 0.0764755, 'excess_equal_weight': -0.00253944, 'rolling_252d': {'window': 252, 'strategy': {'n': 5, 'p05': -0.02054076, 'p50': -0.01318367, 'p95': -0.00804924, 'mean': -0.01380366, 'positive_ratio': 0.0}, 'excess_hs300': {'n': 5, 'p05': 0.08707764, 'p50': 0.10462452, 'p95': 0.11684522, 'mean': 0.10230305, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2025', 'strategy_return': -0.03282863, 'hs300_return': 0.17663144, 'excess_hs300': -0.20946007}, {'year': '2026', 'strategy_return': 0.01607603, 'hs300_return': -0.11156278, 'excess_hs300': 0.12763881}], 'curve_sha256': '9ad44a7e811fed886d119fe0bbeca561b470bee94ce86340449e11753af780e0', 'returns_observations': 257}}}, '3x': {'label': 'r648b_conditional_state_ep_b_k6_w1p5_recent_3x', 'window': 'recent', 'cost': '3x', 'start': '2025-10-14', 'end': '2026-11-05', 'stats': {'total_return': -0.0245, 'annual_return': -0.0239, 'max_drawdown': -0.1613, 'sharpe': -0.15, 'sortino': -0.21, 'win_rate': 0.4528, 'profit_factor': 1.09, 'n_trades': 53.0, 'avg_exposure': 0.9773, 'worst': -0.1325}, 'trade_count': 53, 'metrics': {'excess_hs300_annual': 0.06788299, 'excess_equal_weight_annual': -0.00955086, 'excess_sharpe': None, 'downside_capture': -0.0825372, 'upside_capture': -0.18893579, 'strategy_vol_proxy': None, 'returns_observations': 257, 'comparison': {'strategy_return': -0.0245, 'hs300_return': -0.0937755, 'equal_weight_hs300_return': -0.01476056, 'excess_hs300': 0.0692755, 'excess_equal_weight': -0.00973944, 'rolling_252d': {'window': 252, 'strategy': {'n': 5, 'p05': -0.02606239, 'p50': -0.01974078, 'p95': -0.01371018, 'mean': -0.0196294, 'positive_ratio': 0.0}, 'excess_hs300': {'n': 5, 'p05': 0.08104251, 'p50': 0.09902451, 'p95': 0.1112999, 'mean': 0.0964773, 'positive_ratio': 1.0}}, 'yearly': [{'year': '2025', 'strategy_return': -0.033372, 'hs300_return': 0.17663144, 'excess_hs300': -0.21000344}, {'year': '2026', 'strategy_return': 0.00920808, 'hs300_return': -0.11156278, 'excess_hs300': 0.12077086}], 'curve_sha256': '5c71c77cf6a963cea62f75a992ee7e35e5bbb94060cca366aade72d5f3b533a4', 'returns_observations': 257}}}}, 'eligible': True}`。
- GBM required=False：R648B 是固定当前成分池上的纯历史 diagnostic_simulation 两因子机制泛化；不产生新策略声明或 GBM 压力结论。
- moving-block bootstrap block=20、paths=2000；5x 仅成本压力披露。

## 已发布对照

| row | full annual excess | validation annual excess | recent excess | excess Sharpe |
| --- | ---: | ---: | ---: | ---: |
| R630 static13 | +14.93% | -14.35% | +7.21% | +1.0547 |
| R630 conditional_equal | +14.87% | -5.07% | +6.91% | +1.0257 |
| R645 EP K6/w1.5 | +18.91% | +0.27% | +7.49% | +1.2201 |
| R648B ep | +18.91% | +0.27% | +7.49% | +1.2201 |
| R648B cash_quality | +17.15% | -3.27% | +7.54% | +1.1186 |

## 已知限制

- R648B 是 diagnostic_simulation：fixed_current_constituents、historical_pit_claim=false；当前成分回溯存在幸存者/选池前视偏差，不可声称历史 PIT alpha 或升级 active。
- 283 只固定池与 R630 完全一致；四窗口、entry70/exit40/rank20/p10/cap3/h60/stop-0.12/equal/open_t+1/无杠杆及成本梯度均冻结。
- 只比较 EP 与 uf_cash_quality；二者 K=6、w_max=1.5、收缩期 0、fallback 0。R645 的 K×w_max 网格与 contraction0.1 不在本轮，不得混入 train 选择或 BH family。
- 两因子均由 R632B build_work_panel 同一物化管线生成；R632B 冻结 orientation_sign=+1、definition fingerprint 与 custom file hash 在收益运行前绑定。R632B cash_quality validation IC 为负的历史事实不影响本轮固定的 +1 方向。
- EP 变体 9 run 必须与 R645 已发布 K6/w_max=1.5 的 stats、trade_count、metrics、relative metrics 完全一致；n_active<6 分数与 R630 conditional_equal 相同，否则 fail-closed。
- static13_control 直接复用 R630 static_equal 9 run，并与 R636 交叉校验；不重跑控制。
- 18 run 全部经 R578._run_window -> StrategyBacktestService.run_with_evidence；formal evidence 只作执行证据，不把 diagnostic_simulation 升格为 project_formal。
- train 2x excess Sharpe 唯一主选择器；validation 只确认，recent/full 只披露。14 gate 阈值逐字沿用 R578/R630，任一失败即 rejected。
- BH-FDR 跨 2 点，使用 train 日收益相对 HS300 的 NW20 单侧正超额；仅披露、不选参、不放宽门禁。
- 数据截止 2026-11-05；不采集、不同步、不联网、不定时。行业历史为 R526 proxy，结论对行业分类修订敏感。
- full 3x >=6% 是压力门禁，5x 只披露。没有前向 OOS、订单、纸面目标或生产启用。

## 负知识与结论

- selected conditional_state_ep_b_k6_w1p5: all 14 primary checks passed (diagnostic only)
- EP K6/w_max=1.5 matched R645 9 runs bit-for-bit: True
- EP n_active<6 matched R630 conditional score: True
- cash_quality validation >= -2%: False
- same-mechanism generalization supported: False
- selected BH-FDR q=0.0000435251; q<=0.20=True

- 本轮不生成订单、不启用生产；任何通过均仅 diagnostic，晋升需要前向 OOS。

生成时间：`2026-12-08T12:39:49+08:00`
