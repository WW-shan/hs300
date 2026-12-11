# R667C 中期财务候选 K7 增量统计预检

- 结论：`watch_candidate`；只读历史横截面统计，不是组合收益或生产证据。
- 因子与方向固定自 R661A train；二者均是已有轴的期限×K7 控制复验，不是新发现。
- 数据截止 2026-11-05；新增正式回测和组合回测均为 0；无订单、纸面目标、active 或定时任务。

| 因子 | 方向 | h | 窗口 | partial IC | NW t | 有效日 | 覆盖率 |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| management_expense_ratio_ttm_low | high | 20 | full | 0.005136 | 0.333708 | 1073 | 0.982314 |
| management_expense_ratio_ttm_low | high | 20 | train | 0.019908 | 0.972039 | 629 | 0.982316 |
| management_expense_ratio_ttm_low | high | 20 | validation | 0.002971 | 0.064991 | 166 | 0.982311 |
| management_expense_ratio_ttm_low | high | 20 | recent | -0.025709 | -0.96547 | 238 | 0.982312 |
| management_expense_ratio_ttm_low | high | 60 | full | 0.021241 | 0.729375 | 1033 | 0.982314 |
| management_expense_ratio_ttm_low | high | 60 | train | 0.040583 | 1.06998 | 589 | 0.982316 |
| management_expense_ratio_ttm_low | high | 60 | validation | 0.074713 | 1.678537 | 126 | 0.982311 |
| management_expense_ratio_ttm_low | high | 60 | recent | -0.041630 | -0.798397 | 198 | 0.982312 |
| revenue_yoy_latest | low | 20 | full | 0.003199 | 0.161646 | 1073 | 1.0 |
| revenue_yoy_latest | low | 20 | train | 0.046702 | 2.925503 | 629 | 1.0 |
| revenue_yoy_latest | low | 20 | validation | -0.112898 | -2.948732 | 166 | 1.0 |
| revenue_yoy_latest | low | 20 | recent | -0.001573 | -0.02708 | 238 | 1.0 |
| revenue_yoy_latest | low | 60 | full | 0.017039 | 0.49486 | 1033 | 1.0 |
| revenue_yoy_latest | low | 60 | train | 0.107561 | 4.576162 | 589 | 1.0 |
| revenue_yoy_latest | low | 60 | validation | -0.132391 | -3.730809 | 126 | 1.0 |
| revenue_yoy_latest | low | 60 | recent | -0.039497 | -0.491329 | 198 | 1.0 |

## 处置与限制

- train-only watch candidate：`{'factor_id': 'revenue_yoy_latest', 'direction': 'low', 'sign': -1, 'train_partial_nw_t_directional_20d': 2.925503, 'train_partial_nw_t_directional_60d': 4.576162, 'train_partial_nw_t_directional_20d_raw': 2.9255025809370254, 'train_partial_nw_t_directional_60d_raw': 4.576162070354221, 'train_partial_directional_mean_20d': 0.046702, 'train_partial_directional_mean_60d': 0.107561, 'train_partial_directional_mean_20d_raw': 0.04670165562546709, 'train_partial_directional_mean_60d_raw': 0.10756123796232747, 'train_partial_n_dates_20d': 629, 'train_partial_n_dates_60d': 589}`；若为空则本轮不授权组合实验。
- 20/60 日双正及 NW t>=1.0 只是预检；p 值、年度符号及 validation/recent/full 仅披露，不能回选。
- R393/R429 的管理费用率相反证据、P8/R412/R422 的营收增长旧结果及 R547/R548 均保留。
- 固定当前成分存在幸存者偏差；重叠 close-to-close 标签不代表 t+1 可交易组合收益。
- 所有历史源哈希、当前输入漂移与 helper 字节见 JSON 与预注册。
