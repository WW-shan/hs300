# R632B — 33 个从未评估因子的统计筛查

> `research_type=statistical_screen`。本报告只做 IC、相关性、覆盖率与年度符号一致性统计，
> 不构成组合收益、回撤、执行或生产结论。`active_version=null`。

## 1. 结论总览

- 结论：`admitted_for_research`
- `candidate_for_portfolio`：2 个（cf_volume_price_structure, uf_ep_roe_pb）
- `weak`：18 个（cf_fundamental_safety_cash, cf_industry_cash_quality, cf_industry_lowrisk_quality, cf_liquidity_structure, cf_medium_term_trend, cf_short_term_risk_reversal, cf_tail_risk_low, uf_cash_quality, uf_core_earnings_quality, uf_factor_agreement, uf_intraday_risk_share, uf_low_amount, uf_low_amount_20, uf_low_turnover, uf_low_vol, uf_low_vol_60, uf_merton_dd, uf_solvency_buffer）
- `reject`：13 个
- `not_computable`：0 个
- BH-FDR 通过（q<=0.20 且 train IC>0）：17 个（cf_fundamental_safety_cash, cf_industry_cash_quality, cf_industry_fund_reduction, cf_liquidity_structure, cf_medium_term_trend, cf_short_term_risk_reversal, cf_tail_risk_low, cf_volume_price_structure, uf_cash_quality, uf_ep_roe_pb, uf_low_amount, uf_low_amount_20, uf_low_turnover, uf_low_vol, uf_low_vol_60, uf_merton_dd, uf_solvency_buffer）

> `candidate_for_portfolio` 仅表示值得进入 R633 的组合验证，不是策略、交易或生产准入。

## 2. 数据与可复现绑定

- KLINE 树：`5416f9266930322deb344cd874ee3f81fe2169ff2614c3a65fa58d5500a9225b`（2166 个分区）
- v3 ext 树：`735a36af1588a5d3d190c63c6fc9cebbe44eaf31bf41ff45031226ebae17057f`（2163 个分区）
- 固定当前成分池：283 只；symbol hash `ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1`
- 池构造：fixed_current_constituents；historical_pit_claim=False；survivorship_bias=acknowledged
- 因子定义绑定：`593f26e922b93eaee7b5a22e5c7544134e23520cde3cfa2f38e6b9a01059d535`
- catalog snapshot：`sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83`
- 非交易日残留分区（丢弃）：2026-10-15
- 全市场快照（保留并按固定池归一）：2026-10-16, 2026-10-19, 2026-10-20, 2026-10-21, 2026-10-22

| 窗口 | 开始 | 结束 | 交易日数 |
| --- | --- | --- | ---: |
| full | 2022-05-05 | 2026-11-05 | 1093 |
| train | 2022-05-05 | 2024-12-31 | 649 |
| validation | 2025-01-01 | 2025-10-13 | 186 |
| recent | 2025-10-14 | 2026-11-05 | 258 |

## 3. 统计方法

- 每因子每日 Spearman rank IC（原始因子排名 vs 5 日前瞻 close-to-close 收益），横截面至少 30 只。
- Newey-West HAC t 统计量，lag=20；方向调整后的单侧 p 值用于 train 显著性。
- 方向：catalog 声明 high/low 直接固定；direction=none 的复合因子只用 train 窗口原始 IC 均值符号定向。
- 年度符号一致性：full 窗口各自然年方向调整后 IC 均值 >0 的年份占比。
- 核心相关：与 R578 13 个核心因子逐日横截面方向调整 percentile rank 相关的均值绝对值（gate 看 mean signed 的绝对值）。
- BH-FDR：对全部可计算受检因子在 train 的方向调整单侧 NW(20) p 值做 Benjamini-Hochberg 校正，q<=0.20。
- 前视：DSL 只允许向后窗口；2024-06-28 与 2025-10-13 两个截点做 prefix invariance。

## 4. 33 因子逐一处置表

| 因子 | 标签 | 类型 | 方向 | 档位 | 覆盖率 | 有效日 | 最小横截面 | train IC | train p(单侧) | validation IC | recent IC | full IC | 年度符号 | BH q | 核心最大|rank| | 核心因子 | 主要原因 |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `uf_cash_quality` | 现金质量 | custom | high | `weak` | 93.75% | 1093 | 260 | 0.0278 | 0.0017 | -0.0178 | 0.0279 | 0.0200 | 0.8000 | 0.0143 | 0.1980 | `ext_alt_hs300_fund_holding_ratio_low` | validation directional IC -0.017823 <= 0 |
| `uf_core_earnings_quality` | 核心利润占比 | custom | high | `weak` | 93.41% | 1093 | 259 | 0.0060 | 0.1344 | 0.0234 | 0.0100 | 0.0099 | 0.8000 | 0.2334 | 0.0336 | `ext_alt_hs300_holder_top10_share_chg_yoy` | train one-sided p 0.13436233 > 0.05; BH q 0.23336615 > 0.2 |
| `uf_ep_roe_pb` | E/P(ROE/PB合成) | custom | high | `candidate_for_portfolio` | 99.95% | 1093 | 280 | 0.0372 | 0.0329 | 0.0074 | 0.0474 | 0.0344 | 1.0000 | 0.0986 | 0.7096 | `ext_alt_hs300_dividend_yield` | all frozen gates passed |
| `uf_quality_value_defensive` | 质量价值防守 | custom | high | `reject` | 99.95% | 1093 | 280 | -0.0138 | 0.8281 | 0.0051 | -0.0028 | -0.0080 | 0.2000 | 0.8281 | 0.3039 | `ext_alt_hs300_idio_vol_60d_low` | train directional IC -0.013844 <= 0; train one-sided p 0.82806641 > 0.05; BH q 0.82806641 > 0.2; yearly sign consistency 0.2 < 0.75 |
| `uf_solvency_buffer` | 账面偿债缓冲/波动 | custom | high | `weak` | 99.95% | 1093 | 280 | 0.0148 | 0.0575 | -0.0191 | 0.0175 | 0.0096 | 0.6000 | 0.1330 | 0.2861 | `ext_alt_hs300_idio_vol_20d_low` | train one-sided p 0.05746938 > 0.05; validation directional IC -0.019078 <= 0; yearly sign consistency 0.6 < 0.75 |
| `uf_industry_relative_strength_change_5d` | 行业相对强弱五日变化 | custom | none | `reject` | 100.00% | 1093 | 281 | 0.0044 | 0.2843 | 0.0153 | 0.0038 | 0.0061 | 0.8000 | 0.3608 | 0.0236 | `ext_alt_hs300_cs_spread_60d` | train one-sided p 0.28426615 > 0.05; BH q 0.36079934 > 0.2 |
| `cf_fundamental_growth_quality` | 财报增长质量复合 | composite | none | `reject` | 77.51% | 1093 | 214 | 0.0071 | 0.2016 | -0.0091 | 0.0193 | 0.0072 | 0.8000 | 0.2989 | 0.2089 | `ext_alt_hs300_fund_holding_ratio_low` | train one-sided p 0.20161839 > 0.05; validation directional IC -0.009146 <= 0; BH q 0.29890894 > 0.2 |
| `cf_fundamental_safety_cash` | 财报安全现金复合 | composite | none | `weak` | 77.51% | 1093 | 214 | 0.0094 | 0.1022 | -0.0114 | 0.0047 | 0.0048 | 0.8000 | 0.1983 | 0.1028 | `ext_alt_hs300_fund_holding_ratio_low` | train one-sided p 0.10215229 > 0.05; validation directional IC -0.011445 <= 0 |
| `cf_industry_cash_quality` | 行业内强弱+质量+现金质量 | composite | none | `weak` | 93.75% | 1093 | 260 | 0.0140 | 0.0605 | 0.0098 | 0.0085 | 0.0120 | 1.0000 | 0.1330 | 0.2481 | `ext_alt_hs300_idio_vol_20d_low` | train one-sided p 0.06046423 > 0.05 |
| `cf_industry_fund_reduction` | 行业内强弱+基金减仓+现金质量 | composite | none | `reject` | 35.56% | 1093 | 98 | 0.0132 | 0.0577 | 0.0030 | 0.0082 | 0.0103 | 0.8000 | 0.1330 | 0.1358 | `ext_alt_hs300_fund_holding_ratio_low` | coverage 35.56% < 75%; train one-sided p 0.05768091 > 0.05 |
| `cf_industry_lowrisk_quality` | 行业内强弱+低波+质量价值 | composite | none | `weak` | 99.95% | 1093 | 280 | 0.0084 | 0.1852 | -0.0097 | 0.0038 | 0.0042 | 0.6000 | 0.2989 | 0.1341 | `ext_alt_hs300_vol_of_vol_60d_low` | train one-sided p 0.18518466 > 0.05; validation directional IC -0.009748 <= 0; BH q 0.29890894 > 0.2; yearly sign consistency 0.6 < 0.75 |
| `cf_liquidity_structure` | 流动性结构复合 | composite | none | `weak` | 100.00% | 1093 | 281 | 0.0532 | 0.0000 | -0.0150 | 0.0434 | 0.0393 | 0.8000 | 0.0002 | 0.4743 | `ext_alt_hs300_idio_vol_20d_low` | validation directional IC -0.014971 <= 0 |
| `cf_medium_term_trend` | 中期趋势复合 | composite | none | `weak` | 100.00% | 1093 | 281 | 0.0224 | 0.0765 | 0.0047 | -0.0078 | 0.0124 | 0.8000 | 0.1577 | 0.1840 | `ext_alt_hs300_idio_vol_20d_low` | train one-sided p 0.07645366 > 0.05 |
| `cf_price_position` | 价格位置复合 | composite | none | `reject` | 99.74% | 1093 | 272 | 0.0047 | 0.4067 | 0.0157 | -0.0147 | 0.0021 | 0.4000 | 0.4330 | 0.1807 | `ext_alt_hs300_idio_vol_20d_low` | train one-sided p 0.40674751 > 0.05; BH q 0.43298928 > 0.2; yearly sign consistency 0.4 < 0.75 |
| `cf_reversal_sentiment` | 反转情绪复合 | composite | none | `reject` | 99.97% | 1093 | 275 | 0.0067 | 0.2712 | 0.0073 | 0.0112 | 0.0078 | 0.8000 | 0.3580 | 0.1627 | `ext_alt_hs300_idio_vol_20d_low` | train one-sided p 0.27118522 > 0.05; BH q 0.35796449 > 0.2 |
| `cf_short_term_risk_reversal` | 短期风险反转复合 | composite | none | `weak` | 100.00% | 1093 | 281 | 0.0267 | 0.0266 | -0.0047 | 0.0069 | 0.0168 | 0.8000 | 0.0877 | 0.3078 | `ext_alt_hs300_idio_vol_20d_low` | validation directional IC -0.004655 <= 0 |
| `cf_tail_risk_low` | 低尾部风险复合 | composite | none | `weak` | 100.00% | 1093 | 281 | 0.0430 | 0.0145 | -0.0258 | 0.0374 | 0.0299 | 0.8000 | 0.0533 | 0.8195 | `ext_alt_hs300_idio_vol_20d_low` | validation directional IC -0.025809 <= 0 |
| `cf_trend_confirmation` | 趋势确认复合 | composite | none | `reject` | 100.00% | 1093 | 281 | 0.0110 | 0.2364 | 0.0118 | -0.0040 | 0.0076 | 0.8000 | 0.3251 | 0.0987 | `ext_alt_hs300_vol_of_vol_60d_low` | train one-sided p 0.23643139 > 0.05; BH q 0.32509316 > 0.2 |
| `cf_volume_price_structure` | 量价结构复合 | composite | none | `candidate_for_portfolio` | 99.97% | 1093 | 275 | 0.0177 | 0.0427 | 0.0081 | 0.0232 | 0.0174 | 1.0000 | 0.1175 | 0.1105 | `ext_alt_hs300_idio_vol_20d_low` | all frozen gates passed |
| `cf_weak_reversal_blend` | 弱市双情绪反转复合 | composite | none | `reject` | 99.97% | 1093 | 275 | 0.0023 | 0.3806 | 0.0253 | -0.0001 | 0.0057 | 0.4000 | 0.4274 | 0.0249 | `ext_alt_hs300_cs_spread_60d` | train one-sided p 0.38059568 > 0.05; BH q 0.42743074 > 0.2; yearly sign consistency 0.4 < 0.75 |
| `uf_close_position_reversal` | 收盘位置反转 | custom | high | `reject` | 99.97% | 1093 | 275 | 0.0020 | 0.3886 | 0.0203 | -0.0025 | 0.0041 | 0.4000 | 0.4274 | 0.0305 | `ext_alt_hs300_dividend_yield` | train one-sided p 0.3885734 > 0.05; BH q 0.42743074 > 0.2; yearly sign consistency 0.4 < 0.75 |
| `uf_factor_agreement` | 四因子一致数 | custom | high | `weak` | 100.00% | 1093 | 281 | 0.0166 | 0.1234 | -0.0243 | 0.0485 | 0.0170 | 0.6000 | 0.2262 | 0.2468 | `ext_alt_hs300_idio_vol_20d_low` | train one-sided p 0.12337641 > 0.05; validation directional IC -0.02431 <= 0; BH q 0.22619009 > 0.2; yearly sign consistency 0.6 < 0.75 |
| `uf_intraday_reversal` | 日内反转 | custom | high | `reject` | 100.00% | 1093 | 281 | 0.0037 | 0.3023 | 0.0216 | 0.0003 | 0.0060 | 0.6000 | 0.3694 | 0.0194 | `ext_alt_hs300_fund_holding_ratio_low` | train one-sided p 0.30226223 > 0.05; BH q 0.36943161 > 0.2; yearly sign consistency 0.6 < 0.75 |
| `uf_intraday_risk_share` | 日内风险占比 | custom | high | `weak` | 100.00% | 1093 | 281 | 0.0100 | 0.1982 | -0.0068 | 0.0218 | 0.0099 | 0.8000 | 0.2989 | 0.1873 | `ext_alt_hs300_vol_of_vol_60d_low` | train one-sided p 0.19824451 > 0.05; validation directional IC -0.006784 <= 0; BH q 0.29890894 > 0.2 |
| `uf_low_amount` | 低成交额(流动性折价) | custom | high | `weak` | 100.00% | 1093 | 281 | 0.0532 | 0.0000 | -0.0052 | 0.0373 | 0.0395 | 0.8000 | 0.0001 | 0.3875 | `ext_alt_hs300_idio_vol_20d_low` | validation directional IC -0.005228 <= 0 |
| `uf_low_amount_20` | 低成交额(20日均值) | custom | high | `weak` | 100.00% | 1093 | 281 | 0.0582 | 0.0000 | -0.0183 | 0.0324 | 0.0391 | 0.8000 | 0.0001 | 0.4152 | `ext_alt_hs300_idio_vol_20d_low` | validation directional IC -0.018316 <= 0 |
| `uf_low_turnover` | 低换手 | custom | high | `weak` | 100.00% | 1093 | 281 | 0.0526 | 0.0069 | -0.0387 | 0.0545 | 0.0374 | 0.8000 | 0.0285 | 0.6279 | `ext_alt_hs300_idio_vol_60d_low` | validation directional IC -0.038693 <= 0 |
| `uf_low_vol` | 低波动 | custom | high | `weak` | 100.00% | 1093 | 281 | 0.0544 | 0.0043 | -0.0328 | 0.0470 | 0.0378 | 0.8000 | 0.0208 | 0.9224 | `ext_alt_hs300_idio_vol_20d_low` | validation directional IC -0.032762 <= 0; max core |rank corr| 0.922411 > 0.85 (ext_alt_hs300_idio_vol_20d_low) |
| `uf_low_vol_60` | 低波动(60日) | custom | high | `weak` | 100.00% | 1093 | 281 | 0.0600 | 0.0044 | -0.0328 | 0.0508 | 0.0420 | 0.8000 | 0.0208 | 0.9416 | `ext_alt_hs300_idio_vol_60d_low` | validation directional IC -0.0328 <= 0; max core |rank corr| 0.94157 > 0.85 (ext_alt_hs300_idio_vol_60d_low) |
| `uf_merton_dd` | Merton结构化违约距离代理 | custom | high | `weak` | 99.95% | 1093 | 280 | 0.0261 | 0.0034 | -0.0225 | 0.0346 | 0.0197 | 0.8000 | 0.0208 | 0.5579 | `ext_alt_hs300_idio_vol_20d_low` | validation directional IC -0.022451 <= 0 |
| `uf_rev_10d` | 10日反转 | custom | high | `reject` | 100.00% | 1093 | 281 | 0.0107 | 0.2083 | 0.0041 | -0.0020 | 0.0066 | 0.8000 | 0.2989 | 0.0779 | `ext_alt_hs300_idio_vol_20d_low` | train one-sided p 0.20833047 > 0.05; BH q 0.29890894 > 0.2 |
| `uf_rev_5d` | 5日反转 | custom | high | `reject` | 100.00% | 1093 | 281 | -0.0014 | 0.5432 | 0.0176 | -0.0018 | 0.0018 | 0.6000 | 0.5602 | 0.0315 | `ext_alt_hs300_fund_holding_ratio_low` | train directional IC -0.001365 <= 0; train one-sided p 0.54324632 > 0.05; BH q 0.56022277 > 0.2; yearly sign consistency 0.6 < 0.75 |
| `uf_small_mv` | 小市值(指数内) | custom | high | `reject` | 100.00% | 1093 | 281 | 0.0059 | 0.3662 | 0.0430 | -0.0007 | 0.0107 | 0.6000 | 0.4274 | 0.2536 | `ext_alt_hs300_cs_spread_60d` | train one-sided p 0.36617388 > 0.05; BH q 0.42743074 > 0.2; yearly sign consistency 0.6 < 0.75 |

## 5. 四档明细

### 5.1 candidate_for_portfolio

- `cf_volume_price_structure`：train IC=0.0177（p=0.0427），validation IC=0.0081，q=0.1175，核心最大|rank|=0.1105（`ext_alt_hs300_idio_vol_20d_low`），年度符号=1.0000。
- `uf_ep_roe_pb`：train IC=0.0372（p=0.0329），validation IC=0.0074，q=0.0986，核心最大|rank|=0.7096（`ext_alt_hs300_dividend_yield`），年度符号=1.0000。

### 5.2 weak

- `cf_fundamental_safety_cash`：train IC=0.0094（p=0.1022），validation IC=-0.0114，q=0.1983，原因：train one-sided p 0.10215229 > 0.05；validation directional IC -0.011445 <= 0。
- `cf_industry_cash_quality`：train IC=0.0140（p=0.0605），validation IC=0.0098，q=0.1330，原因：train one-sided p 0.06046423 > 0.05。
- `cf_industry_lowrisk_quality`：train IC=0.0084（p=0.1852），validation IC=-0.0097，q=0.2989，原因：train one-sided p 0.18518466 > 0.05；validation directional IC -0.009748 <= 0；BH q 0.29890894 > 0.2；yearly sign consistency 0.6 < 0.75。
- `cf_liquidity_structure`：train IC=0.0532（p=0.0000），validation IC=-0.0150，q=0.0002，原因：validation directional IC -0.014971 <= 0。
- `cf_medium_term_trend`：train IC=0.0224（p=0.0765），validation IC=0.0047，q=0.1577，原因：train one-sided p 0.07645366 > 0.05。
- `cf_short_term_risk_reversal`：train IC=0.0267（p=0.0266），validation IC=-0.0047，q=0.0877，原因：validation directional IC -0.004655 <= 0。
- `cf_tail_risk_low`：train IC=0.0430（p=0.0145），validation IC=-0.0258，q=0.0533，原因：validation directional IC -0.025809 <= 0。
- `uf_cash_quality`：train IC=0.0278（p=0.0017），validation IC=-0.0178，q=0.0143，原因：validation directional IC -0.017823 <= 0。
- `uf_core_earnings_quality`：train IC=0.0060（p=0.1344），validation IC=0.0234，q=0.2334，原因：train one-sided p 0.13436233 > 0.05；BH q 0.23336615 > 0.2。
- `uf_factor_agreement`：train IC=0.0166（p=0.1234），validation IC=-0.0243，q=0.2262，原因：train one-sided p 0.12337641 > 0.05；validation directional IC -0.02431 <= 0；BH q 0.22619009 > 0.2；yearly sign consistency 0.6 < 0.75。
- `uf_intraday_risk_share`：train IC=0.0100（p=0.1982），validation IC=-0.0068，q=0.2989，原因：train one-sided p 0.19824451 > 0.05；validation directional IC -0.006784 <= 0；BH q 0.29890894 > 0.2。
- `uf_low_amount`：train IC=0.0532（p=0.0000），validation IC=-0.0052，q=0.0001，原因：validation directional IC -0.005228 <= 0。
- `uf_low_amount_20`：train IC=0.0582（p=0.0000），validation IC=-0.0183，q=0.0001，原因：validation directional IC -0.018316 <= 0。
- `uf_low_turnover`：train IC=0.0526（p=0.0069），validation IC=-0.0387，q=0.0285，原因：validation directional IC -0.038693 <= 0。
- `uf_low_vol`：train IC=0.0544（p=0.0043），validation IC=-0.0328，q=0.0208，原因：validation directional IC -0.032762 <= 0；max core |rank corr| 0.922411 > 0.85 (ext_alt_hs300_idio_vol_20d_low)。
- `uf_low_vol_60`：train IC=0.0600（p=0.0044），validation IC=-0.0328，q=0.0208，原因：validation directional IC -0.0328 <= 0；max core |rank corr| 0.94157 > 0.85 (ext_alt_hs300_idio_vol_60d_low)。
- `uf_merton_dd`：train IC=0.0261（p=0.0034），validation IC=-0.0225，q=0.0208，原因：validation directional IC -0.022451 <= 0。
- `uf_solvency_buffer`：train IC=0.0148（p=0.0575），validation IC=-0.0191，q=0.1330，原因：train one-sided p 0.05746938 > 0.05；validation directional IC -0.019078 <= 0；yearly sign consistency 0.6 < 0.75。

### 5.3 reject

- `cf_fundamental_growth_quality`：train one-sided p 0.20161839 > 0.05；validation directional IC -0.009146 <= 0；BH q 0.29890894 > 0.2。
- `cf_industry_fund_reduction`：coverage 35.56% < 75%；train one-sided p 0.05768091 > 0.05。
- `cf_price_position`：train one-sided p 0.40674751 > 0.05；BH q 0.43298928 > 0.2；yearly sign consistency 0.4 < 0.75。
- `cf_reversal_sentiment`：train one-sided p 0.27118522 > 0.05；BH q 0.35796449 > 0.2。
- `cf_trend_confirmation`：train one-sided p 0.23643139 > 0.05；BH q 0.32509316 > 0.2。
- `cf_weak_reversal_blend`：train one-sided p 0.38059568 > 0.05；BH q 0.42743074 > 0.2；yearly sign consistency 0.4 < 0.75。
- `uf_close_position_reversal`：train one-sided p 0.3885734 > 0.05；BH q 0.42743074 > 0.2；yearly sign consistency 0.4 < 0.75。
- `uf_industry_relative_strength_change_5d`：train one-sided p 0.28426615 > 0.05；BH q 0.36079934 > 0.2。
- `uf_intraday_reversal`：train one-sided p 0.30226223 > 0.05；BH q 0.36943161 > 0.2；yearly sign consistency 0.6 < 0.75。
- `uf_quality_value_defensive`：train directional IC -0.013844 <= 0；train one-sided p 0.82806641 > 0.05；BH q 0.82806641 > 0.2；yearly sign consistency 0.2 < 0.75。
- `uf_rev_10d`：train one-sided p 0.20833047 > 0.05；BH q 0.29890894 > 0.2。
- `uf_rev_5d`：train directional IC -0.001365 <= 0；train one-sided p 0.54324632 > 0.05；BH q 0.56022277 > 0.2；yearly sign consistency 0.6 < 0.75。
- `uf_small_mv`：train one-sided p 0.36617388 > 0.05；BH q 0.42743074 > 0.2；yearly sign consistency 0.6 < 0.75。

### 5.4 not_computable

- 无。全部 33 个因子均有注册定义、依赖可解析且可物化。

## 6. BH-FDR 通过名单与核心相关

- BH-FDR 通过：`cf_fundamental_safety_cash`, `cf_industry_cash_quality`, `cf_industry_fund_reduction`, `cf_liquidity_structure`, `cf_medium_term_trend`, `cf_short_term_risk_reversal`, `cf_tail_risk_low`, `cf_volume_price_structure`, `uf_cash_quality`, `uf_ep_roe_pb`, `uf_low_amount`, `uf_low_amount_20`, `uf_low_turnover`, `uf_low_vol`, `uf_low_vol_60`, `uf_merton_dd`, `uf_solvency_buffer`

| 因子 | 核心最大 |rank| | 对应核心因子 |
| --- | ---: | --- |
| `uf_low_vol_60` | 0.9416 | `ext_alt_hs300_idio_vol_60d_low` |
| `uf_low_vol` | 0.9224 | `ext_alt_hs300_idio_vol_20d_low` |
| `cf_tail_risk_low` | 0.8195 | `ext_alt_hs300_idio_vol_20d_low` |
| `uf_ep_roe_pb` | 0.7096 | `ext_alt_hs300_dividend_yield` |
| `uf_low_turnover` | 0.6279 | `ext_alt_hs300_idio_vol_60d_low` |
| `uf_merton_dd` | 0.5579 | `ext_alt_hs300_idio_vol_20d_low` |
| `cf_liquidity_structure` | 0.4743 | `ext_alt_hs300_idio_vol_20d_low` |
| `uf_low_amount_20` | 0.4152 | `ext_alt_hs300_idio_vol_20d_low` |
| `uf_low_amount` | 0.3875 | `ext_alt_hs300_idio_vol_20d_low` |
| `cf_short_term_risk_reversal` | 0.3078 | `ext_alt_hs300_idio_vol_20d_low` |
| `uf_quality_value_defensive` | 0.3039 | `ext_alt_hs300_idio_vol_60d_low` |
| `uf_solvency_buffer` | 0.2861 | `ext_alt_hs300_idio_vol_20d_low` |
| `uf_small_mv` | 0.2536 | `ext_alt_hs300_cs_spread_60d` |
| `cf_industry_cash_quality` | 0.2481 | `ext_alt_hs300_idio_vol_20d_low` |
| `uf_factor_agreement` | 0.2468 | `ext_alt_hs300_idio_vol_20d_low` |
| `cf_fundamental_growth_quality` | 0.2089 | `ext_alt_hs300_fund_holding_ratio_low` |
| `uf_cash_quality` | 0.1980 | `ext_alt_hs300_fund_holding_ratio_low` |
| `uf_intraday_risk_share` | 0.1873 | `ext_alt_hs300_vol_of_vol_60d_low` |
| `cf_medium_term_trend` | 0.1840 | `ext_alt_hs300_idio_vol_20d_low` |
| `cf_price_position` | 0.1807 | `ext_alt_hs300_idio_vol_20d_low` |

## 7. 前视与数据完整性

- 静态 DSL 检查：PASS
- Prefix invariance（2024-06-28 / 2025-10-13）：PASS
- 扩展字段上游审计：PASS；R580-LA2 对 109 个扩展字段的前视审计只发现 m1_m2_scissors_chg_1m 一个前向差分缺陷；R632B 的扩展依赖不包含该字段。

## 8. 负知识、限制与未尽事项

- cf_fundamental_growth_quality: reject; train_ic=0.007117, train_p=0.20161839, validation_ic=-0.009146, q=0.29890894, max_core_corr=0.208934, yearly=0.8; train one-sided p 0.20161839 > 0.05; validation directional IC -0.009146 <= 0; BH q 0.29890894 > 0.2
- cf_fundamental_safety_cash: weak; train_ic=0.009438, train_p=0.10215229, validation_ic=-0.011445, q=0.19829562, max_core_corr=0.10283, yearly=0.8; train one-sided p 0.10215229 > 0.05; validation directional IC -0.011445 <= 0
- cf_industry_cash_quality: weak; train_ic=0.013987, train_p=0.06046423, validation_ic=0.009827, q=0.13302131, max_core_corr=0.248059, yearly=1.0; train one-sided p 0.06046423 > 0.05
- cf_industry_fund_reduction: reject; train_ic=0.013162, train_p=0.05768091, validation_ic=0.003005, q=0.13302131, max_core_corr=0.135839, yearly=0.8; coverage 35.56% < 75%; train one-sided p 0.05768091 > 0.05
- cf_industry_lowrisk_quality: weak; train_ic=0.008359, train_p=0.18518466, validation_ic=-0.009748, q=0.29890894, max_core_corr=0.134106, yearly=0.6; train one-sided p 0.18518466 > 0.05; validation directional IC -0.009748 <= 0; BH q 0.29890894 > 0.2; yearly sign consistency 0.6 < 0.75
- cf_liquidity_structure: weak; train_ic=0.053221, train_p=2.24e-05, validation_ic=-0.014971, q=0.0002464, max_core_corr=0.474264, yearly=0.8; validation directional IC -0.014971 <= 0
- cf_medium_term_trend: weak; train_ic=0.022432, train_p=0.07645366, validation_ic=0.004655, q=0.15768567, max_core_corr=0.183975, yearly=0.8; train one-sided p 0.07645366 > 0.05
- cf_price_position: reject; train_ic=0.004708, train_p=0.40674751, validation_ic=0.015702, q=0.43298928, max_core_corr=0.180743, yearly=0.4; train one-sided p 0.40674751 > 0.05; BH q 0.43298928 > 0.2; yearly sign consistency 0.4 < 0.75
- cf_reversal_sentiment: reject; train_ic=0.006663, train_p=0.27118522, validation_ic=0.007268, q=0.35796449, max_core_corr=0.16269, yearly=0.8; train one-sided p 0.27118522 > 0.05; BH q 0.35796449 > 0.2
- cf_short_term_risk_reversal: weak; train_ic=0.026731, train_p=0.02657378, validation_ic=-0.004655, q=0.08769347, max_core_corr=0.307786, yearly=0.8; validation directional IC -0.004655 <= 0
- cf_tail_risk_low: weak; train_ic=0.042967, train_p=0.01454183, validation_ic=-0.025809, q=0.05332004, max_core_corr=0.819456, yearly=0.8; validation directional IC -0.025809 <= 0
- cf_trend_confirmation: reject; train_ic=0.010989, train_p=0.23643139, validation_ic=0.011845, q=0.32509316, max_core_corr=0.098673, yearly=0.8; train one-sided p 0.23643139 > 0.05; BH q 0.32509316 > 0.2
- cf_weak_reversal_blend: reject; train_ic=0.002317, train_p=0.38059568, validation_ic=0.025329, q=0.42743074, max_core_corr=0.024895, yearly=0.4; train one-sided p 0.38059568 > 0.05; BH q 0.42743074 > 0.2; yearly sign consistency 0.4 < 0.75
- uf_cash_quality: weak; train_ic=0.027838, train_p=0.00173104, validation_ic=-0.017823, q=0.01428108, max_core_corr=0.198033, yearly=0.8; validation directional IC -0.017823 <= 0
- uf_close_position_reversal: reject; train_ic=0.002048, train_p=0.3885734, validation_ic=0.020251, q=0.42743074, max_core_corr=0.030499, yearly=0.4; train one-sided p 0.3885734 > 0.05; BH q 0.42743074 > 0.2; yearly sign consistency 0.4 < 0.75
- uf_core_earnings_quality: weak; train_ic=0.006035, train_p=0.13436233, validation_ic=0.023376, q=0.23336615, max_core_corr=0.03356, yearly=0.8; train one-sided p 0.13436233 > 0.05; BH q 0.23336615 > 0.2
- uf_factor_agreement: weak; train_ic=0.016647, train_p=0.12337641, validation_ic=-0.02431, q=0.22619009, max_core_corr=0.2468, yearly=0.6; train one-sided p 0.12337641 > 0.05; validation directional IC -0.02431 <= 0; BH q 0.22619009 > 0.2; yearly sign consistency 0.6 < 0.75
- uf_industry_relative_strength_change_5d: reject; train_ic=0.004433, train_p=0.28426615, validation_ic=0.015259, q=0.36079934, max_core_corr=0.023604, yearly=0.8; train one-sided p 0.28426615 > 0.05; BH q 0.36079934 > 0.2
- uf_intraday_reversal: reject; train_ic=0.003742, train_p=0.30226223, validation_ic=0.021563, q=0.36943161, max_core_corr=0.019363, yearly=0.6; train one-sided p 0.30226223 > 0.05; BH q 0.36943161 > 0.2; yearly sign consistency 0.6 < 0.75
- uf_intraday_risk_share: weak; train_ic=0.009963, train_p=0.19824451, validation_ic=-0.006784, q=0.29890894, max_core_corr=0.187274, yearly=0.8; train one-sided p 0.19824451 > 0.05; validation directional IC -0.006784 <= 0; BH q 0.29890894 > 0.2
- uf_low_amount: weak; train_ic=0.053212, train_p=4.02e-06, validation_ic=-0.005228, q=6.633e-05, max_core_corr=0.387523, yearly=0.8; validation directional IC -0.005228 <= 0
- uf_low_amount_20: weak; train_ic=0.058239, train_p=2.85e-06, validation_ic=-0.018316, q=6.633e-05, max_core_corr=0.415179, yearly=0.8; validation directional IC -0.018316 <= 0
- uf_low_turnover: weak; train_ic=0.05256, train_p=0.00690647, validation_ic=-0.038693, q=0.02848919, max_core_corr=0.627921, yearly=0.8; validation directional IC -0.038693 <= 0
- uf_low_vol: weak; train_ic=0.054406, train_p=0.0042794, validation_ic=-0.032762, q=0.02078811, max_core_corr=0.922411, yearly=0.8; validation directional IC -0.032762 <= 0; max core |rank corr| 0.922411 > 0.85 (ext_alt_hs300_idio_vol_20d_low)
- uf_low_vol_60: weak; train_ic=0.059977, train_p=0.0044096, validation_ic=-0.0328, q=0.02078811, max_core_corr=0.94157, yearly=0.8; validation directional IC -0.0328 <= 0; max core |rank corr| 0.94157 > 0.85 (ext_alt_hs300_idio_vol_60d_low)
- uf_merton_dd: weak; train_ic=0.026061, train_p=0.00343608, validation_ic=-0.022451, q=0.02078811, max_core_corr=0.557949, yearly=0.8; validation directional IC -0.022451 <= 0
- uf_quality_value_defensive: reject; train_ic=-0.013844, train_p=0.82806641, validation_ic=0.0051, q=0.82806641, max_core_corr=0.303901, yearly=0.2; train directional IC -0.013844 <= 0; train one-sided p 0.82806641 > 0.05; BH q 0.82806641 > 0.2; yearly sign consistency 0.2 < 0.75
- uf_rev_10d: reject; train_ic=0.010732, train_p=0.20833047, validation_ic=0.004085, q=0.29890894, max_core_corr=0.07789, yearly=0.8; train one-sided p 0.20833047 > 0.05; BH q 0.29890894 > 0.2
- uf_rev_5d: reject; train_ic=-0.001365, train_p=0.54324632, validation_ic=0.017609, q=0.56022277, max_core_corr=0.031531, yearly=0.6; train directional IC -0.001365 <= 0; train one-sided p 0.54324632 > 0.05; BH q 0.56022277 > 0.2; yearly sign consistency 0.6 < 0.75
- uf_small_mv: reject; train_ic=0.005908, train_p=0.36617388, validation_ic=0.043043, q=0.42743074, max_core_corr=0.253556, yearly=0.6; train one-sided p 0.36617388 > 0.05; BH q 0.42743074 > 0.2; yearly sign consistency 0.6 < 0.75
- uf_solvency_buffer: weak; train_ic=0.014826, train_p=0.05746938, validation_ic=-0.019078, q=0.13302131, max_core_corr=0.286143, yearly=0.6; train one-sided p 0.05746938 > 0.05; validation directional IC -0.019078 <= 0; yearly sign consistency 0.6 < 0.75

- 这是 statistical_screen，仅报告 IC/相关性/覆盖率，不构成组合收益、回撤、交易或生产结论。
- 股票池是 2026-12-07 当前 300 成分中按 2022-01-05..2024-12-31 KLINE 覆盖>=95% 选出的 283 只固定池；存在明确幸存者偏差，historical_pit_claim=false。
- 财务因子使用本地快照的 financial_pit_date 保守回退（法定截止日+3 天），不是交易所首次披露原始时间戳。
- 扩展因子来自 alt_hs300_v3_2026_12_02 的历史重建表；其上游构造由 R580-LA2 审计，但 R632B 不重新生成扩展表。
- 5 日前瞻收益按 close-to-close 计算，未扣除交易成本、滑点、涨跌停或停牌约束；IC 不是可实现收益。
- Newey-West lag=20 只缓解重叠标签自相关，不消除横截面截面相关与多重检验外的模型风险。
- BH-FDR family 是本轮 33 个受检因子；不覆盖项目历史上已评估过的其他因子。
- recent 窗口仅披露，不参与方向或候选选择。
- 方向为 none 的复合因子只用 train 窗口符号定向，存在训练期方向选择偏差；validation 只做同号确认。
- 与 R578 13 核心因子的相关性使用逐日 rank 相关均值绝对值，是冗余诊断而非因果解释。
- 不生成 active_version、订单、纸面目标、杠杆或生产配置。
- GBM 与 parameter Monte Carlo 不适用：没有组合路径，也没有参数搜索。

## 9. 输出政策

- `active_version=null`；不生成订单、纸面目标或生产配置。
- 本文件与 result JSON、preregistration 均进入 ResearchLedger；组合验证属于 R633。
