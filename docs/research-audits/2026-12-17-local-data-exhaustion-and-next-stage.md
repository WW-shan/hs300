# 本地历史数据穷尽审计与下一阶段路线（2026-12-17）

## 结论

在当前约束下（固定 R630 283 只、历史截止 2026-11-05、只做本地历史研究、不联网、不采集新数据、不做定时任务），可执行的独立新因子方向已基本穷尽。当前最高收益/最高 Calmar 研究候选仍为 R775（full 2x **23.01% / −14.34% / Sharpe 1.46 / Calmar 1.60**），但 validation 绝对超额仍为负、未确认；唯一当前对照仍为 R714 `static13_cq`（19.11% / −15.59% / Calmar 1.23）；全部 `active_version=null`，不生成订单、不激活组合。

## 今天新增的正式证据

| 轮次 | 结论 | 台账 |
|---|---|---|
| R777 | R775 2025 年相对 HS300 −1.55pp，主要集中在 Q3（−9.39pp）；平均仓位利用率 98.46%，行业 HHI 0.193，主因是成长/行业领涨参与不足而非现金拖累；2025 交易路径 45/42 笔广泛替换，Top5 盈利/亏损各占约 60%。 | #469 |
| R778 | `ma60_bias` 低向 raw 0.05 训练 −1.4697pp/−4.7547%，未入选；full 16.74%/−14.77% 弱于对照；按预注册关闭 ma60/macd/ema60/momentum 中周期反转同族。 | #470 |
| R779B | R80 真实定期报告首发日 E2a 公告异常反应 20 日延续：事件覆盖 99.90%、≥30 只事件日 39.43%，训练 −1.3267pp/−5.2769%，未入选；full 18.72%/−16.33% 弱于对照；按预注册关闭 E2a/E2b 事件轴。R779/R779A 因预注册 diagnostics 的 1e-16 级浮点漂移 fail-closed，未产生 backtest/run_id/ledger。 | #471 |

## 只读尽调排除的方向

以下均未产生正式收益轮次；原因已记录，不重复测试：

1. `ext_alt_hs300_net_financing_4q_low`：R661A `state_candidate`、future_data_status unknown；R575 6/10、R564B/R218 负知识；R756 同族防御型画像；不推荐。
2. SG&A 族与 `analyst_rating_change_20d`：R221/R222/R225/R228、R237/R239/R241、R678 已正式负知识；不重复。
3. `intangible_ratio_low`、`goodwill_ratio_low`、`rd_intensity`：R86/R575/R661A 负知识或 state_candidate；R&D 与核心相关 −0.405，研发强度与 PIT unknown。
4. `mainline_strength`/`mainline_top1_flag`/`mainline_leader_flag`：`member` 39% 损坏、asof 无到期，top1 全期仅 2 个横截面、211/283 常驻；99.6% 为陈旧值，不是当日主线。
5. `inventory_turnover_ttm`：与现金质量残差 ρ≈0.35，R584 已拒；`fund_count_chg_qoq_low` 方向在 train/validation 翻转。
6. `gross_profitability_ttm`：非金融覆盖 99.9%，但 R244 同公式已测，发现/验证 IC 均负、full 收益大幅劣于对照；Piotroski 9 项缺流动资产/负债与股本发行，7 项代理 R247 已失败。
7. `operating_profitability_ttm`：按 `financial_pit_date` 法定截止日+3 天可做到 283/283、首日 2022-05-05，但与 `roa_ttm` 日度秩相关 **0.977**；ROA 已在 R572 negative knowledge，5 日 IC −0.0105（t −2.44），对 ROA 残差后仍 −0.0097（t −2.32），不建 R780。
8. 业绩预告同季修正：r63 在 283 池 2022+ 每个 symbol/period/指标 **没有多次公告**（multi announcements=0），F1 不可算；r63×r64 同季配对仅 283 个股票-期、119 只、集中在年报，F2 覆盖不足。已有 `forecast_surprise_60d`/`express_surprise_60d` 只是预期差水平，不是修正轴。
9. `block_trade_ratio_20d_low`：train 非零行约 23%、有效变化日 321，R564B 已拒，事件稀疏；不作为覆盖完整候选。
10. 其他本地数据：r321 EPS 修订仅 10 只；r67 北向 2024-08 后退役；r72 新闻仅约 12 只/4 天；r614 分钟仅 4 天；r617 收盘报价仅 1 天；r59 解禁缺真实公告时点；r91 合同中标稀疏；r88 股权激励不可用；r82/r83 仅覆盖 2017–2020，无 2021 季，不能补 R764 的 2021 TTM 缺口。

## 为什么不能继续用现有数据“找赢家”

- 继续做同轴 0.05→0.10、60/40 权重、20→60 日携带、不同止损/持有期、raw↔residual、行业中性变体，都会在同一历史样本上增加多重尝试，属于规范禁止的参数网格。
- 继续把已失败轴的兄弟因子改名重测（macd/ema60/momentum、analyst rating、intangible/rd、mainline、gross profitability、PEAD）不会增加独立信息，只会消耗证据预算。
- 现有核心 13 + 现金质量残差 + R711 风险互补已经把本地可解释信息压缩到较高程度；R775 的剩余短板是 2025Q3 成长/行业领涨参与不足，但没有本地可用的、PIT 可解释的独立领涨因子能通过查重。
- 高收益偏好不等于可以跳过可证伪性和历史查重；单窗亏损不是淘汰理由，但同轴重复和已知负知识不能靠提高权重变成新证据。

## 下一阶段可执行的前置条件

只有满足以下任一项，才重新开正式预注册：

1. **新的本地 point-in-time 数据 vintage**：真实首次公告时间戳的业绩预告修订历史、完整分钟/逐笔数据、可审计的事件公告时间、或覆盖 2021 年及以前的真实财务快照。
2. **新的独立经济机制**：与核心 13、R711、K6/K7、R775 不重合，且能用本地历史数据构造、有足够覆盖和明确 PIT；不接受仅换窗口/权重/方向的变体。
3. **对 R775 的外部验证**：在真正未使用的样本外数据或未来纸面跟踪中确认；当前 validation 仍未确认，不能把 full 23.01% 当作可交易结论。

在上述条件出现前，研究台保持：R714 唯一对照、R775 最高收益/最高 Calmar 候选、R768 最低回撤风险互补、R769/R767/R765 前沿参照；全部 `active_version=null`，无订单、无纸面目标、无定时任务、无联网采集。

## R780–R786 穷尽复核结果（2026-12-17 续）

按“独立轴代表 + 轴去重”原则，对 R661A 剩余候选中 5 个独立轴代表完成正式 0.05 测试；另 3 个技术兄弟轴因与代表相关 0.59–0.88 未重复测试；R785 组合因共享引擎 CONTROL_VARIANT 绑定失败，未形成组合结论。

| 轮次 | 因子/方向 | 训练增量 | 训练结果 | validation/full | 处置 |
|---|---|---|---|---|---|
| R780A | `roe_latest` low | +0.3804pp / +1.5101% | 入选 | validation −21.41% vs −15.26%；full 17.65%/−15.20% | ROE/价值同轴关闭 |
| R781 | `revenue_yoy_latest` low | −2.9794pp / −9.6203% | 未入选 | full 17.85%/−13.35% | 营收增长水平轴关闭 |
| R782 | `net_income_yoy_latest` low | −2.8951pp / −9.2493% | 未入选 | full 17.06%/−15.23% | 净利润增长水平轴关闭 |
| R783 | `intraday_ret_20d` low | −1.4741pp / −3.8584% | 未入选 | full 16.17%/−14.38% | 日内/短周期价格行为簇关闭 |
| R784 | `log_float_mv` low | +0.6523pp / +1.6302% | 入选 | validation 与对照相同；full 19.18%/−15.68%、Calmar 1.224 vs 1.226 | 规模轴 `no_risk_compensation` 关闭 |
| R785/R785A | R775 + size 0.05 | 未形成结果 | 编排失败 | 无结果/无台账 | 不再第三次重跑；规模组合关闭 |
| R786 | `operating_margin_ttm` low | +1.7223pp / +6.1835% | 入选 | validation −18.74% vs −15.26%；full 16.49%/−14.75% | 利润率水平同族关闭 |

**剩余候选处置**：`macd_dea_pct`/`momentum_20d`/`up_days_20d`/`obv_trend_20d`/`rsi_14`/`rsi_24`/`kdj_*` 归入已关闭的短周期价格行为轴；`amount_mean_20d`/`uf_r550_amount_120`/`log_amount` 归入 R682 low_amount 轴；`cf_r550_cash_quality`/`cf_r550_cash_safety`/`uf_r550_cash_safety_rank`/`fcf_proxy_to_revenue_ttm`/`ocf_to_revenue_ttm`/`ocf_margin_4q`/`cash_flow_stability` 归入现金质量核心轴；`uf_r550_fund_holding_n005`/fund_count/fund_holding 归入基金拥挤核心轴；`inventory_*`/`receivable_*` 归入 R584/R697 营运资本轴；`net_debt_to_equity_improvement_yoy` 归入 R681 负知识；`distance_to_high_60d` 归入 R686；`price_delay_60d` 归入 R664；`pb_latest`/`uf_ep_roe_pb` 归入价值/ROE 复合；`atr_14`/`boll_width`/`downside_vol_20d`/`turnover_rate` 归入低波/流动性核心或已测风险轴；`gross_margin_latest`/`net_margin_latest` 与 R786 同族关闭。其余低 |t|、低覆盖或事件稀疏候选不再逐个机械测试。

因此，在当前本地历史数据约束下，**可执行的独立轴正式测试已全部完成或明确关闭**；没有剩余“覆盖足够、PIT 可解释、与核心/已测轴不重合、且统计强度足以值得 24 条正式路径”的候选。下一步仍需新的本地 PIT vintage 或新经济机制，重启条件见本文开头。

## 剩余候逐项处置（R661A 45 个候选）

| 因子 | |t| | 覆盖 | 最终处置 |
|---|---:|---:|---|
| `inventory_turnover_improvement_yoy` | 2.96 | 0.63 | 营运资本轴关闭（R584/R697） |
| `log_amount` | 2.88 | 1.00 | R682 low_amount轴关闭 |
| `cf_r550_cash_quality` | 2.83 | 0.94 | 现金质量核心轴/已测组件 |
| `amount_mean_20d` | 2.76 | 1.00 | R682 low_amount轴关闭 |
| `vol_price_corr_20d` | 2.76 | 1.00 | 短周期风险/量价轴关闭（R676/R778/R783） |
| `ocf_ni` | 2.46 | 0.94 | 现金质量核心轴/已测组件 |
| `accrual` | 2.41 | 1.00 | 现金质量核心轴/已测组件 |
| `uf_r550_fund_holding_n005` | 2.33 | 1.00 | 基金持仓拥挤核心轴/已测 |
| `cf_r550_cash_safety` | 2.31 | 0.94 | 现金质量核心轴/已测组件 |
| `uf_r550_amount_120` | 2.29 | 1.00 | R682 low_amount轴关闭 |
| `net_debt_to_equity_improvement_yoy` | 2.28 | 0.93 | R681负知识 |
| `atr_14` | 1.93 | 1.00 | 短周期风险/量价轴关闭（R676/R778/R783） |
| `roe_latest` | 1.93 | 1.00 | R780A（训练入选、validation/full失败） |
| `inventory_growth_minus_cogs_growth` | 1.89 | 0.63 | 营运资本轴关闭（R584/R697） |
| `uf_r550_cash_safety_rank` | 1.88 | 0.94 | 现金质量核心轴/已测组件 |
| `log_float_mv` | 1.82 | 1.00 | R784（训练入选、validation相同、full无补偿） |
| `revenue_yoy_latest` | 1.66 | 1.00 | R781（训练未入选） |
| `ext_alt_hs300_cash_flow_stability_4q_low` | 1.63 | 1.00 | 现金质量核心轴/已测组件 |
| `macd_dea_pct` | 1.57 | 1.00 | 短周期风险/量价轴关闭（R676/R778/R783） |
| `momentum_20d` | 1.55 | 1.00 | R778 momentum/技术反转关闭 |
| `fcf_proxy_to_revenue_ttm` | 1.51 | 1.00 | 现金质量核心轴/已测组件 |
| `distance_to_high_60d` | 1.45 | 1.00 | R686负知识 |
| `ext_alt_hs300_price_delay_60d` | 1.41 | 1.00 | 低统计强度或已测同轴，未单独测试 |
| `cf_r550_stable7` | 1.32 | 1.00 | corr 0.698 重复组合，关闭 |
| `pb_latest` | 1.27 | 1.00 | 价值/ROE复合/核心邻近 |
| `intraday_ret_20d` | 1.23 | 1.00 | R783（训练未入选；技术簇代表） |
| `net_income_yoy_latest` | 1.15 | 1.00 | R782（训练未入选） |
| `operating_margin_ttm` | 1.09 | 1.00 | R786（训练入选、validation/full失败） |
| `obv_trend_20d` | 1.07 | 1.00 | 短周期风险/量价轴关闭（R676/R778/R783） |
| `up_days_20d` | 1.05 | 1.00 | 与 intraday_ret 同轴/技术簇关闭（R783） |
| `rsi_14` | 1.03 | 1.00 | 与 intraday_ret 同轴/技术簇关闭（R783） |
| `rsi_24` | 1.02 | 1.00 | 短周期风险/量价轴关闭（R676/R778/R783） |
| `ocf_to_revenue_ttm` | 1.02 | 1.00 | 现金质量核心轴/已测组件 |
| `ext_alt_hs300_ocf_margin_4q` | 0.99 | 1.00 | 现金质量核心轴/已测组件 |
| `boll_width` | 0.96 | 1.00 | 低波/流动性核心邻近，已测/关闭 |
| `kdj_d` | 0.96 | 1.00 | 短周期风险/量价轴关闭（R676/R778/R783） |
| `ext_alt_hs300_management_expense_ratio_4q_low` | 0.96 | 0.98 | SGA族关闭（R221–R228） |
| `management_expense_ratio_ttm_low` | 0.96 | 0.98 | SGA族关闭（R221–R228） |
| `kdj_kd_diff` | 0.93 | 1.00 | 与 intraday_ret 同轴/技术簇关闭（R783） |
| `downside_vol_20d` | 0.91 | 1.00 | 低波/流动性核心邻近，已测/关闭 |
| `turnover_rate` | 0.85 | 1.00 | 低波/流动性核心邻近，已测/关闭 |
| `receivable_turnover_improvement_yoy` | 0.81 | 0.69 | 营运资本轴关闭（R584/R697） |
| `cash_buffer_improvement_yoy` | 0.80 | 0.93 | 现金质量核心轴/已测组件 |
| `rsi_14_delta_5d` | 0.78 | 1.00 | 与 intraday_ret 同轴/技术簇关闭（R783） |
| `boll_position` | 0.72 | 1.00 | 与 intraday_ret 同轴/技术簇关闭（R783） |

## R787–R788 最终收束

- R787 非金融资产周转率 TTM 高向 raw 0.05：训练 −2.6906pp/−8.5606% 未入选，但 full 2x **18.90%/−11.94%/Calmar 1.58** vs R714 **19.11%/−15.59%/1.23**。仅少 0.21pp 收益、改善 3.65pp 回撤，保留为 **risk_complement_only**；与 R768（19.58%/−12.51%/Calmar 1.57）相比收益略低、回撤略浅，是替代风险互补线索，不激活。
- R788 R775+资产周转率 0.05 组合：预注册后完成 24 条路径，但在共享引擎 `CONTROL_VARIANT` 绑定处失败，未形成结果/台账；与 R785/R785A 同一编排问题，不再重跑，也不写成组合收益结论。
- 至此，R661A 剩余 45 个候选已逐项归入：正式测试（R780A–R787）、已关闭轴、已测组件、统计强度不足或编排失败。不同经济机制中，**没有剩余同时满足覆盖、PIT、独立性和统计强度的正式候选**。
- 当前结论不变：R714 唯一对照；R775 23.01%/−14.34%/Calmar 1.60 为最高收益/最高 Calmar 研究候选但 validation 未确认；R768 为收益型风险互补；R787 为更低回撤替代风险互补；全部 `active_version=null`。
- 后续只有新的本地 PIT 数据 vintage、新的独立经济机制，或共享引擎显式对照接口修复后，才重新开正式预注册；在此之前不继续同轴权重/方向/窗口/执行参数网格。
