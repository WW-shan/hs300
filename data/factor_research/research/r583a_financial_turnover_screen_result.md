# R583A 财务周转率与质押因子筛查（窗口化修订）

> statistical_screen；不产生任何组合收益结论；`active_version=null`。

## 数据完整性

- v4 数据集：`data/ext_data/alt_hs300_v4_2026_12_04`
- 隔离清单（全部声明）：date=2026-10-15, date=2026-10-16, date=2026-10-19, date=2026-10-20, date=2026-10-21, date=2026-10-22
- 直接丢弃：date=2026-10-15（非交易日）
- 全市场快照按 r526 PIT 横截面归一：2026-10-16, 2026-10-19, 2026-10-20, 2026-10-21, 2026-10-22

## 覆盖率变化

| 因子 | R581 覆盖率 | R583A v4 覆盖率 | 变化 |
| --- | ---: | ---: | ---: |
| `ext_alt_hs300_pledge_ratio_low` | 22.57% | 24.01% | +1.44% |
| `inventory_turnover_ttm` | 64.69% | 80.13% | +15.44% |
| `receivable_turnover_ttm` | 71.41% | 88.46% | +17.05% |

## 3 个候选

| 因子 | 源字段 | 覆盖率 | 有效日期 | train IC | validation IC | recent IC | 增量Δ | 增量p | q | stable7 corr | 判定 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `ext_alt_hs300_pledge_ratio_low` | `pledge_ratio_low` | 24.01% | 483 | 0.01837 | 0.041307 | 0.017098 | -0.000846 | 0.81976326 | 0.86213832 | 0.137996 | reject |
| `inventory_turnover_ttm` | `inventory_turnover_ttm` | 80.13% | 1093 | 0.031618 | -0.012196 | 0.029116 | 0.003593 | 0.2560203 | 0.7680609 | 0.271776 | reject |
| `receivable_turnover_ttm` | `receivable_turnover_ttm` | 88.46% | 1093 | 0.001391 | 0.01909 | -0.007642 | -0.000929 | 0.86213832 | 0.86213832 | 0.109105 | reject |

## 入选与缺口

- finalists：无
- rejected：3 个（已写入负知识）
- data gaps：ext_alt_hs300_pledge_ratio_low

## 边界

- Historical constituent and industry vintages are reconstructed project inputs, not provider publication snapshots.
- Survivorship: the r526 PIT cross-section reports a median of 248 of 300 names, and 637 of 1093 sessions fall below 250 names.
- Orientation for every candidate is fixed from the training window only; validation and recent windows are strictly out-of-sample.
- The five full-market snapshot dates are universe-normalised to the r526 PIT cross-section rather than deleted, because deleting real trading days would distort horizon=5 forward returns.
- The two turnover fields use a four-quarter cumulative-to-single-quarter reconstruction and year-ago average balances; stale announce timestamps fall back to the statutory deadline under financial_pit semantics.
- The v4 extension dataset is an internal research input; it is not an active extension configuration and does not alter production factor availability.
- Pledge source snapshots remain sparse; a coverage failure is a source-wide data gap, not a formula result.
- R583A is a windowed amendment of the already-published R583 run; the original R583 artifacts remain immutable.
- No portfolio path, transaction cost, capacity or production claim is made; this is a statistical screen only.
