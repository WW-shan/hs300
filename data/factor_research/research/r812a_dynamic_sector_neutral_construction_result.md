# R812 PIT Within-Industry Ranking and Sector-Balanced Construction

> Research type: `project_formal`; all backtest rows use saved project evidence.
> No new alpha factor; no strategy activation, orders, or paper targets.

## Design

- Universe: exact R802 422-symbol historical union and 300 daily members; full member-days must equal 327,900.
- PIT industry: `industry_pit` joined by symbol with `effective_date <= date`; null or groups with fewer than three finite scores fall back to that day's cross-sectional percentile.
- The R802 `r802_member_removed` sell intent remains next-executable-open through the shared engine. Historical share capital remains NaN and capitalization filter bounds are disabled.
- Standard grid: 36 runs (3 variants × 12 window/cost cells); statutory stamp duty adds exactly 3 full-window 2x runs.

## Results

| Variant | Window | Cost | 000300 return / excess | H00300 return / excess | Sharpe | IR 000300 / H00300 | Sortino / Calmar / MDD | H00300 beta | TE 000300 / H00300 | Upside capture 000300 / H00300 | Downside capture 000300 / H00300 | Run ID |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| dyn_r714_global_p10_c3 | f1 | 2x flat | 20.507% / 25.767% | 20.507% / 22.534% | 1.524 | 1.702 / 1.452 | 2.519 / 3.679 / -5.574% | 46.089% | 13.672% / 13.723% | 50.301% / 49.296% | 47.949% / 48.486% | `fb4d1a03e7` |
| dyn_r714_global_p10_c3 | f2 | 2x flat | 9.791% / 22.042% | 9.791% / 19.719% | 0.871 | 2.357 / 2.079 | 1.374 / 1.169 / -8.379% | 61.882% | 9.401% / 9.401% | 66.162% / 64.577% | 63.455% / 63.921% | `cc474c2117` |
| dyn_r714_global_p10_c3 | f3 | 2x flat | 32.428% / 15.430% | 32.428% / 11.634% | 1.731 | 0.977 / 0.707 | 2.759 / 3.309 / -9.800% | 66.442% | 11.867% / 11.867% | 60.799% / 59.379% | 67.043% / 67.671% | `932e8f0c26` |
| dyn_r714_global_p10_c3 | train | 2x flat | 27.907% / 28.641% | 27.907% / 25.609% | 1.801 | 2.028 / 1.779 | 2.939 / 3.222 / -8.660% | 58.255% | 12.222% / 12.240% | 41.597% / 39.753% | 73.622% / 73.706% | `24ffe71e02` |
| dyn_r714_global_p10_c3 | validation | 2x flat | 6.144% / -22.409% | 6.144% / -26.579% | 0.655 | -1.620 / -1.879 | 0.910 / 1.239 / -4.960% | 38.374% | 12.247% / 12.258% | 29.226% / 29.281% | 47.730% / 49.883% | `c971708d7c` |
| dyn_r714_global_p10_c3 | recent | 2x flat | 5.794% / 14.998% | 5.794% / 12.702% | 0.516 | 0.629 / 0.522 | 0.755 / 0.454 / -12.768% | -8.501% | 22.977% / 22.932% | -4.707% / -3.877% | -23.755% / -21.229% | `ff2ab6051b` |
| dyn_r714_global_p10_c3 | full | 2x flat | 17.043% / 16.455% | 17.043% / 13.481% | 1.252 | 0.957 / 0.765 | 1.921 / 1.142 / -14.918% | 41.269% | 15.161% / 15.155% | 8.622% / 8.226% | 73.504% / 73.939% | `60cbc7aa05` |
| dyn_r714_global_p10_c3 | train | 3x flat | 27.005% / 27.740% | 27.005% / 24.708% | 1.751 | 1.969 / 1.720 | 2.850 / 3.016 / -8.953% | 58.235% | 12.229% / 12.246% | 41.088% / 39.266% | 73.898% / 73.985% | `1768b3a006` |
| dyn_r714_global_p10_c3 | validation | 3x flat | 5.397% / -23.156% | 5.397% / -27.326% | 0.584 | -1.675 / -1.934 | 0.807 / 1.064 / -5.072% | 38.222% | 12.264% / 12.274% | 28.838% / 28.901% | 48.202% / 50.356% | `f4aaaf5a1d` |
| dyn_r714_global_p10_c3 | recent | 3x flat | 5.079% / 14.283% | 5.079% / 11.987% | 0.461 | 0.599 / 0.492 | 0.673 / 0.389 / -13.066% | -8.529% | 22.983% / 22.938% | -4.909% / -4.079% | -23.301% / -20.779% | `283a7a5289` |
| dyn_r714_global_p10_c3 | full | 3x flat | 16.284% / 15.696% | 16.284% / 12.722% | 1.203 | 0.914 / 0.722 | 1.841 / 1.066 / -15.271% | 41.273% | 15.160% / 15.153% | 8.474% / 8.084% | 73.874% / 74.301% | `cf542fe612` |
| dyn_r714_global_p10_c3 | full | 5x flat | 14.874% / 14.286% | 14.874% / 11.311% | 1.110 | 0.833 / 0.641 | 1.691 / 0.926 / -16.058% | 41.267% | 15.173% / 15.166% | 8.194% / 7.815% | 74.529% / 74.942% | `0d02e78410` |
| dyn_r714_sector_neutral_p20_c2 | f1 | 2x flat | 8.928% / 14.188% | 8.928% / 10.955% | 0.674 | 1.403 / 1.050 | 0.958 / 0.821 / -10.880% | 67.145% | 9.520% / 9.526% | 66.254% / 64.930% | 70.294% / 71.080% | `fd25d6152f` |
| dyn_r714_sector_neutral_p20_c2 | f2 | 2x flat | 0.728% / 12.979% | 0.728% / 10.655% | 0.120 | 1.911 / 1.545 | 0.177 / 0.048 / -15.267% | 72.358% | 7.084% / 7.073% | 72.138% / 71.008% | 75.728% / 76.707% | `73d64e9bdd` |
| dyn_r714_sector_neutral_p20_c2 | f3 | 2x flat | 13.510% / -3.488% | 13.510% / -7.284% | 0.734 | -0.439 / -0.864 | 1.140 / 0.838 / -16.122% | 87.433% | 7.507% / 7.517% | 72.821% / 71.121% | 88.265% / 89.092% | `ddf9d279a6` |
| dyn_r714_sector_neutral_p20_c2 | train | 2x flat | 13.042% / 13.776% | 13.042% / 10.744% | 0.834 | 1.599 / 1.220 | 1.259 / 0.912 / -14.297% | 81.568% | 7.968% / 7.977% | 62.499% / 60.178% | 90.517% / 90.858% | `1c2d1f0312` |
| dyn_r714_sector_neutral_p20_c2 | validation | 2x flat | 12.287% / -16.266% | 12.287% / -20.435% | 1.011 | -1.600 / -1.968 | 1.370 / 1.784 / -6.887% | 65.883% | 8.718% / 8.712% | 51.739% / 49.728% | 70.583% / 70.936% | `76cae415db` |
| dyn_r714_sector_neutral_p20_c2 | recent | 2x flat | 0.397% / 9.601% | 0.397% / 7.305% | 0.095 | 0.587 / 0.431 | 0.134 / 0.028 / -14.446% | 37.480% | 15.839% / 15.803% | 27.263% / 27.388% | 49.291% / 50.313% | `416ceccbc2` |
| dyn_r714_sector_neutral_p20_c2 | full | 2x flat | 9.773% / 9.185% | 9.773% / 6.210% | 0.692 | 0.802 / 0.523 | 1.012 / 0.561 / -17.406% | 69.720% | 10.428% / 10.418% | 27.038% / 25.601% | 93.979% / 94.124% | `e4c8a075f6` |
| dyn_r714_sector_neutral_p20_c2 | train | 3x flat | 12.144% / 12.879% | 12.144% / 9.847% | 0.784 | 1.501 / 1.121 | 1.182 / 0.821 / -14.786% | 81.639% | 7.958% / 7.966% | 61.814% / 59.518% | 90.709% / 91.051% | `0430503708` |
| dyn_r714_sector_neutral_p20_c2 | validation | 3x flat | 11.357% / -17.196% | 11.357% / -21.365% | 0.942 | -1.694 / -2.062 | 1.270 / 1.646 / -6.902% | 65.927% | 8.723% / 8.716% | 51.245% / 49.242% | 71.125% / 71.478% | `d35633745c` |
| dyn_r714_sector_neutral_p20_c2 | recent | 3x flat | -0.474% / 8.730% | -0.474% / 6.434% | 0.028 | 0.532 / 0.376 | 0.040 / -0.032 / -14.613% | 37.368% | 15.848% / 15.812% | 26.792% / 26.906% | 49.574% / 50.579% | `6271b29147` |
| dyn_r714_sector_neutral_p20_c2 | full | 3x flat | 8.896% / 8.308% | 8.896% / 5.334% | 0.638 | 0.725 / 0.446 | 0.931 / 0.500 / -17.808% | 69.784% | 10.427% / 10.417% | 26.591% / 25.176% | 94.119% / 94.262% | `eb30832074` |
| dyn_r714_sector_neutral_p20_c2 | full | 5x flat | 7.344% / 6.756% | 7.344% / 3.781% | 0.543 | 0.587 / 0.308 | 0.789 / 0.400 / -18.367% | 69.786% | 10.430% / 10.420% | 25.758% / 24.387% | 94.349% / 94.490% | `ea3204a705` |
| dyn_strict_r775_sector_neutral_p20_c2 | f1 | 2x flat | 2.354% / 7.615% | 2.354% / 4.382% | 0.226 | 0.921 / 0.501 | 0.329 / 0.147 / -16.034% | 78.432% | 7.993% / 8.002% | 76.220% / 74.697% | 81.886% / 82.802% | `37388ea856` |
| dyn_strict_r775_sector_neutral_p20_c2 | f2 | 2x flat | 3.869% / 16.120% | 3.869% / 13.796% | 0.359 | 2.388 / 2.016 | 0.533 / 0.229 / -16.913% | 81.964% | 7.028% / 7.029% | 89.737% / 89.353% | 82.553% / 84.131% | `51305ac93d` |
| dyn_strict_r775_sector_neutral_p20_c2 | f3 | 2x flat | 15.401% / -1.597% | 15.401% / -5.393% | 0.796 | -0.208 / -0.646 | 1.259 / 0.997 / -15.446% | 90.809% | 7.275% / 7.286% | 84.448% / 82.477% | 93.639% / 94.516% | `edd9934666` |
| dyn_strict_r775_sector_neutral_p20_c2 | train | 2x flat | 5.508% / 6.243% | 5.508% / 3.211% | 0.404 | 0.813 / 0.398 | 0.612 / 0.275 / -20.022% | 85.393% | 7.260% / 7.267% | 69.952% / 67.320% | 94.836% / 95.181% | `5ce6b1847e` |
| dyn_strict_r775_sector_neutral_p20_c2 | validation | 2x flat | 12.576% / -15.977% | 12.576% / -20.146% | 0.946 | -1.681 / -2.078 | 1.231 / 1.426 / -8.822% | 75.572% | 8.039% / 8.044% | 59.477% / 57.342% | 79.110% / 79.759% | `0ca017616e` |
| dyn_strict_r775_sector_neutral_p20_c2 | recent | 2x flat | 5.863% / 15.067% | 5.863% / 12.771% | 0.496 | 0.869 / 0.723 | 0.745 / 0.370 / -15.855% | 33.253% | 16.823% / 16.787% | 25.487% / 26.193% | 41.645% / 43.423% | `4982194028` |
| dyn_strict_r775_sector_neutral_p20_c2 | full | 2x flat | 4.256% / 3.668% | 4.256% / 0.694% | 0.345 | 0.321 / 0.036 | 0.503 / 0.213 / -20.022% | 73.026% | 10.206% / 10.195% | 30.112% / 28.472% | 96.053% / 96.177% | `1e3100c331` |
| dyn_strict_r775_sector_neutral_p20_c2 | train | 3x flat | 4.564% / 5.299% | 4.564% / 2.267% | 0.351 | 0.688 / 0.273 | 0.531 / 0.218 / -20.893% | 84.964% | 7.257% / 7.265% | 68.724% / 66.124% | 94.935% / 95.278% | `aca3205f62` |
| dyn_strict_r775_sector_neutral_p20_c2 | validation | 3x flat | 10.991% / -17.562% | 10.991% / -21.731% | 0.840 | -1.854 / -2.250 | 1.088 / 1.234 / -8.910% | 75.665% | 8.054% / 8.058% | 58.819% / 56.702% | 80.237% / 80.903% | `fdafad673d` |
| dyn_strict_r775_sector_neutral_p20_c2 | recent | 3x flat | 4.710% / 13.914% | 4.710% / 11.618% | 0.413 | 0.804 / 0.658 | 0.618 / 0.292 / -16.151% | 33.286% | 16.825% / 16.789% | 25.072% / 25.768% | 42.249% / 44.008% | `0417fffbdf` |
| dyn_strict_r775_sector_neutral_p20_c2 | full | 3x flat | 3.206% / 2.618% | 3.206% / -0.356% | 0.280 | 0.221 / -0.064 | 0.408 / 0.153 / -20.893% | 72.760% | 10.207% / 10.196% | 29.338% / 27.729% | 96.154% / 96.276% | `ddf8539c80` |
| dyn_strict_r775_sector_neutral_p20_c2 | full | 5x flat | 1.016% / 0.428% | 1.016% / -2.546% | 0.143 | 0.012 / -0.274 | 0.207 / 0.044 / -22.863% | 72.931% | 10.202% / 10.191% | 28.099% / 26.555% | 96.420% / 96.540% | `a9abb90b75` |
| dyn_r714_global_p10_c3 | full | 2x statutory | 16.947% / 16.359% | 16.947% / 13.385% | 1.246 | 0.951 / 0.760 | 1.912 / 1.133 / -14.956% | 41.261% | 15.160% / 15.154% | 8.606% / 8.211% | 73.558% / 73.993% | `24bc95419a` |
| dyn_r714_sector_neutral_p20_c2 | full | 2x statutory | 9.721% / 9.133% | 9.721% / 6.159% | 0.688 | 0.797 / 0.518 | 1.007 / 0.558 / -17.431% | 69.756% | 10.429% / 10.420% | 27.029% / 25.595% | 93.992% / 94.137% | `0c07f3d986` |
| dyn_strict_r775_sector_neutral_p20_c2 | full | 2x statutory | 4.178% / 3.590% | 4.178% / 0.616% | 0.340 | 0.314 / 0.029 | 0.496 / 0.208 / -20.064% | 73.058% | 10.218% / 10.207% | 30.090% / 28.446% | 96.067% / 96.190% | `e8eb79b8bf` |

## 2025–2026 OOS Excess

| Variant | OOS period | 000300 total / annualized excess | H00300 total / annualized excess |
|---|---|---:|---:|
| dyn_r714_global_p10_c3 | combined_2025_01_01_to_2026_11_05 | 0.831% / 0.462% | -4.408% / -2.424% |
| dyn_r714_global_p10_c3 | validation_2025_01_01_to_2025_10_13 | -14.675% / -20.523% | -17.443% / -24.502% |
| dyn_r714_global_p10_c3 | recent_2025_10_14_to_2026_11_05 | 13.687% / 13.381% | 11.377% / 11.119% |
| dyn_r714_sector_neutral_p20_c2 | combined_2025_01_01_to_2026_11_05 | 5.860% / 3.224% | 0.621% / 0.338% |
| dyn_r714_sector_neutral_p20_c2 | validation_2025_01_01_to_2025_10_13 | -7.648% / -10.818% | -10.416% / -14.796% |
| dyn_r714_sector_neutral_p20_c2 | recent_2025_10_14_to_2026_11_05 | 11.648% / 11.389% | 9.338% / 9.128% |
| dyn_strict_r775_sector_neutral_p20_c2 | combined_2025_01_01_to_2026_11_05 | 0.822% / 0.457% | -4.417% / -2.429% |
| dyn_strict_r775_sector_neutral_p20_c2 | validation_2025_01_01_to_2025_10_13 | -9.143% / -12.902% | -11.911% / -16.880% |
| dyn_strict_r775_sector_neutral_p20_c2 | recent_2025_10_14_to_2026_11_05 | 8.372% / 8.190% | 6.062% / 5.929% |

## Statutory Stamp-Tax Delta

| Variant | Statutory vs flat full-window 2x total-return delta | Annualized delta |
|---|---:|---:|
| dyn_r714_global_p10_c3 | -0.707% | -0.097% |
| dyn_r714_sector_neutral_p20_c2 | -0.306% | -0.052% |
| dyn_strict_r775_sector_neutral_p20_c2 | -0.389% | -0.078% |

## Validation

- GBM: 100 paths × 1 portfolio variants; 126 evaluation days; 4 scenarios; betas [0.0, 0.7]; costs [2, 3, 5].
- Standard validation: `complete`; constraints: `[]`.
- H00300 snapshot SHA-256: `794ff4da6987632447855acbe0226eebbb6f97af8361ff4814cc03b3b210374f`.
- Trial family closure: `recorded after publication`.

## Limits

- R381 membership is consumed on its observed daily axis; the source remains a reconstruction proxy, not independently verified publication-time membership.
- The cleanest R802 PIT scoring input is fixed to alt_hs300_v9_sh_pit_2026_11_05; missing dataset or industry history fails closed with no fallback.
- R802 member removal emits r802_member_removed and uses the project engine's next-executable-open exit path, including pending exits through unfillable gaps.
- Historical total_shares and float_shares remain NaN on the R802 matrix. The capitalization bounds are explicitly disabled so they cannot filter every dynamic member.
- PIT industry labels are joined with effective_date <= date. Null or undersized industry groups use the same day's cross-sectional score rank.
- Candidate industry entry caps are enforced by the runner's per-date PIT mapping; the shared pipeline receives a unique no-op industry map to avoid a static current-industry cap leaking backward.
- The H00300 total-return series is the official-index snapshot used by R798; it does not model index methodology or constituent-weight history beyond that source.
- The synthetic GBM suite validates portfolio mechanics and cost sensitivity, not real-market alpha or future performance.
- No factor is added, no active version is selected, and no orders, paper target, or production behavior are enabled.
