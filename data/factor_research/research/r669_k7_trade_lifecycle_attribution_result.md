# R669 K7 交易生命周期归因

> `derived_analysis_only`；恰好四次非证据 replay；新正式回测和 run_id 均为 0。
> 仅解释历史路径，不重新选参，不晋升；active=null，无订单、采集或定时任务。

## 总体交易画像

| variant | window | trades | net PnL | win rate | 逐笔净额PF | avg win/loss | winner duration | loser duration |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| p10_c3 | full | 209 | 1,383,376.03 | 64.59% | 2.61 | 1.43 | 55.03 | 46.84 |
| p10_c3 | validation | 40 | 131,300.81 | 65.00% | 3.16 | 1.70 | 48.08 | 42.14 |
| p15_c3 | full | 314 | 1,230,859.95 | 60.19% | 2.53 | 1.67 | 53.91 | 48.66 |
| p15_c3 | validation | 62 | 160,484.26 | 62.90% | 3.15 | 1.86 | 47.33 | 39.70 |

## 正贡献集中度

| variant | window | dimension | top1 | top3 | top5 | HHI |
|---|---|---|---:|---:|---:|---:|
| p10_c3 | full | symbol | 5.56% | 15.94% | 24.07% | 0.0281 |
| p10_c3 | full | industry | 26.12% | 63.24% | 78.75% | 0.1671 |
| p10_c3 | validation | symbol | 20.42% | 45.41% | 63.27% | 0.1045 |
| p10_c3 | validation | industry | 30.65% | 81.50% | 91.90% | 0.2318 |
| p15_c3 | full | symbol | 4.60% | 12.31% | 18.85% | 0.0206 |
| p15_c3 | full | industry | 28.08% | 54.15% | 66.36% | 0.1356 |
| p15_c3 | validation | symbol | 11.63% | 29.47% | 43.02% | 0.0598 |
| p15_c3 | validation | industry | 29.42% | 63.58% | 84.71% | 0.1794 |

## p10 到 p15 交易集合差分

### full

- counts：`{'p10': 209, 'p15': 314, 'common': 70, 'added': 244, 'removed': 139}`；净 PnL 差 `-152,516.08`。
- added：trades=244，net=877,906.95，PF=2.37。
- removed：trades=139，net=827,925.04，PF=2.38。
- 成本已含于 PnL；entry-value turnover 只是代理，不宣称独立成本或可交易替代曲线。

### validation

- counts：`{'p10': 40, 'p15': 62, 'common': 30, 'added': 32, 'removed': 10}`；净 PnL 差 `29,183.45`。
- added：trades=32，net=87,601.05，PF=2.98。
- removed：trades=10，net=21,116.49，PF=2.44。
- 成本已含于 PnL；entry-value turnover 只是代理，不宣称独立成本或可交易替代曲线。

## 边界

- duration 为经过交易日计数，建仓日计数为零；不是自然日。
- LOO 只扣除会计 PnL，不生成组合收益路径，也不证明因果。
- validation 只披露失效来源，不回选。月度、单窗回撤、bootstrap 和集中度不单独否决。

### 已知限制

- R669 is derived_analysis_only, not project_formal, independent OOS or a production strategy claim.
- The fixed current 283-member HS300 universe has survivorship bias; historical_pit_claim=false and cutoff=2026-11-05.
- Exactly four p10/p15 full/validation 2x non-evidence replays are used; train/recent and other cost/position grids are not attributed.
- pnl_amount is net of buy/sell fees and slippage in the matrix path. Standalone fee, tax and slippage components are not separately recoverable from trade rows.
- duration counts elapsed trading sessions: entry day initializes zero and cannot exit; next-session exit has duration=1. Calendar-day durations are not inferred.
- LOO is accounting-only subtraction of realized net trade PnL, not a tradable replacement equity curve or causal alpha estimate.
- Stable-key matching of p10/p15 trades does not prove equal capital weights, cash timing or identical holding paths.
- Positive-contribution HHI and LOO describe concentration, not automatic rejection; monthly, MDD, bootstrap and concentration are not standalone vetoes.
- Validation is descriptive only. Full, validation or recent results cannot reselect parameters or promote a factor.
- No network collection, synchronization, scheduled task, order, paper target, active version or production enablement is created.

### 负知识

- R662--R668 have not established a new train-only cross-sectional increment; R669 does not relabel full/recent returns as confirmation.
- R668 revenue-growth raw/residual train increments were negative on average and are not reselected by this attribution.
- ret_skew_20d low remains only a low-confidence reserve; no weight/horizon grid is authorized by R669.
- Rejected, weak and redundant factors remain eligible for separately preregistered reverse, reduced-weight, residual or state reuse.
- Trade-level attribution cannot distinguish selection from execution causally without a new, separately preregistered controlled experiment.

- 生成时间：`2026-12-11T17:14:02+08:00`
