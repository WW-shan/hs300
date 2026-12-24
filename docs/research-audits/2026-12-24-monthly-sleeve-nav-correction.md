# Monthly sleeve NAV correction

The R343 review found that its three-sleeve portfolio NAV compounded each day's return against the original monthly sleeve weights. The code also tracked each sleeve's cumulative value and charged turnover only at month end. This treated the portfolio NAV as if it were rebalanced daily while the recorded turnover assumed monthly rebalancing.

The same implementation was present in the monthly combination functions used by R344 and R349. Their callers include later R350 and R359-series diagnostics. The historical runner files remain byte-frozen. A versioned helper named monthly_sleeve_nav_v2.py now calculates NAV from the monthly starting value and the weighted cumulative sleeve values. After month-end turnover costs, the net NAV becomes the next month's starting value. Regression tests cover a round trip within a month and the month-end fee boundary.

The pre-existing R343, R344, and R349 result files were not rewritten. Their previous bytes and result sidecars remain unchanged. Those outputs, and later outputs that call the affected combination functions, still reflect the old calculation until each research question is rerun under its own versioned pre-registration. No performance conclusion is newly confirmed by this code correction. The historical runner source hashes and sidecars remain unchanged.

This is a calculation correction, not a new strategy selection. Until the affected evidence is rerun, use the results only as historical records of the old calculation. The replay requires the original local research inputs and must publish new, non-overwriting evidence.
