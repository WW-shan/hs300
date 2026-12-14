# 阶段 02　按已可见的最新报告期对齐财务因子

固定 R630 的 283 股、2022-05-05 至 2026-11-05 的 1,093 个交易日。修复前 15 项共 755,016 个因子格不同，其中 44,312 个缺值状态不同。去重涉及 282 股、422 日、111,480 个股票日。修复后全部 30 项跨路径差异为零。未计算 IC 或组合收益。

## 方法与结果

从 1f380aee 读取原 [fundamentals.py](../../backend/app/backtest/fundamentals.py)，用 load_fundamental_snapshot 过滤到 R630 结果 metrics.universe.selected_symbols。快照 6,508 行，股票和报告期唯一，按默认 write_csv 序列化的 SHA256 为 2cd4ba42b348c5cf37e268dd1a720e7ffdf780399aef724eacbafd0fec3ba58e。只改变选期逻辑，TTM 留待阶段 03。对 kline_index_daily 日期与股票的笛卡尔积，逐股逐日筛出因子公告日严格早于交易日的记录，取报告期最大的一条，直接读取其值，保留空值。独立参考不调用共享选期函数。价格类另用原始收盘价除正 BPS、基本 EPS 除正原价。

每项分母 309,319。按 float32 和 np.isclose(rtol=1e-6, atol=1e-8, equal_nan=True) 比较。前两列差异是面板对矩阵，末两列是同一路径修复前对修复后。以下使用原序快照。修复后两路缺失位置完全相同。

| 字段 | 旧差异 | 新差异 | 旧面板缺失 | 旧矩阵缺失 | 新缺失 | 面板变化 | 矩阵变化 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| pb_latest | 0 | 0 | 470 | 470 | 470 | 0 | 0 |
| ep_latest | 0 | 0 | 432 | 432 | 432 | 0 | 0 |
| roe_latest | 0 | 0 | 157 | 157 | 157 | 0 | 0 |
| gross_margin_latest | 0 | 0 | 50,278 | 50,278 | 50,278 | 0 | 0 |
| net_margin_latest | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| revenue_yoy_latest | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| net_income_yoy_latest | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| debt_ratio_latest | 111,480 | 0 | 0 | 0 | 0 | 111,480 | 0 |
| ocf_ni | 0 | 0 | 19,342 | 19,342 | 19,342 | 0 | 0 |
| accrual | 22,168 | 0 | 0 | 0 | 0 | 22,168 | 0 |
| roa_ttm | 22,168 | 0 | 0 | 0 | 0 | 22,168 | 0 |
| operating_margin_ttm | 0 | 0 | 118 | 118 | 118 | 0 | 0 |
| ocf_debt | 22,168 | 0 | 0 | 0 | 0 | 22,168 | 0 |
| core_earnings_ratio | 0 | 0 | 20,391 | 20,391 | 20,391 | 0 | 0 |
| inventory_turnover_ttm | 17,917 | 0 | 57,412 | 57,412 | 57,412 | 17,917 | 0 |
| receivable_turnover_ttm | 19,828 | 0 | 33,286 | 33,286 | 33,286 | 19,828 | 0 |
| inventory_turnover_improvement_yoy | 17,917 | 0 | 113,590 | 113,590 | 113,590 | 17,917 | 0 |
| receivable_turnover_improvement_yoy | 19,751 | 0 | 95,002 | 95,002 | 95,002 | 19,751 | 0 |
| receivable_growth_minus_revenue_growth | 19,828 | 0 | 94,264 | 94,264 | 94,264 | 19,828 | 0 |
| inventory_growth_minus_cogs_growth | 17,917 | 0 | 113,287 | 113,287 | 113,287 | 17,917 | 0 |
| sales_expense_ratio_ttm_low | 0 | 0 | 57,041 | 57,041 | 57,041 | 0 | 0 |
| management_expense_ratio_ttm_low | 0 | 0 | 5,465 | 5,465 | 5,465 | 0 | 0 |
| ocf_to_revenue_ttm | 0 | 0 | 118 | 118 | 118 | 0 | 0 |
| fcf_proxy_to_revenue_ttm | 0 | 0 | 118 | 118 | 118 | 0 | 0 |
| cash_to_assets_latest | 111,480 | 0 | 0 | 0 | 0 | 111,480 | 0 |
| cash_to_liabilities_latest | 111,480 | 0 | 0 | 0 | 0 | 111,480 | 0 |
| payables_to_cogs_ttm | 18,476 | 0 | 50,527 | 50,527 | 50,527 | 18,476 | 0 |
| net_margin_stability_8q_low | 0 | 0 | 69,738 | 69,738 | 69,738 | 0 | 0 |
| cash_buffer_improvement_yoy | 111,261 | 0 | 22,417 | 219 | 219 | 111,261 | 0 |
| net_debt_to_equity_improvement_yoy | 111,177 | 0 | 22,732 | 618 | 618 | 111,177 | 0 |

原序下旧矩阵的 28 项非价格因子与独立参考一致。Polars sample(fraction=1, shuffle=True, seed=714) 后旧矩阵 28 项合计 7,137,410 格偏离参考。修复后两种顺序下这 28 项与参考逐格一致。000001.SZ 在 2026-05-06 的应计从旧面板 −0.046107877 统一为 −0.02447049。

kline_daily.close 和 kline_daily_enriched.raw_close 完全一致，309,005 个有效原价，314 个缺价。PB 另有 157 个非正 BPS，其中 1 个与缺价重合。EP 另有 118 个 EPS 缺失。价格两项新旧结果与独立参考均无超容差差异。面板最后转 float32，矩阵先按 float32 计算，PB、EP 分别有 109,000、107,537 个舍入差，最大绝对差分别为 7.63e−6、1.20e−7 以内。

## 复现、缓存和影响范围

[回归测试](../../backend/tests/test_fundamental_factors.py)先在旧实现复现三处错误。新实现按因子公告列、证券分组，同日取最新报告期，再剔除落后于累计最新期的事件。检查周末、首个可用交易日、延迟年报、乱序、同日、同报告期修订、最新缺值、多股和多公告列。兼容旧快照仅有公告日的情况，已知报告期后不再回到未知期。相关财务、PIT 与批量测试 103 项通过。

[引擎](../../backend/app/backtest/engine.py)在读取行情缓存和可选复权后附加财务字段，无需清除行情磁盘缓存。重新创建 prepared 和评分面板，因子物化缓存按依赖值取键。R710–R713 预注册均绑定旧版财务模块，阶段 02 新版 SHA256 为 18e53ad8f2bd503557a1c7097729c9a570c17816b5ce1110705c2dcf6b7b6b88。历史预注册保持原样。

R654 经 R632B 使用面板计算现金质量（ocf_ni − accrual），四轮共用该对照，R713 另直接使用应计。阶段 05 在季度口径核对后重新追踪评分、候选和实际成交，受影响路径独立预注册。当前名单的幸存者偏差、财报修订与日期回退仍存在，19.20% 暂作历史参照。
