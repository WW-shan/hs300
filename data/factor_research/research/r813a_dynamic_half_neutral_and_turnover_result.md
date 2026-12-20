# R813 Dynamic Half-Neutral Ranking and Asset Turnover

> Research type: `project_formal`; all backtest rows use saved project evidence.
> No new alpha factor; no strategy activation, orders, or paper targets.

## Design

- Universe: exact R802 422-symbol historical union and 300 daily members; full member-days must equal 327,900.
- PIT industry: `industry_pit` joined by symbol with `effective_date <= date`; null or groups with fewer than three finite scores fall back to that day's cross-sectional percentile.
- The primary candidate blends 50% global active-member percentile with 50% PIT-industry percentile; the turnover candidate applies the R787 TTM formula and excludes PIT banks and non-bank financials before adding its fixed 0.05 rank weight.
- The R802 `r802_member_removed` sell intent remains next-executable-open through the shared engine. Historical share capital remains NaN and capitalization filter bounds are disabled.
- Standard grid: 48 runs (4 variants × 12 window/cost cells); statutory stamp duty adds exactly 4 full-window 2x runs.

## Results

| Variant | Window | Cost | 000300 return / excess | H00300 return / excess | Sharpe | IR 000300 / H00300 | Sortino / Calmar / MDD | H00300 beta | TE 000300 / H00300 | Upside capture 000300 / H00300 | Downside capture 000300 / H00300 | Run ID |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| dyn_v9_r714_global_p10_c3 | f1 | 2x flat | 20.507% / 25.767% | 20.507% / 22.534% | 1.524 | 1.702 / 1.452 | 2.519 / 3.679 / -5.574% | 46.089% | 13.672% / 13.723% | 50.301% / 49.296% | 47.949% / 48.486% | `10d121102d` |
| dyn_v9_r714_global_p10_c3 | f2 | 2x flat | 9.791% / 22.042% | 9.791% / 19.719% | 0.871 | 2.357 / 2.079 | 1.374 / 1.169 / -8.379% | 61.882% | 9.401% / 9.401% | 66.162% / 64.577% | 63.455% / 63.921% | `c3e3d2d2c6` |
| dyn_v9_r714_global_p10_c3 | f3 | 2x flat | 32.428% / 15.430% | 32.428% / 11.634% | 1.731 | 0.977 / 0.707 | 2.759 / 3.309 / -9.800% | 66.442% | 11.867% / 11.867% | 60.799% / 59.379% | 67.043% / 67.671% | `6062fdc69e` |
| dyn_v9_r714_global_p10_c3 | train | 2x flat | 27.907% / 28.641% | 27.907% / 25.609% | 1.801 | 2.028 / 1.779 | 2.939 / 3.222 / -8.660% | 58.255% | 12.222% / 12.240% | 41.597% / 39.753% | 73.622% / 73.706% | `9459de6c4a` |
| dyn_v9_r714_global_p10_c3 | validation | 2x flat | 6.144% / -22.409% | 6.144% / -26.579% | 0.655 | -1.620 / -1.879 | 0.910 / 1.239 / -4.960% | 38.374% | 12.247% / 12.258% | 29.226% / 29.281% | 47.730% / 49.883% | `52aa89e66b` |
| dyn_v9_r714_global_p10_c3 | recent | 2x flat | 5.794% / 14.998% | 5.794% / 12.702% | 0.516 | 0.629 / 0.522 | 0.755 / 0.454 / -12.768% | -8.501% | 22.977% / 22.932% | -4.707% / -3.877% | -23.755% / -21.229% | `6ea21faed8` |
| dyn_v9_r714_global_p10_c3 | full | 2x flat | 17.043% / 16.455% | 17.043% / 13.481% | 1.252 | 0.957 / 0.765 | 1.921 / 1.142 / -14.918% | 41.269% | 15.161% / 15.155% | 8.622% / 8.226% | 73.504% / 73.939% | `c0b2b98dba` |
| dyn_v9_r714_global_p10_c3 | train | 3x flat | 27.005% / 27.740% | 27.005% / 24.708% | 1.751 | 1.969 / 1.720 | 2.850 / 3.016 / -8.953% | 58.235% | 12.229% / 12.246% | 41.088% / 39.266% | 73.898% / 73.985% | `e6ad2e9675` |
| dyn_v9_r714_global_p10_c3 | validation | 3x flat | 5.397% / -23.156% | 5.397% / -27.326% | 0.584 | -1.675 / -1.934 | 0.807 / 1.064 / -5.072% | 38.222% | 12.264% / 12.274% | 28.838% / 28.901% | 48.202% / 50.356% | `ceb6d5f105` |
| dyn_v9_r714_global_p10_c3 | recent | 3x flat | 5.079% / 14.283% | 5.079% / 11.987% | 0.461 | 0.599 / 0.492 | 0.673 / 0.389 / -13.066% | -8.529% | 22.983% / 22.938% | -4.909% / -4.079% | -23.301% / -20.779% | `c5c17e78d2` |
| dyn_v9_r714_global_p10_c3 | full | 3x flat | 16.284% / 15.696% | 16.284% / 12.722% | 1.203 | 0.914 / 0.722 | 1.841 / 1.066 / -15.271% | 41.273% | 15.160% / 15.153% | 8.474% / 8.084% | 73.874% / 74.301% | `d2f3585988` |
| dyn_v9_r714_global_p10_c3 | full | 5x flat | 14.874% / 14.286% | 14.874% / 11.311% | 1.110 | 0.833 / 0.641 | 1.691 / 0.926 / -16.058% | 41.267% | 15.173% / 15.166% | 8.194% / 7.815% | 74.529% / 74.942% | `14f80709d3` |
| dyn_v9_r714_global_pit_p15_c2 | f1 | 2x flat | 13.039% / 18.300% | 13.039% / 15.067% | 1.028 | 1.385 / 1.106 | 1.539 / 1.640 / -7.951% | 51.896% | 12.180% / 12.215% | 53.192% / 52.129% | 56.529% / 57.161% | `768f37172e` |
| dyn_v9_r714_global_pit_p15_c2 | f2 | 2x flat | 13.347% / 25.598% | 13.347% / 23.275% | 1.163 | 2.877 / 2.582 | 1.886 / 1.654 / -8.071% | 63.921% | 8.804% / 8.798% | 66.495% / 65.153% | 60.329% / 60.940% | `43caf545cb` |
| dyn_v9_r714_global_pit_p15_c2 | f3 | 2x flat | 37.087% / 20.089% | 37.087% / 16.292% | 1.937 | 1.379 / 1.084 | 3.117 / 4.297 / -8.631% | 68.670% | 10.914% / 10.930% | 62.513% / 61.053% | 65.338% / 65.950% | `d6f6d9e547` |
| dyn_v9_r714_global_pit_p15_c2 | train | 2x flat | 22.179% / 22.913% | 22.179% / 19.881% | 1.474 | 1.954 / 1.660 | 2.422 / 2.368 / -9.365% | 65.129% | 10.338% / 10.356% | 45.404% / 43.502% | 79.662% / 79.858% | `ca1a00a3e6` |
| dyn_v9_r714_global_pit_p15_c2 | validation | 2x flat | 4.465% / -24.088% | 4.465% / -28.258% | 0.490 | -2.102 / -2.414 | 0.629 / 0.970 / -4.603% | 48.763% | 10.194% / 10.199% | 32.830% / 32.189% | 55.643% / 56.909% | `e82c817c59` |
| dyn_v9_r714_global_pit_p15_c2 | recent | 2x flat | 7.428% / 16.632% | 7.428% / 14.336% | 0.646 | 0.732 / 0.619 | 0.954 / 0.675 / -11.007% | -1.066% | 21.830% / 21.788% | 0.304% / 1.127% | -10.119% / -7.734% | `74ce95f9d6` |
| dyn_v9_r714_global_pit_p15_c2 | full | 2x flat | 15.377% / 14.789% | 15.377% / 11.815% | 1.141 | 0.933 / 0.726 | 1.764 / 1.246 / -12.345% | 46.903% | 14.010% / 14.004% | 10.026% / 9.646% | 78.413% / 78.961% | `7cd0457703` |
| dyn_v9_r714_global_pit_p15_c2 | train | 3x flat | 21.389% / 22.124% | 21.389% / 19.092% | 1.429 | 1.891 / 1.597 | 2.342 / 2.240 / -9.547% | 65.100% | 10.340% / 10.357% | 44.943% / 43.061% | 79.893% / 80.091% | `c877ce21e4` |
| dyn_v9_r714_global_pit_p15_c2 | validation | 3x flat | 3.768% / -24.786% | 3.768% / -28.955% | 0.422 | -2.167 / -2.480 | 0.540 / 0.817 / -4.613% | 48.806% | 10.194% / 10.199% | 32.585% / 31.951% | 56.268% / 57.543% | `250d2ef718` |
| dyn_v9_r714_global_pit_p15_c2 | recent | 3x flat | 6.761% / 15.964% | 6.761% / 13.668% | 0.595 | 0.702 / 0.590 | 0.876 / 0.599 / -11.283% | -1.150% | 21.846% / 21.805% | 0.070% / 0.893% | -9.821% / -7.438% | `1dc223bae7` |
| dyn_v9_r714_global_pit_p15_c2 | full | 3x flat | 14.626% / 14.038% | 14.626% / 11.064% | 1.092 | 0.887 / 0.679 | 1.683 / 1.140 / -12.825% | 46.897% | 14.013% / 14.007% | 9.862% / 9.490% | 78.729% / 79.273% | `b984a34bf8` |
| dyn_v9_r714_global_pit_p15_c2 | full | 5x flat | 13.185% / 12.596% | 13.185% / 9.622% | 0.996 | 0.796 / 0.588 | 1.526 / 0.983 / -13.409% | 46.925% | 14.027% / 14.020% | 9.554% / 9.194% | 79.336% / 79.867% | `d18beb77a5` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | f1 | 2x flat | 8.956% / 14.216% | 8.956% / 10.983% | 0.756 | 1.105 / 0.821 | 1.111 / 1.140 / -7.859% | 51.606% | 11.892% / 11.920% | 50.280% / 49.276% | 57.190% / 57.830% | `9ae7e8a50e` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | f2 | 2x flat | 11.048% / 23.299% | 11.048% / 20.976% | 1.015 | 2.737 / 2.431 | 1.599 / 1.259 / -8.776% | 62.903% | 8.486% / 8.482% | 65.203% / 63.814% | 61.588% / 62.160% | `756e3208b9` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | f3 | 2x flat | 37.709% / 20.710% | 37.709% / 16.914% | 1.967 | 1.487 / 1.178 | 3.345 / 3.725 / -10.123% | 69.693% | 10.415% / 10.436% | 63.681% / 62.194% | 65.924% / 66.542% | `6fd4253001` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | train | 2x flat | 24.208% / 24.943% | 24.208% / 21.911% | 1.613 | 2.190 / 1.884 | 2.698 / 2.774 / -8.727% | 65.288% | 9.961% / 9.982% | 44.119% / 42.272% | 77.690% / 77.874% | `1e5f6c76be` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | validation | 2x flat | 5.217% / -23.336% | 5.217% / -27.506% | 0.593 | -2.060 / -2.375 | 0.752 / 1.195 / -4.366% | 46.747% | 10.081% / 10.089% | 32.099% / 31.386% | 53.486% / 54.584% | `329a1cd01d` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | recent | 2x flat | 4.243% / 13.447% | 4.243% / 11.150% | 0.409 | 0.607 / 0.491 | 0.583 / 0.343 / -12.362% | 1.245% | 21.287% / 21.241% | 1.808% / 2.566% | -1.243% / 0.889% | `120377acc4` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | full | 2x flat | 15.763% / 15.175% | 15.763% / 12.201% | 1.187 | 0.986 / 0.772 | 1.834 / 1.244 / -12.670% | 47.782% | 13.569% / 13.562% | 10.186% / 9.726% | 78.400% / 78.798% | `682fad52f4` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | train | 3x flat | 23.430% / 24.165% | 23.430% / 21.133% | 1.568 | 2.128 / 1.822 | 2.617 / 2.674 / -8.763% | 65.305% | 9.955% / 9.976% | 43.685% / 41.853% | 77.930% / 78.114% | `78e2c646e6` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | validation | 3x flat | 4.453% / -24.100% | 4.453% / -28.269% | 0.513 | -2.129 / -2.444 | 0.649 / 1.017 / -4.378% | 46.789% | 10.092% / 10.099% | 31.779% / 31.074% | 54.092% / 55.196% | `72feafbcfd` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | recent | 3x flat | 3.557% / 12.761% | 3.557% / 10.464% | 0.353 | 0.575 / 0.460 | 0.502 / 0.280 / -12.716% | 1.168% | 21.304% / 21.259% | 1.545% / 2.305% | -0.968% / 1.168% | `39cf8982f2` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | full | 3x flat | 15.044% / 14.456% | 15.044% / 11.481% | 1.139 | 0.939 / 0.725 | 1.756 / 1.160 / -12.965% | 47.746% | 13.575% / 13.568% | 10.002% / 9.550% | 78.652% / 79.045% | `c39ef36046` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | full | 5x flat | 13.554% / 12.966% | 13.554% / 9.992% | 1.038 | 0.843 / 0.629 | 1.592 / 0.988 / -13.723% | 47.799% | 13.578% / 13.571% | 9.702% / 9.262% | 79.320% / 79.700% | `9b5c406de2` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | f1 | 2x flat | 8.387% / 13.647% | 8.387% / 10.414% | 0.728 | 1.072 / 0.785 | 1.068 / 1.003 / -8.359% | 51.051% | 11.734% / 11.763% | 48.479% / 47.510% | 56.009% / 56.635% | `a5cc51d949` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | f2 | 2x flat | 11.257% / 23.508% | 11.257% / 21.185% | 0.999 | 2.807 / 2.494 | 1.572 / 1.131 / -9.958% | 65.917% | 8.358% / 8.359% | 68.599% / 67.310% | 63.755% / 64.469% | `1f5b1e1097` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | f3 | 2x flat | 42.473% / 25.475% | 42.473% / 21.679% | 2.089 | 2.028 / 1.685 | 3.708 / 3.767 / -11.275% | 74.568% | 9.371% / 9.380% | 69.772% / 68.143% | 67.824% / 68.460% | `afe30a9aa6` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | train | 2x flat | 22.606% / 23.340% | 22.606% / 20.308% | 1.501 | 2.095 / 1.785 | 2.472 / 1.824 / -12.394% | 66.661% | 9.808% / 9.826% | 45.847% / 43.971% | 79.639% / 79.860% | `c48053d44a` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | validation | 2x flat | 1.625% / -26.928% | 1.625% / -31.098% | 0.212 | -2.446 / -2.767 | 0.266 / 0.332 / -4.892% | 50.138% | 9.883% / 9.894% | 32.967% / 32.054% | 59.873% / 60.786% | `af909a4cf5` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | recent | 2x flat | 4.893% / 14.097% | 4.893% / 11.801% | 0.466 | 0.629 / 0.514 | 0.663 / 0.395 / -12.384% | -0.730% | 21.497% / 21.451% | 0.041% / 0.749% | -7.139% / -5.112% | `c3eba8bc09` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | full | 2x flat | 14.155% / 13.567% | 14.155% / 10.593% | 1.072 | 0.895 / 0.678 | 1.647 / 0.996 / -14.215% | 49.029% | 13.391% / 13.386% | 10.564% / 10.160% | 80.439% / 80.944% | `f06c016f82` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | train | 3x flat | 21.842% / 22.576% | 21.842% / 19.544% | 1.457 | 2.030 / 1.721 | 2.394 / 1.734 / -12.599% | 66.633% | 9.811% / 9.829% | 45.354% / 43.493% | 79.838% / 80.057% | `96d38e1692` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | validation | 3x flat | 0.816% / -27.737% | 0.816% / -31.907% | 0.132 | -2.521 / -2.840 | 0.164 / 0.165 / -4.952% | 50.003% | 9.909% / 9.920% | 32.436% / 31.538% | 60.260% / 61.177% | `8de5e1a1ca` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | recent | 3x flat | 4.133% / 13.337% | 4.133% / 11.041% | 0.405 | 0.595 / 0.481 | 0.574 / 0.326 / -12.669% | -0.721% | 21.483% / 21.437% | -0.187% / 0.522% | -6.669% / -4.647% | `022eb8f4f3` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | full | 3x flat | 13.458% / 12.870% | 13.458% / 9.896% | 1.025 | 0.849 / 0.632 | 1.571 / 0.928 / -14.508% | 48.963% | 13.404% / 13.399% | 10.364% / 9.966% | 80.641% / 81.138% | `8d420a2b3e` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | full | 5x flat | 11.995% / 11.407% | 11.995% / 8.433% | 0.925 | 0.752 / 0.535 | 1.410 / 0.792 / -15.150% | 49.037% | 13.409% / 13.404% | 10.059% / 9.671% | 81.254% / 81.736% | `109e676b16` |
| dyn_v9_r714_global_p10_c3 | full | 2x statutory | 16.947% / 16.359% | 16.947% / 13.385% | 1.246 | 0.951 / 0.760 | 1.912 / 1.133 / -14.956% | 41.261% | 15.160% / 15.154% | 8.606% / 8.211% | 73.558% / 73.993% | `f90efb5362` |
| dyn_v9_r714_global_pit_p15_c2 | full | 2x statutory | 15.319% / 14.731% | 15.319% / 11.756% | 1.138 | 0.929 / 0.722 | 1.758 / 1.241 / -12.339% | 46.873% | 14.013% / 14.007% | 10.011% / 9.631% | 78.432% / 78.980% | `a8d085cc18` |
| dyn_v9_r714_half_neutral_pit_p15_c2 | full | 2x statutory | 15.672% / 15.084% | 15.672% / 12.110% | 1.181 | 0.980 / 0.766 | 1.824 / 1.236 / -12.680% | 47.760% | 13.569% / 13.563% | 10.161% / 9.702% | 78.429% / 78.825% | `c9c8df5610` |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | full | 2x statutory | 14.127% / 13.539% | 14.127% / 10.564% | 1.069 | 0.894 / 0.676 | 1.643 / 0.995 / -14.199% | 49.074% | 13.392% / 13.387% | 10.558% / 10.154% | 80.452% / 80.956% | `44581008aa` |

## 2025–2026 OOS Excess

| Variant | OOS period | 000300 total / annualized excess | H00300 total / annualized excess |
|---|---|---:|---:|
| dyn_v9_r714_global_p10_c3 | combined_2025_01_01_to_2026_11_05 | 0.831% / 0.462% | -4.408% / -2.424% |
| dyn_v9_r714_global_p10_c3 | validation_2025_01_01_to_2025_10_13 | -14.675% / -20.523% | -17.443% / -24.502% |
| dyn_v9_r714_global_p10_c3 | recent_2025_10_14_to_2026_11_05 | 13.687% / 13.381% | 11.377% / 11.119% |
| dyn_v9_r714_global_pit_p15_c2 | combined_2025_01_01_to_2026_11_05 | 7.013% / 3.850% | 1.774% / 0.963% |
| dyn_v9_r714_global_pit_p15_c2 | validation_2025_01_01_to_2025_10_13 | -11.500% / -16.167% | -14.268% / -20.145% |
| dyn_v9_r714_global_pit_p15_c2 | recent_2025_10_14_to_2026_11_05 | 16.447% / 16.073% | 14.137% / 13.812% |
| dyn_v9_r714_half_neutral_pit_p15_c2 | combined_2025_01_01_to_2026_11_05 | 3.850% / 2.127% | -1.389% / -0.759% |
| dyn_v9_r714_half_neutral_pit_p15_c2 | validation_2025_01_01_to_2025_10_13 | -13.796% / -19.322% | -16.564% / -23.300% |
| dyn_v9_r714_half_neutral_pit_p15_c2 | recent_2025_10_14_to_2026_11_05 | 15.738% / 15.382% | 13.428% / 13.120% |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | combined_2025_01_01_to_2026_11_05 | 0.845% / 0.470% | -4.394% / -2.416% |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | validation_2025_01_01_to_2025_10_13 | -12.745% / -17.881% | -15.513% / -21.859% |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | recent_2025_10_14_to_2026_11_05 | 11.785% / 11.524% | 9.475% / 9.262% |

## Statutory Stamp-Tax Delta

| Variant | Statutory vs flat full-window 2x total-return delta | Annualized delta |
|---|---:|---:|
| dyn_v9_r714_global_p10_c3 | -0.707% | -0.097% |
| dyn_v9_r714_global_pit_p15_c2 | -0.406% | -0.058% |
| dyn_v9_r714_half_neutral_pit_p15_c2 | -0.640% | -0.091% |
| dyn_v9_r714_at_half_neutral_pit_p15_c2 | -0.192% | -0.029% |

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
- Asset turnover uses only four consecutive single-quarter revenue observations and current/lag-four balance-sheet assets; announcement-aware factor events become usable on the following day, and missing turnover stays null.
- Banks and non-bank financials retain the unadjusted static13_cq score in the turnover candidate because their turnover factor is set to null before ranking.
- The H00300 total-return series is the official-index snapshot used by R798; it does not model index methodology or constituent-weight history beyond that source.
- The synthetic GBM suite validates portfolio mechanics and cost sensitivity, not real-market alpha or future performance.
- The turnover tilt is a preregistered research score transform only; no factor is registered or activated, and no orders, paper target, or production behavior are enabled.
