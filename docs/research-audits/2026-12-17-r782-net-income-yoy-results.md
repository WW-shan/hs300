# R782 净利润同比增长低向 raw 0.05 结果

## 结论

R782 在 R714 `static13_cq` 上测试 `net_income_yoy_latest` 低向 raw 0.05。训练三折平均增量年化超额 **−2.8951pp**、三折复合增量 **−9.2493%**，f1/f2/f3 为 −7.4976pp / −2.1933pp / +1.0055pp，训练未入选，validation 未进入确认程序。full 2x 候选 **17.06% / −15.23% / Calmar 1.12**，对照 19.11%/−15.59%/1.23；收益下降、回撤改善不足，full 3x 也低于对照。

- 结果：`data/factor_research/research/r782_net_income_yoy_latest_result.json`（SHA-256 `3fea0061a454c759895ec22d142f8d2712247387436c4453545361587dcbe9d3`）
- 预注册：`data/factor_research/research/r782_net_income_yoy_latest_preregistration.json`
- 台账：`lr_6caed35b275f9800a12b13f1`（ResearchLedger #474）

## 处置

训练未入选，记 `train_increment_failed`；关闭净利润增长水平轴：不测试 0.05→0.10、方向翻转、residual、状态、窗口或持有期网格。营收增长轴已由 R781 独立关闭，两轴均保留负知识。下一步转向技术价格行为轴，测试 `intraday_ret_20d` 低向（R783）；不再测试已经与它高度相关的 up_days/OBV/RSI 兄弟轴。
