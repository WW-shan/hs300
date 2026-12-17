# R760 40 日低特质波动固定降权结果

R760 已发布至 ResearchLedger `lr_552822b627765dcc014ddf86`，类型为 `diagnostic_simulation`，结论为 `diagnostic_only`。按[冻结方案](2026-12-17-r760-idio-vol-40d-downweight-plan.md)在 R714 `static13_cq` 当前对照上运行 24 条正式路径；全部经过共享 `run_with_evidence`、证据 guard、manifest/SHA、运行时绑定和对照分数核对。没有联网采集、定时任务、组合激活、订单、杠杆或做空；固定 283 股、历史截止 2026-11-05，`active_version=null`。

## 定义与诊断

仅把 `ext_alt_hs300_idio_vol_40d_low` 的核心权重从 1.0 固定降到 0.75，其余 12 项核心保持 1.0，现金质量仍按 0.25 残差化。24 条路径均由 R753 的共享核心加权与现金质量残差逻辑生成；基线重建误差为零。

## 结果

| 组合 | 窗口 | 年化差 | 超额差 | 回撤差 | Sharpe 差 |
| --- | --- | ---: | ---: | ---: | ---: |
| R760 | train | −2.06% | −2.05% | +0.10% | −0.11 |
| R760 | validation | −2.34% | −2.18% | +0.23% | −0.17 |
| R760 | full | −1.53% | −1.55% | +0.37% | −0.10 |

full 2x 候选年化 17.57%、最大回撤 −15.22%；R714 对照 19.11%、−15.59%。降权只带来约 0.37pp 的回撤收窄，却牺牲 1.53pp 年化收益，训练和验证也均退步。该固定降权不成立，不再尝试 0.5、0.9 等权重变体。

## 标准验证与限制

标准验证为 `standard_validation v1`：GBM 不适用、参数 MC `fixed_frozen`；固定权重方案没有参数搜索。结果保留为历史负知识，不激活组合、不修改观察集 v4，也不把验证期或近期称为独立 OOS。

R715 的训练/全期冲突证据仍有效；R760 说明“全期剔除改善”不能直接等价为“保留因子但降权改善”，后续若继续该机制，必须提出新的经济或执行依据，而不是继续调权。

## 证据

- [冻结方案](2026-12-17-r760-idio-vol-40d-downweight-plan.md)。
- [预注册](../../data/factor_research/research/r760_idio_vol_40d_downweight_preregistration.json)。
- [结果 JSON](../../data/factor_research/research/r760_idio_vol_40d_downweight_result.json)与[结果 Markdown](../../data/factor_research/research/r760_idio_vol_40d_downweight_result.md)。
