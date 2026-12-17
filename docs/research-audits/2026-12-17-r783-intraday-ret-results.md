# R783 20 日日内收益低向 raw 0.05 结果

## 结论

R783 在 R714 `static13_cq` 上测试 `intraday_ret_20d` 低向 raw 0.05。训练三折平均增量年化超额 **−1.4741pp**、三折复合增量 **−3.8584%**，f1/f2/f3 为 −5.8867pp / +0.0983pp / +1.3661pp，训练未入选，validation 未进入确认程序。full 2x 候选 **16.17% / −14.38% / Calmar 1.12**，对照 19.11%/−15.59%/1.23；回撤改善但收益下降约 2.94pp，full 3x 也低于对照。

- 结果：`data/factor_research/research/r783_intraday_ret_20d_result.json`（SHA-256 `971b30beedb08f46821224aedddf3516354d28fa9745ca4ebaa1320a0644784d`）
- 预注册：`data/factor_research/research/r783_intraday_ret_20d_preregistration.json`
- 台账：`lr_550c06ce7e8bee6d7847bbe9`（ResearchLedger #475）

## 处置

训练未入选，记 `train_increment_failed`；关闭整个日内/短周期价格行为簇：`up_days_20d`、`obv_trend_20d`、`rsi_14`、`rsi_24`、`kdj_d`、`kdj_kd_diff` 与 `intraday_ret_20d` 高度同轴，不逐个重复测试；不扩权、不反向、不 residual、不状态、不窗口网格。下一步只测规模轴 `log_float_mv` 低向（R784），完成后若失败，剩余候选均属于已关闭轴或低统计强度，不再机械测试。
