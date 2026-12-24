# Corrected R343-R349 monthly sleeve NAV replay

This audit records a versioned replay after the monthly sleeve NAV defect was found. The historical R343, R344, and R349 runners, preregistrations, results, and sidecars remain byte-preserved. The replay runners import monthly_sleeve_nav_v2.py and bind current strategy source hashes in new preregistrations.

## Verification

- R343-v2 runner run_r343_gold_trend_proxy_v2.py
- R344-v2 runner run_r344_extended_window_v2.py
- R349-v2 runner run_r349_defensive_dual_momentum_v2.py
- Input trees remained unchanged under every replay
- New preregistrations and result sidecars were generated with SHA-256 hashes
- No paper target, order file, production write, or provider write was generated

## R343-v2

The corrected replay passed all registered gates.

- Total return at 2x cost 0.578825
- Annualized return 0.145169
- Sharpe 1.4922
- Maximum drawdown -0.080688
- Overlay plateau 9/9, joint target 3/3
- C-satellite cap plateau 4/4
- Fresh-start gate passed
- 4x and 5x cost and concentration gates passed

## R344-v2

The corrected temporal-extension replay completed and correctly failed its registered gates.

- Total return at 2x cost 0.651052
- Annualized return 0.122671
- Sharpe 1.3162
- Maximum drawdown -0.086466
- T1_2022_partial_return failed because the 2022 partial return was -0.000486
- C-satellite cap plateau passed 0/4
- 5x concentration failed
- The result is retained as a negative research result

## R349-v2

The corrected defensive dual-momentum replay completed and correctly failed its registered gates.

- Total return at 2x cost 0.559874
- Annualized return 0.108049
- Sharpe 1.0768
- Maximum drawdown -0.101576
- Overlay plateau passed 0/9
- C-satellite cap plateau passed 0/4
- 5x concentration failed
- The result is retained as a negative research result

These results do not provide forward out-of-sample confirmation. They replace the previous opaque status with reproducible versioned evidence while preserving the frozen historical artifacts.
