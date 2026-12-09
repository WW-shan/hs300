# R651 EP 门控候选风险调整后收益审计与研究因子集登记

## 1. 结论

- 研究类型：`attribution`；结论：`watch_only`。
- 首选候选：`ep_k6w15`（R645 K6 / w1.5（首选））。
- 主评价按风险调整后超额联合展示：年化超额、excess Sharpe、Calmar、平均盈亏比、profit factor 与 MDD；不设月度盈利硬门槛。
- 月度正负、最差月、time_concentrated 与 portfolio_gate 均只作诊断，不单独否决。
- 新因子集仅 watch/research-only，`active_version=null`，不生成订单或生产启用。

### 1.1 K6/w1.5 主画像

| 窗口/成本 | 年化绝对 | 年化超额 | 累计超额 | Sharpe | 超额Sharpe | Sortino | Calmar | MDD | 盈亏比 | ProfitFactor | 胜率 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| full 2x | 19.22% | 18.91% | 111.82% | 1.24 | 1.19 | 1.94 | 0.97 | -19.90% | 2.01 | 2.34 | 57.62% |
| full 3x | 18.43% | 18.10% | 105.66% | 1.20 | 1.14 | 1.86 | 0.91 | -20.33% | 2.05 | 2.26 | 56.19% |
| full 5x | 16.81% | 16.47% | 93.61% | 1.11 | 1.04 | 1.71 | 0.79 | -21.24% | 2.01 | 2.10 | 54.76% |
| train 2x | 32.66% | 33.18% | 108.93% | 1.79 | 2.43 | 2.98 | 3.29 | -9.94% | 2.26 | 3.83 | 64.29% |
| validation 2x | 23.63% | 0.27% | 0.20% | 1.92 | -0.35 | 2.82 | 4.83 | -4.89% | 2.38 | 5.02 | 68.29% |
| recent 2x | -1.69% | 7.50% | 7.65% | -0.08 | 0.33 | -0.12 | -0.11 | -15.83% | 1.14 | 0.90 | 45.28% |

## 2. 候选全窗 2x / 3x / 5x 对比

| 候选 | 成本 | 年化绝对 | 年化超额 | 超额Sharpe | Calmar | 盈亏比 | ProfitFactor | MDD | 下行捕获 | 上行捕获 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R630 static13 / static_equal | 2x | 15.29% | 14.93% | 0.89 | 0.95 | 1.87 | 2.13 | -16.08% | 0.35 | 0.49 |
| R630 static13 / static_equal | 3x | 14.56% | 14.20% | 0.85 | 0.88 | 1.88 | 2.06 | -16.53% | 0.35 | 0.49 |
| R630 static13 / static_equal | 5x | 13.10% | 12.71% | 0.76 | 0.75 | 1.78 | 1.91 | -17.51% | 0.35 | 0.48 |
| R630 conditional_equal | 2x | 15.22% | 14.87% | 0.98 | 1.01 | 1.80 | 2.03 | -15.07% | 0.41 | 0.56 |
| R630 conditional_equal | 3x | 14.39% | 14.03% | 0.93 | 0.92 | 1.76 | 1.96 | -15.66% | 0.42 | 0.55 |
| R630 conditional_equal | 5x | 12.83% | 12.45% | 0.82 | 0.77 | 1.80 | 1.82 | -16.56% | 0.42 | 0.55 |
| R644 B_K6 | 2x | 16.72% | 16.38% | 1.06 | 0.85 | 1.87 | 2.20 | -19.77% | 0.40 | 0.56 |
| R644 B_K6 | 3x | 15.94% | 15.59% | 1.01 | 0.79 | 1.87 | 2.12 | -20.20% | 0.41 | 0.56 |
| R644 B_K6 | 5x | 14.37% | 14.00% | 0.91 | 0.68 | 1.80 | 1.97 | -21.12% | 0.41 | 0.55 |
| R645 K6 / w1.5（首选） | 2x | 19.22% | 18.91% | 1.19 | 0.97 | 2.01 | 2.34 | -19.90% | 0.39 | 0.57 |
| R645 K6 / w1.5（首选） | 3x | 18.43% | 18.10% | 1.14 | 0.91 | 2.05 | 2.26 | -20.33% | 0.39 | 0.56 |
| R645 K6 / w1.5（首选） | 5x | 16.81% | 16.47% | 1.04 | 0.79 | 2.01 | 2.10 | -21.24% | 0.40 | 0.56 |
| R648B cash_quality K6 / w1.5 | 2x | 17.48% | 17.15% | 1.10 | 1.08 | 1.95 | 2.32 | -16.21% | 0.42 | 0.58 |
| R648B cash_quality K6 / w1.5 | 3x | 16.71% | 16.37% | 1.05 | 1.02 | 1.95 | 2.24 | -16.44% | 0.42 | 0.58 |
| R648B cash_quality K6 / w1.5 | 5x | 15.14% | 14.78% | 0.95 | 0.89 | 1.84 | 2.08 | -17.01% | 0.43 | 0.57 |

## 3. 2x 分窗口对比

| 候选 | 窗口 | 年化绝对 | 年化超额 | 超额Sharpe | Sortino | Calmar | 盈亏比 | MDD | 最差日 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R630 static13 / static_equal | full | 15.29% | 14.93% | 0.89 | 1.65 | 0.95 | 1.87 | -16.08% | -5.97% |
| R630 static13 / static_equal | train | 26.06% | 26.62% | 2.01 | 2.64 | 1.95 | 2.12 | -13.37% | -5.97% |
| R630 static13 / static_equal | validation | 8.22% | -14.35% | -1.74 | 0.97 | 1.34 | 1.33 | -6.13% | -5.24% |
| R630 static13 / static_equal | recent | -1.98% | 7.21% | 0.31 | -0.14 | -0.13 | 0.89 | -15.49% | -2.65% |
| R630 conditional_equal | full | 15.22% | 14.87% | 0.98 | 1.59 | 1.01 | 1.80 | -15.07% | -8.29% |
| R630 conditional_equal | train | 23.83% | 24.39% | 2.03 | 2.28 | 2.31 | 2.22 | -10.32% | -8.29% |
| R630 conditional_equal | validation | 18.01% | -5.07% | -0.74 | 2.24 | 3.27 | 2.09 | -5.50% | -3.36% |
| R630 conditional_equal | recent | -2.28% | 6.91% | 0.31 | -0.19 | -0.13 | 1.13 | -17.43% | -3.63% |
| R644 B_K6 | full | 16.72% | 16.38% | 1.06 | 1.73 | 0.85 | 1.87 | -19.77% | -8.24% |
| R644 B_K6 | train | 28.39% | 28.93% | 2.25 | 2.67 | 2.46 | 2.13 | -11.53% | -8.24% |
| R644 B_K6 | validation | 23.63% | 0.27% | -0.35 | 2.82 | 4.83 | 2.38 | -4.89% | -3.36% |
| R644 B_K6 | recent | 0.12% | 9.31% | 0.42 | 0.10 | 0.01 | 1.24 | -14.32% | -2.22% |
| R645 K6 / w1.5（首选） | full | 19.22% | 18.91% | 1.19 | 1.94 | 0.97 | 2.01 | -19.90% | -8.47% |
| R645 K6 / w1.5（首选） | train | 32.66% | 33.18% | 2.43 | 2.98 | 3.29 | 2.26 | -9.94% | -8.47% |
| R645 K6 / w1.5（首选） | validation | 23.63% | 0.27% | -0.35 | 2.82 | 4.83 | 2.38 | -4.89% | -3.36% |
| R645 K6 / w1.5（首选） | recent | -1.69% | 7.50% | 0.33 | -0.12 | -0.11 | 1.14 | -15.83% | -2.36% |
| R648B cash_quality K6 / w1.5 | full | 17.48% | 17.15% | 1.10 | 1.79 | 1.08 | 1.95 | -16.21% | -8.37% |
| R648B cash_quality K6 / w1.5 | train | 28.89% | 29.43% | 2.26 | 2.66 | 2.90 | 2.32 | -9.97% | -8.37% |
| R648B cash_quality K6 / w1.5 | validation | 19.90% | -3.27% | -0.60 | 2.46 | 4.08 | 2.22 | -4.88% | -3.36% |
| R648B cash_quality K6 / w1.5 | recent | -1.64% | 7.54% | 0.35 | -0.10 | -0.11 | 1.46 | -14.89% | -3.80% |

## 4. 相对 static13 的组合增量（2x，候选减 baseline）

| 候选 | 窗口 | 年化绝对Δ | 年化超额Δ | 超额SharpeΔ | CalmarΔ | 盈亏比Δ | MDDΔ |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R630 conditional_equal | full | -0.06% | -0.06% | 0.090 | 0.060 | -0.078 | 1.01% |
| R630 conditional_equal | train | -2.24% | -2.23% | 0.016 | 0.359 | 0.095 | 3.05% |
| R630 conditional_equal | validation | 9.79% | 9.27% | 1.000 | 1.934 | 0.761 | 0.63% |
| R630 conditional_equal | recent | -0.30% | -0.30% | -0.005 | -0.003 | 0.243 | -1.94% |
| R644 B_K6 | full | 1.43% | 1.45% | 0.167 | -0.105 | 0.000 | -3.69% |
| R644 B_K6 | train | 2.32% | 2.31% | 0.234 | 0.513 | 0.004 | 1.84% |
| R644 B_K6 | validation | 15.41% | 14.62% | 1.390 | 3.491 | 1.044 | 1.24% |
| R644 B_K6 | recent | 2.10% | 2.10% | 0.107 | 0.136 | 0.357 | 1.16% |
| R645 K6 / w1.5（首选） | full | 3.94% | 3.98% | 0.296 | 0.016 | 0.137 | -3.82% |
| R645 K6 / w1.5（首选） | train | 6.59% | 6.57% | 0.419 | 1.337 | 0.134 | 3.43% |
| R645 K6 / w1.5（首选） | validation | 15.41% | 14.62% | 1.390 | 3.491 | 1.044 | 1.24% |
| R645 K6 / w1.5（首选） | recent | 0.29% | 0.29% | 0.017 | 0.021 | 0.252 | -0.34% |
| R648B cash_quality K6 / w1.5 | full | 2.19% | 2.22% | 0.212 | 0.128 | 0.080 | -0.13% |
| R648B cash_quality K6 / w1.5 | train | 2.83% | 2.82% | 0.248 | 0.949 | 0.198 | 3.40% |
| R648B cash_quality K6 / w1.5 | validation | 11.69% | 11.08% | 1.141 | 2.736 | 0.886 | 1.25% |
| R648B cash_quality K6 / w1.5 | recent | 0.33% | 0.33% | 0.038 | 0.017 | 0.572 | 0.60% |

## 5. portfolio_gate 既有容差诊断

- 以下调用 `incremental.portfolio_gate` 的既有默认：return 1pp、Sharpe 0.05、MDD 2pp。
- 该结果是诊断，不是 R651 新硬门禁；`pass=false` 不会否决因子。

| 候选 | 诊断状态 | full2x年化Δ | recent2x累计Δ | 未过检查 |
| --- | --- | --- | --- | --- |
| R630 conditional_equal | diagnostic_fail | -0.06% | -0.31% | not_simultaneously_worse_full_and_recent |
| R644 B_K6 | diagnostic_fail | 1.43% | 2.15% | full_drawdown_within_tolerance |
| R645 K6 / w1.5（首选） | diagnostic_fail | 3.94% | 0.29% | full_drawdown_within_tolerance |
| R648B cash_quality K6 / w1.5 | pass | 2.19% | 0.34% | none |

## 6. 月度与时间集中度（仅诊断，不否决）

| 候选 | validation正超额月 | 正值比例 | 最佳超额月 | 最差超额月 | 最差策略月 | top2集中度 | time_concentrated诊断 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R630 static13 / static_equal | 5/10 | 50.00% | 3.40% | -6.22% | -3.41% | 0.733 | yes |
| R630 conditional_equal | 6/10 | 60.00% | 3.46% | -7.12% | -3.92% | 0.494 | no |
| R644 B_K6 | 6/10 | 60.00% | 4.69% | -6.81% | -3.61% | 0.502 | no |
| R645 K6 / w1.5（首选） | 6/10 | 60.00% | 4.69% | -6.81% | -3.61% | 0.502 | no |
| R648B cash_quality K6 / w1.5 | 6/10 | 60.00% | 3.46% | -6.58% | -3.38% | 0.476 | no |
- R646/R647 的 `time_concentrated` 保留原分类，但按用户 2026-12-09 规范只作风险披露。
- 月度正超额比例、最差月与集中度均不进入 R651 否决条件。

## 7. research-only 因子集登记

- set_id：`research_ep_gated_v1`；version：`v1`。
- 版本文件：`data/factor_research/sets/research_ep_gated_v1/versions/v0001.json`；文件 SHA-256：`7403fc541694c25a0d86d7125438608a4ffabab95a891e6f6522297a31f8322d`。
- content_sha256：`sha256:fa25ba4dd63e7ca2a420950b6fb7997ae3397e6af1e65f00fd4761472878bd46`。
- state：`watch`；active_version：`None`；watch_version：`1`。
- 成员：`uf_ep_roe_pb`，role=`alpha`，membership_status=`watch`，direction=`high`，weight=`1.5`，research_only=`True`。
- strategy-layer rule：`ep_k6_threshold`；K=6 阈值未伪装成静态因子权重。
- ledger：set version `lr_c4c397852b87e1c8bf3fff57`；set head `lr_5ebcb0359d7073f6ee5949d1`。
- `uf_cash_quality` 与 `log_amount` 未登记为 active；cash_quality 的泛化失败如实保留在负知识中。

## 8. 曲线与源结果核对

- 曲线重建：45/45，curve SHA-256 全部匹配：True。
- 运行前后 backtest manifest：4959 → 4959；新增 0。
- 使用源 manifest 引用：177。

### 8.1 45 条曲线哈希

| 候选 | 窗口 | 成本 | run_id | manifest sha256 | curve sha256 |
| --- | --- | --- | --- | --- | --- |
| bk6 | full | 2x | `0b7ecbed82` | `d832eacffe74603a85b9edd5cc26f0fc6a7f16e911719b6e8b7141ce11f311c7` | `66f9b525956bbb1507a68112b7da2d6a6abe02d79636e8327ccbf34d9b0fae47` |
| bk6 | full | 3x | `01c628ce23` | `ef3910f4696220c53a8d737c3b2a1d86bc0714c119c92c23f8c14a7c473fbeb9` | `eb0e7b238016e96d129aea85a4c6c5b49a389b310cdc52a3615f0e1af4502e92` |
| bk6 | full | 5x | `28cc76844c` | `a3b2398a68149f4bd1a43b8a4c754a76af9ad1fd091cc6cecc741a20101c31fa` | `df1e25851008b3e59a86eeb60583ed6fc6d814d512916b8eb6f9efba9c35ec1d` |
| bk6 | recent | 2x | `e67040336a` | `b19f67dca0d56d98d339d448b46c92be476a2503530e28779718e1c62ba89cd6` | `b3ea726cfed47c426c6052313464399176025d3461c1e863b03fbeeb3540a362` |
| bk6 | recent | 3x | `2326e5b5e5` | `d8af7f01542732ce2b029f945a80113d44e593b91406c37b958b670547155e2d` | `f9530c8a74688e6e1572889f69ad6a821f8898d720bd48398ff66edc1708a5cd` |
| bk6 | train | 2x | `a947898f97` | `03da64abc3a6d307da8d3bbd0a8a519fd2c161b9e04c0ac654c12cfed7548c62` | `f299710d970615a3ab05f2788c0af34888c1a8b54a0bce98a26a081986ab1f96` |
| bk6 | train | 3x | `f09ba02894` | `7cd61ac6d0385d026aa01a43c796ea744f4c745c35b89e41312889d39427b350` | `d8d519cfd71952a86384e92ac3328d174bdf0cfde6674b4e112e6fca6f60d0b8` |
| bk6 | validation | 2x | `dfc884be0c` | `eddb614a79893f1f208388a77535e8cc6c5c95f8baaf939f8ea7afa63996cea1` | `a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df` |
| bk6 | validation | 3x | `7cd53d62fe` | `e9a6206a2d49e05f0a53e67bce91da865cb48aff027ce0a5d85f3dbb324bf30a` | `97ade0c8ff46dd707bbad1185855ecbdd9161a523b27b56087beeee9bc10976a` |
| cash_quality_k6w15 | full | 2x | `2cc4dcb469` | `56fcf12990bcbe75302828725d9d64bbde7fa7687385e2e70a42dc95d52ff13c` | `7879be3fd2edba5407ad764323fd9345f9f158a085cd253d8393dd3d23230e63` |
| cash_quality_k6w15 | full | 3x | `b4845618b1` | `6765f899c31255722310c45cb5cdfb7099141123595d26ce875c9d4f22fd92f4` | `682fd9076c72ec4cf29080859da33d1fc254bc55892fc42474533613060fbfc0` |
| cash_quality_k6w15 | full | 5x | `148dc2f26e` | `a717342e17650a2fd139e21c9c075a7599c105c449b6683d8ef4d7343e580cb7` | `4df6beca214e2d7eb551ab365736354050261cad2ec75f07c1aaea368ed934b6` |
| cash_quality_k6w15 | recent | 2x | `0086e90027` | `1f366fa985e112035a8ffa7f7b9e9b24a93c20d6250fc2c36696b255a1d4deea` | `4e4a171a310f0eb4875c17b92bea129fee5793ea7e9859c130937e3ab825e3b3` |
| cash_quality_k6w15 | recent | 3x | `af0a6376b4` | `d985ed1c18f15689d768db129f88fe6cfea1a963b9ff7b1fad15de4d3adc4a70` | `a08632253090d2cfae83273b744eb8c28202d788816de498e9bbde260ec077e4` |
| cash_quality_k6w15 | train | 2x | `d85520ee7a` | `0c44f19241f618fe71dea1a4fb5c16136d7dea2c4dad7d8d8662746281a41a77` | `5ad701d55bd1f238a203f7286e7a403038bfbd228ecd5c5096ed6ed5ecda6562` |
| cash_quality_k6w15 | train | 3x | `9adce88939` | `7cc9508b2da2fe72a913e40c2945455ccafad30f31b383934b4eb95f47f12124` | `cb62ca2f10e73cc002b74b581da26d6875e3453ed7805139c79d8d6a841dd925` |
| cash_quality_k6w15 | validation | 2x | `868eb8c9a2` | `3157783ec2c6d78affc71201b736e6064ac9a1e6a03f5ed14ae1f2985bf969b1` | `8dcc2a762840b5a8621e1d68096ab1afadf13e3cf547ca14ff9686cfd9291cad` |
| cash_quality_k6w15 | validation | 3x | `c174920b71` | `101f24533998ffb126ae7a98b1d5ea7395eab56413c62fe228466f99092aa65a` | `e5689677eb261b9806e220f7cdeaa8951cf32465d99088acd2eb066f23467521` |
| conditional_equal | full | 2x | `979b63130e` | `3042ffef272b51249026d4645d30fc4394009835194a70c3cf5cef7d8f855996` | `327fe540c51e76757e8047fc64b1b09d3947b6343e1521b374e6d7a484ccaec5` |
| conditional_equal | full | 3x | `2201eec3ef` | `beaf09654fc4b46c58683b5480bbaee6ebad6d139ccd79af0c9586404fd336c5` | `a7a6d64c0259dc7c1e7b2f2f5bcd8c098c242f6be943da243ff6164581d130fa` |
| conditional_equal | full | 5x | `78db8774f2` | `02714a87b7b54af0800f644fa31b4990a197252c9467ae60697d600705af50b2` | `7f5a49499eacb44057017fec37c150f0ed14859fe0519b2b2b2d1f264e99b88e` |
| conditional_equal | recent | 2x | `7bf269fd3d` | `617ff1a507a3f77cf57e3d697c0cf37b3c63de582954b68f8354e68eea85fb11` | `45c3904ff4babf5945b82fd00f8138fed9a20faddc49cbfcf6199e4e3f7298ec` |
| conditional_equal | recent | 3x | `05a0691727` | `dfaaf7fea7573cc5d55afff6d4a69be5a7abe611d059ca3a078f1f236ebafbc1` | `de370efad4c791a2ac6245218096bc921dc266042452a8437de635d57e03ce63` |
| conditional_equal | train | 2x | `01860eb190` | `6dc9bc6cf29cd2bc72234b5ee93967b9f1978340e55441e8d52b0afa5de8c8ab` | `6201dffe559586431fd26deddb7bbd2b4fc26453813066f27f23b3cb2729ae14` |
| conditional_equal | train | 3x | `d8cb9f6418` | `4eaa7d79c81caaa64052817f1d12a188324ce168f2d03800fbccee72a29e9f7a` | `5386923cabe0782a3b77d8f8488c7cab12ca87c9d3adbabce294deba6ad6b217` |
| conditional_equal | validation | 2x | `5404ecdf4b` | `23e9e45a3e4cd6c0544fa6602582c66a24e10ef17823fc4e9c8da60c9e1552e8` | `674cdf2ed65a513eac32bafa2c4032ee55fdaaa897c24bb9ced24fa2a650c94c` |
| conditional_equal | validation | 3x | `e6d5fcb7a1` | `c016d693d91655728c4878a08b374fe253e519521c2318e38eb45350909821c8` | `2df2f6016c578e27ee08243626ac37d76cdd5f90c5f7e0748d60e192347061ce` |
| ep_k6w15 | full | 2x | `1614d2665b` | `254af3a42c08d5b19b26941da8fee7bd238a67362561326c966b25c07fe23250` | `8a967e921892d465244edbf68b357906cb2d34381010aef51210162c48919e67` |
| ep_k6w15 | full | 3x | `4ca0557606` | `d7b481d416cbeb1f20d30ef207587fa1c0ecec323f1b7ba41003dbdcdcd855ad` | `7d951bc91ccf92c6c4243085ea243be91b271eb97e96fed80c7b13e2aefaed31` |
| ep_k6w15 | full | 5x | `c020feb09c` | `25032853b3af4d1020c97d1ae1df08420e03bb9f88679ba0142d83db8a3fa19b` | `90309da3794049342e253d4721d51178389f0f3ef2e7d98edb43a019e30dd164` |
| ep_k6w15 | recent | 2x | `e613b7379a` | `eb9d00ceade0503d5cf0465572b9295e366926b6b0a52fa60fac0369999d65e3` | `9ad44a7e811fed886d119fe0bbeca561b470bee94ce86340449e11753af780e0` |
| ep_k6w15 | recent | 3x | `920b0b4cc4` | `f73ad1c5897258b85ea18d719be76bba261c4eb9b676b05b7ede0a02bf866979` | `5c71c77cf6a963cea62f75a992ee7e35e5bbb94060cca366aade72d5f3b533a4` |
| ep_k6w15 | train | 2x | `3ab68136b4` | `52ccc8abec6fe7e30c3d4b3ba83a44fb2c57cf0bae19d98201cdb0917f2b8ab9` | `8cbe69a040af04a01a6336ce42d183b15b5602db5d2aaaa7a99e0515501b9342` |
| ep_k6w15 | train | 3x | `0999f265d3` | `9fba0c8d931a818c87fcf4786296d7d0a4eef6dad1318eab7101e8e28590cff5` | `605ebd523f47dad863479cdff2743e1f25460c11a756bc28971e7f651715d579` |
| ep_k6w15 | validation | 2x | `5e805b8c21` | `62e3d51416eb78121b9ded2898a966acd354c31203944798e3649412a627cfd1` | `a4c06337e86d79a1603a51315cf9cb2b042ff4e46e1332c4c02172aaa84e83df` |
| ep_k6w15 | validation | 3x | `7d1175fe17` | `43be890574a8d6e2365dbf2b5b5035615e37e030137dfdbbbb26a054eb32bbc5` | `97ade0c8ff46dd707bbad1185855ecbdd9161a523b27b56087beeee9bc10976a` |
| static_equal | full | 2x | `475d806b37` | `66cc06821454bcccc07a114954d43a2cd47bd703d829a6cfd7e56812399365c8` | `cbf143815b6c4c6ff78d608083cea6168827098ec162e5abcb843da067c82e06` |
| static_equal | full | 3x | `c9500e9d92` | `718b186d7c26561a4da5ff5177cd922b33cfb0291f9e0a0620121ea0e8de7369` | `b70c281073a6ec98b2b01bc742f3431941413b820e02d9fb2029f911269fd6b3` |
| static_equal | full | 5x | `2299ceb030` | `2891d7284c6dec606cfc735a2b94c33220e1f527a3a75fbdfae3471d5cea7003` | `629bfbc84f5d12f984f0a5e192711a04973b8a004bb682cafe0c316e1714fff8` |
| static_equal | recent | 2x | `e924799ece` | `48cc3620c2f7483307b894dbebe7bfd0699382b3ee15cc654b985a057c16493a` | `98a42f78925d748d5c45a4f10160db7d6a1f7517a7d1914aac7ae86f16531907` |
| static_equal | recent | 3x | `f0d95c0d9c` | `b7ac7e075dfa52927fa2e75026403796401f67e034c17dc8c6b1030b1f4d7d92` | `c8dced183e798c17e57738b01da296a7f9ec4f1d37e35e5906a48067663a1b68` |
| static_equal | train | 2x | `6d5b8c5052` | `e3e229d8374cc819753b069563c46d2d1cb6b81ba48e5f53b36909d55a9b7976` | `36fce8e534c286e9b846218f2de373d15b6cee0184a918f6947f2bc261ae5fac` |
| static_equal | train | 3x | `69ad65c198` | `08880b52279f6ba23923909dda653e6e2f551bcc94695d3002d5ead322f539f9` | `712239c4c4a48b276646ea099c0a3a068b4a8fe764bae3c0fce53838b3e05026` |
| static_equal | validation | 2x | `6784310ece` | `082c9333631fc97d3d8ca994b88ab3ef0e4e2e45bb8a2860814130aba7beeddc` | `4fcd5bcf92037bb6769c51b9d8ecb3c18693ccb5724ae6600f3488159d752da4` |
| static_equal | validation | 3x | `6b3677d810` | `18642c368de7af6fb8d5d1079720c728dd3a80558ed6c7d712d0afaf1db8b418` | `f55f0395f3910b27252cc5d08dd35f3626cab4b624c04f0229bd118d97022270` |

## 9. 负知识与限制

- cash_quality K6/w1.5 的 validation 年化超额为负且未过 R648B 的 -2% 噪声底线，不能把同机制推广视为成功。
- B_K6 与 K6/w1.5 在 R646/R647 的 validation 月度/季度诊断中均被标记 time_concentrated；按用户 2026-12-09 口径该标签只披露，不单独否决。
- R651 不改变 R644/R645/R648B 的原结论、BH-FDR、gate 或参数选择。
- 没有前向 OOS，因此新因子集只能 watch/research_only，不能 active 或生产使用。
- R651 是 attribution，不是 project_formal、策略准入、前向 OOS 或生产可用证明。
- 曲线来自冻结 manifest/config 与 prepared matrix 的确定性内存重建；不调用 run_with_evidence，不写新 backtest manifest/run_id。
- R630/R644/R645/R648B 使用固定当前 HS300 成分池，存在幸存者偏差；train/validation/recent 均来自同一历史样本。
- 月度正超额比例、最差月与 time_concentrated 仅作诊断，不单独否决候选。
- portfolio_gate 仅按 incremental.portfolio_gate 既有默认容差作诊断，不是新硬门禁。
- 5x 成本仅作压力披露，不作为硬否决。
- cash_quality 的 validation 未过 R648B -2% 噪声底线，不能因同机制标签而视为泛化成功。
- 不产生 active_version、订单、纸面目标、网络采集、定时任务或生产启用。

## 10. 输出策略

- active_version：`None`。
- orders_generated：`False`。
- paper_target_generated：`False`。
- production_enabled：`False`。
