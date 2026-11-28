# R560F 事件漂移确认

> 统计事件研究，不是组合收益或交易结论；T+1 收盘确认，T+2 开盘进入。

- 来源事件：859
- 可用事件：859
- 结论：`rejected`
- 候选数：5

## 候选结果

### positive_event_x_turnover

- train IC：{'months': 16, 'mean': 0.1054916, 'p_value': None, 'sign_ratio': 0.5625, 'nw_t': None}
- validation IC：{'months': 6, 'mean': 0.02766315, 'p_value': None, 'sign_ratio': 0.333333, 'nw_t': None}
- recent IC（仅披露）：{'months': 4, 'mean': 0.12796696, 'p_value': None, 'sign_ratio': 0.5, 'nw_t': None}
- gate：{'checks': {'train_months_ge_minimum': True, 'validation_months_ge_minimum': True, 'train_mean_ge_0_01': True, 'validation_mean_ge_0_005': True, 'train_sign_ratio_ge_0_55': True, 'validation_sign_ratio_ge_0_55': False, 'fdr_q_le_0_20': False, 'interaction_beats_event_train': True, 'interaction_beats_event_validation': True, 'interaction_beats_confirmation_train': True, 'interaction_beats_confirmation_validation': False, 'interaction_beats_event': True, 'interaction_beats_confirmation': False}, 'selection_pass': False, 'recent_is_diagnostic_only': True, 'conclusion': 'rejected'}

### positive_event_x_close_position

- train IC：{'months': 16, 'mean': -0.11128383, 'p_value': None, 'sign_ratio': 0.5, 'nw_t': None}
- validation IC：{'months': 6, 'mean': 0.0537084, 'p_value': None, 'sign_ratio': 0.333333, 'nw_t': None}
- recent IC（仅披露）：{'months': 4, 'mean': -0.03070905, 'p_value': None, 'sign_ratio': 0.25, 'nw_t': None}
- gate：{'checks': {'train_months_ge_minimum': True, 'validation_months_ge_minimum': True, 'train_mean_ge_0_01': False, 'validation_mean_ge_0_005': True, 'train_sign_ratio_ge_0_55': False, 'validation_sign_ratio_ge_0_55': False, 'fdr_q_le_0_20': False, 'interaction_beats_event_train': True, 'interaction_beats_event_validation': True, 'interaction_beats_confirmation_train': False, 'interaction_beats_confirmation_validation': False, 'interaction_beats_event': True, 'interaction_beats_confirmation': False}, 'selection_pass': False, 'recent_is_diagnostic_only': True, 'conclusion': 'rejected'}

### positive_event_x_market

- train IC：{'months': 16, 'mean': -0.16716409, 'p_value': None, 'sign_ratio': 0.3125, 'nw_t': None}
- validation IC：{'months': 6, 'mean': 0.06412213, 'p_value': None, 'sign_ratio': 0.333333, 'nw_t': None}
- recent IC（仅披露）：{'months': 4, 'mean': -0.21529309, 'p_value': None, 'sign_ratio': 0.25, 'nw_t': None}
- gate：{'checks': {'train_months_ge_minimum': True, 'validation_months_ge_minimum': True, 'train_mean_ge_0_01': False, 'validation_mean_ge_0_005': True, 'train_sign_ratio_ge_0_55': False, 'validation_sign_ratio_ge_0_55': False, 'fdr_q_le_0_20': False, 'interaction_beats_event_train': False, 'interaction_beats_event_validation': True, 'interaction_beats_confirmation_train': False, 'interaction_beats_confirmation_validation': False, 'interaction_beats_event': False, 'interaction_beats_confirmation': False}, 'selection_pass': False, 'recent_is_diagnostic_only': True, 'conclusion': 'rejected'}

### positive_event_x_industry

- train IC：{'months': 16, 'mean': 0.05219899, 'p_value': None, 'sign_ratio': 0.625, 'nw_t': None}
- validation IC：{'months': 6, 'mean': -0.00633741, 'p_value': None, 'sign_ratio': 0.5, 'nw_t': None}
- recent IC（仅披露）：{'months': 4, 'mean': -0.03001821, 'p_value': None, 'sign_ratio': 0.5, 'nw_t': None}
- gate：{'checks': {'train_months_ge_minimum': True, 'validation_months_ge_minimum': True, 'train_mean_ge_0_01': True, 'validation_mean_ge_0_005': False, 'train_sign_ratio_ge_0_55': True, 'validation_sign_ratio_ge_0_55': False, 'fdr_q_le_0_20': False, 'interaction_beats_event_train': True, 'interaction_beats_event_validation': True, 'interaction_beats_confirmation_train': True, 'interaction_beats_confirmation_validation': False, 'interaction_beats_event': True, 'interaction_beats_confirmation': False}, 'selection_pass': False, 'recent_is_diagnostic_only': True, 'conclusion': 'rejected'}

### negative_event_x_quiet_turnover

- train IC：{'months': 16, 'mean': -0.05651782, 'p_value': None, 'sign_ratio': 0.5, 'nw_t': None}
- validation IC：{'months': 6, 'mean': 0.16745755, 'p_value': None, 'sign_ratio': 0.833333, 'nw_t': None}
- recent IC（仅披露）：{'months': 4, 'mean': -0.11189132, 'p_value': None, 'sign_ratio': 0.0, 'nw_t': None}
- gate：{'checks': {'train_months_ge_minimum': True, 'validation_months_ge_minimum': True, 'train_mean_ge_0_01': False, 'validation_mean_ge_0_005': True, 'train_sign_ratio_ge_0_55': False, 'validation_sign_ratio_ge_0_55': True, 'fdr_q_le_0_20': False, 'interaction_beats_event_train': False, 'interaction_beats_event_validation': True, 'interaction_beats_confirmation_train': False, 'interaction_beats_confirmation_validation': True, 'interaction_beats_event': False, 'interaction_beats_confirmation': False}, 'selection_pass': False, 'recent_is_diagnostic_only': True, 'conclusion': 'rejected'}

## 限制

- This is an event study, not a portfolio backtest or trading recommendation.
- R560C event identity is reused, but all returns are rebuilt from T+2 open.
- R560F amends R560D's pre-publication empty-schema failure without changing the hypothesis.
- Benchmark excess return uses the project 000300.SH index open-to-open path.
- T+1 confirmation is observable only after its close; no same-day return is claimed.
- Industry and market context are aligned by the T+1 date.
- Confirmation dates without a complete 60-session forward window are excluded before candidate statistics.
- Recent-year values are diagnostic only; selection uses training and validation.
- No leverage, orders, paper targets or active version are produced.
