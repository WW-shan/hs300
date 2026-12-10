# R663 前置负知识审计

日期：2026-12-11
范围：R221/R232/R257、R468、R652A、R654、R655/R656、R661/R661A、R662 与 R663 计划。
性质：只读历史研究审计；未采集、未联网、未定时、未运行回测、未修改冻结结果或代码。

## 结论

R663 的方向是正确的：它明确要求“不要重复研究”，并要求在 train 内冻结方向、在 validation 只确认、在 recent 只披露。计划第 24 行也明确写了“不把 R662 三轴重新包装”。

但这句话目前只是原则，不是可执行的候选门禁。R663 若直接冻结，仍有较高概率把已经证明为负贡献的轴换一种形式再测一次。冻结前应补一张机器可核验的 prior-negative exclusion registry，并明确：

1. 经济轴不同才算新轴；raw→residual、0.10→0.05、加状态、加行业上限、换持有期、做 blend 都不算新轴。
2. R662 的 margin、industry、inventory 三轴及其 blend 不再作为 R663 新高收益候选；industry 只能作为已知的“降收益换回撤/validation”参照。
3. R661A 的 `state_candidate` 是 posthoc 负知识，不是可直接继承的候选证据。
4. 若 train 前沿全部为负，必须允许 `selected_variant=null`；不得像 R662 那样在唯一负前沿点上机械选出一个“赢家”。
5. R662R5 的 84 条原 manifest、12 条 base 和 96 次 replay 只能复用为工程/评分绑定与负知识，不能计入 R663 的新正式回测预算。

因此，本审计的判定是：**R663 计划可继续，但候选冻结前必须补足排除契约；否则不建议把它视为已经吸收了 R662 的负贡献。**

## 1. 证据身份与校验

所有带 `.sha256` 的冻结 JSON/Markdown 均逐个重算主文件哈希，并核对了 sidecar 的首个哈希值；本审计引用到的 sidecar 均匹配。没有 sidecar 的 `CONTRIBUTING.md`、`docs/research-standard.md`、研究历史文档和 R663 计划只作为流程/上下文证据，不冒充冻结研究结果。

下面表中的 hash 为完整 SHA-256；`sidecar=ok` 表示同名 `.sha256` 与主文件哈希一致。

### 1.1 主要冻结证据

| 证据 | SHA-256 | sidecar |
| --- | --- | --- |
| R221 result | `b1426e6a010cd3e7105cc8b88892e06b99c67624644acef3d22f00b013356e62` | ok |
| R221 prereg | `f229bd10b9a4474ce9a497939514990058f5171a71ba4448c02b32d9c3dac67a` | ok |
| R237 stress result | `769f641b98aee1b15698ae9f542fd42a1ddf8405c307903a0961fb0f8c580ea7` | ok |
| R239 concentration result | `726d47cc21543cbe3359a6fe9d05026f26d88cea4a9a6cc61ef4a006155ac892` | ok |
| R240 60 日持有结果 | `315ac069e2e70398271f45fb83e15eee8663b463a2a15bcac084266987526a80` | ok |
| R232 result | `7b097559f85efebad0053ddc7d9f639474495c194a5e053a1d59716f615dc3b9` | ok |
| R241 concentration result | `6861eea48ac9f2f04afe269e09ae387b24b102ba94ec66eae95414f75af0f68d` | ok |
| R257 result | `8679823ef8907616d9ad0edbf4742cccad879c3f9c520574b1223a985a12f28b` | ok |
| R257 prereg | `55ecbbcc43af708c8145ceb8dc0d55e8356029eeb950421b97864b0550bdf016` | ok |

### 1.2 R468 与营运效率旧组合

| 证据 | SHA-256 | sidecar |
| --- | --- | --- |
| R468 result | `d0dbaf93cde3873224ceef8dc535e6f0fd149ef1589bc6f075c800d883fea812` | ok |
| R468 prereg | `6cb40390fbc447dc5ea0bd75d4f3dd24840acc9dc52b3474ba1fbd2d65ce7a94` | ok |
| R469 attribution | `af2e12efea301d62cbc0788f4d4cfd0be0877e01c449fc1cb10fd28a7db18d79` | ok |
| R471 frontier reconciliation | `986f0089e2f263303700e39cf5860099287f117ba1cf3675061e2bedb1976795` | ok |
| R472 fresh-start holdout | `b79bc8adeef92a9727c0c3cfe22bb27c39c03ee89ffd1b75e5853529d86cb61f` | ok |
| R473 incremental sleeve | `79bdc9385dcb77838e521544d578635c73f751a8ae196c7b473602ff5a57634f` | ok |

### 1.3 R652–R656 因子复用、残差与状态化

| 证据 | SHA-256 | sidecar |
| --- | --- | --- |
| R652A result | `1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65` | ok |
| R652A prereg | `5c8e39078fa30ab5df8929599cf55f98afce50ac5e40e204d71d9ecd6f3e7d63` | ok |
| R654 result | `3216c9df6f72c8c8a5616f2c6e7da5ca8ff774641f3cf6c89056170ecf7a3b6f` | ok |
| R654 prereg | `2f078ed8aa69a11608d9cbf161997f78398fb7fda95d7ecc803288920e68049a` | ok |
| R655 prereg | `57a7a459baaf07262e73961c3d155475a3124095cb4778e53f69029c810b3a2d` | ok |
| R655 adapter-chain failures | `1e5b41a6b6d35a68da7720bb8716641602b27d281cc13898dc525fc5eab5d53f` | ok |
| R655 pyc recovery audit | `ec657ea473b4e74bd0095933543255d0eed85e585093cc7dfaf8444b8f141350` | ok |
| R656A attribution result | `1aa214c80d8b616e02f4d135e2d6f12333955c9c1781ad93dd37d09793540f17` | ok |
| R656A envelope result | `fc2d47f37988eb94a1dd72f493c97687daf8cda2b2cb7ebb57c728486c0f4b60` | ok |

### 1.4 R661/R661A 修订链

| 证据 | SHA-256 | sidecar |
| --- | --- | --- |
| R661 original result | `a055fc85ea985e6f9ac90aebab036e882d89b7c810fc985a9d4ec47622d43ca8` | ok |
| R661 invalidation amendment | `03088cbbd9d8d2e11fa57fa1daf412bd88e4cec49b095d413e4b28f36b1098b2` | ok |
| R661 ledger supersession amendment | `1a1eaca0a61ad337fd6e781de435a7bed6717e0594e7d925500b1f4782bd24a9` | ok |
| R661A prereg | `f89c6949a1e3ce2b5021373e642c980170e9c413beaa282578de16945235485a` | ok |
| R661A result | `972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6` | ok |
| R661A result Markdown | `04a941925596fb2422f92d7573bf613f1724b65a4088bf4ecdaced7b4764afe5` | ok |
| R661A prior-component label amendment | `85bfb757aa2a2dc4a438559e84e0b414210e293c3487c83ffd1d6a10f1fad7ff` | ok |
| R661A auction binding amendment | `e7a3eae90a593e3ca47dfaff599e5e2104663a1ae3549859cfa61cffc35f3670` | ok |

R661 → R661A 的权威替代关系在 ResearchLedger：

- 原 R661 记录：`lr_29ae38879e19df3417a20d86`，verdict `admitted_for_research`。
- supersession 记录：`lr_ebca9b2e87ab7e6d82cb82ea`，verdict `invalidated_for_r662_use`。
- 替代记录：`lr_80e1832359d1bbe501bfbef8`，R661A。
- label-only amendment：`lr_d153114e6794371fd2d9cb75`，verdict `label_only_no_result_change`。
- auction binding：`lr_4faf5117272ae52e1f8af9c9`，verdict `input_binding_only_no_result_change`。

### 1.5 R662 与 R663 计划

| 证据 | SHA-256 | sidecar |
| --- | --- | --- |
| R662R5 prereg | `dbfbd18b6fd2f6609ec1bb10b98f7f8ed5e7420ea26af050b08f85da31a965f8` | ok |
| R662R5 result | `5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3` | ok |
| R662R5 result Markdown | `208a7b94c6a902b70d3c48d57bc89cb8fbd02857eb17bb73cd451a907f03ec73` | ok |
| R662R5 ledger record | `lr_4d3c4cded3c537607500df21`，result hash 同上 | ok |
| R663 plan | `ea309e61b71de2c6e8f0d548f9cdb9f4cdef324ea98fa0e2e4c062b1fb2abb17` | 无 sidecar（计划文件） |

## 2. 可直接复用的负知识

### 2.1 R221/R232/R257：财务质量血缘与集中度

这三条线不能简单说“因子无效”。更准确的负知识是：**同样的财务质量/相对强度逻辑，在同一历史样本上继续调权重、持仓数、持有期或止损，不能把集中度和成本问题救回来。**

| 线路 | 已观察结果 | 可复用结论 |
| --- | --- | --- |
| R221 SG&A 非金融质量 | D1/D2 + G1–G8 通过；全窗年化 2.14%，Sharpe 0.206，MDD -32.97%。R237 的 3x/4x 成本与 5/10/20 持仓压力 `all_pass=false`；最差全窗年化 -10.21%，最差 MDD -40.74%。 | 不能把“原门槛全过”当成可部署结论；成本敏感性和持仓数敏感性必须先披露。 |
| R221 家族的 5 仓与 60 日救火 | R239 的五仓浓度审计 C2/C3/C4 全 false；top1/top3/top5 净收益占比 103.85%/146.49%/167.74%。R240 的 60 日持有在 11 个 G 门中 10 个失败（D1–D3 通过）。 | 不要在同一历史段用“减仓、延长持有、放宽止损”救 R221 家族；这些是已走过的失败路径。 |
| R232 SGA+OCF+毛利率复合 | 仅 G1=false；全窗年化 1.63%，Sharpe 0.1852，MDD -43.27%。R241 C2/C3/C4 全 false；top1/top3/top5 净收益占比 89.33%/222.54%/318.07%。 | 经济上“近似独立”的组件，组合后仍可能被单一股票支配；不能只凭组件低相关就重建复合。 |
| R257 质量×行业相对强度 | D1–D4/I1–I2/G1–G9 通过；全窗年化 13.03%，Sharpe 0.6676，MDD -22.85%；但 C2/C3/C4 全 false，top1/top3/top5 净收益占比 27.95%/64.08%/94.43%。validation 的 top5 净收益占比仍为 118.00%。 | 收益和统计预测性可以同时成立，但集中度仍不合格；后续只可保留为血缘/组件，不可把同一复合线重新包装成“新因子”。 |

口径限制：上述净收益占比来自两段各自从 1,000,000 名义资金起步的交易 P&L；行业分类是当前快照，不是历史 PIT。它是集中度诊断，不是复利收益归因，也不是因果结论。

按 2026-12-09 之后的研究标准，集中度不再是单一硬否决；但这里的负知识仍然有效：**若 R663 重新使用财务质量线，必须在预注册中先写清集中度与成本披露，并禁止用同一历史样本做权重/止损/持有期救火。**

### 2.2 R468：存货效率旧组合

R468 的旧配置是 `inventory_growth_minus_cogs_growth|p10|h20|e70|x30`，方向 low，10 个等权持仓、20 日持有、2x 主成本（3x/5x 为压力披露）。它的检验期数字不差：检验年化 37.81%、Sharpe 1.730、MDD -12.37%；但确认链失败：

- `validation_bootstrap_positive=false`；validation bootstrap 总收益 p05 为 -17.25%。
- `neighborhood_platform_pass=false`；邻域稳定数 0。
- `recent_total_p05_positive=false`；近一年 p05 为 -19.75%。
- R469 归因：去掉最大 10 笔盈利交易后，剩余 PnL 仅约 2.3%。
- R472 fresh-start 五相位虽全为正，但 `all_bootstrap_p05_positive=false`。
- R473 把营运效率 sleeve 加入四因子基线后，检验相对增量 -3.48pp、近一年增量 -4.30pp，训练/验证合格数为 0。

R661A 仍保留了 `inventory_growth_minus_cogs_growth` 的统计候选，但 coverage 只有 63.39%，并明确要求 no zero fill。R662 也把它作为 `coverage_limited` 复验，结果是 full 2x 年化收益 21.77%、相对 base -0.40pp，validation -5.81%、MDD -15.80%。因此：

**R468 的负知识不是“存货因子永远无效”，而是“该旧组合、旧参数、旧覆盖条件下的高收益不成立；在覆盖未补齐前，不能把 inventory_growth 当成新高收益轴，也不能用零填充或更小权重绕开 coverage_limited”。**

### 2.3 R652A：旧因子复用与残差化

R652A 的 12 个候选全部保留处置，但没有 `retain_high_return`：

- `retain_balanced=1`、`watch_stateful=11`。
- 选中的 `cash_quality_residual_w0p10` 仍未过 `validation_excess_noise_floor`：validation 超额 -4.98%，门槛 -2.00%，差 -2.98pp。
- `low_amount_residual_w0p10` 与 `log_amount_low_residual_w0p10` 的 full 指标完全相同（full 2x 年化超额 14.18%，MDD -21.91%，validation -2.19%），是同一方向轴。
- `short_term_risk_reversal_residual_w0p10`：full 2x 年化超额 12.62%，validation -2.72%，状态 `watch_stateful`。
- `merton_dd_residual_w0p10`：full 2x 年化超额 17.05%，validation -0.41%，状态 `watch_stateful`。
- `quality_value_defensive_low_raw_w0p25`：full 2x 年化超额 16.31%，validation -7.40%；残差版 full 12.84%，validation -7.31%。

`cash_quality_residual_w0p25` 后来成为 R657A/R659A 的 base：full 2x 年化 22.17%、MDD -13.21%、validation -4.90%。这条线现在是 baseline，不再是 R663 可宣称的“新信息轴”。

可复用结论：

1. **残差化不是自动 alpha。** 它可能降低相关性，但也经常降低收益；必须用组合增量证明，而不是用“相关更低”证明。
2. **low_amount、low_amount_20、log_amount 是同一轴的不同表达。** 不能换 ID 后重复入库。
3. **short_term_risk_reversal 已被 R652A 测过。** R663 计划若把“短期风险”列为新方向，必须先证明是新的经济轴或新的、预先固定的状态定义；否则应直接排除。

### 2.4 R654：EP 残差与混合

R654 的 96 条正式历史回测显示：

- b6/b7 两个底座的三折训练都选择 EP raw，而不是 EP residual 或 50/50 mix。
- EP residual 将 core 相关从 0.710 降到 0.185，但 full 2x 年化超额从 b6 的 18.91% 降到 10.24%，从 b7 的 16.86% 降到 11.82%。
- 50/50 mix 也没有超过 raw；cash-quality 0.10 混合在 validation 为 -4.98%，只保留 `watch_stateful`。

可复用结论：**正交性改善不能替代收益—风险增量；“残差/混合”只能作为预注册的少量桥点，不能成为默认复测路线。R663 如果再次使用 EP residual，必须给出与 R654 不同的、可证伪的新机制。**

### 2.5 R655/R656：状态化低成交额、Merton 与组合

R655 的预注册只允许 4 个变体：`base_ref`、`liq_breadth_low`、`merton_qvix_high`、`liq_merton_combo`；状态阈值固定为 `market_breadth_above_ma20 <= 0.50` 与 `qvix_z_252 > 0.0`，只使用 T-1 shift。

R655C–H 的适配器链在生命周期、runner 哈希、评价年化和发布语义上连续失败，R655G 的 36 条运行没有以 R655 结果发布。R656A 只读归因这 36 条 orphan manifests，得到：

| 变体 | full 2x 年化收益 | base | 收益差 | full MDD | base MDD | 状态 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `liq_breadth_low` | 15.86% | 17.19% | -1.33pp | -20.73% | -17.75% | `state_tested_not_promoted` |
| `merton_qvix_high` | 15.08% | 17.19% | -2.11pp | -19.07% | -17.75% | `state_tested_not_promoted` |
| `liq_merton_combo` | 16.03% | 17.19% | -1.16pp | -22.10% | -17.75% | `state_tested_not_promoted` |

Merton 近一年相对 base 有 +0.77pp，但没有 train 选择支持；状态重叠只作诊断，不能硬门控或晋升。可复用结论：**低成交额/Merton 状态化不是可复用的 alpha 轴；R663 不应以“状态化”名义重复低成交额、Merton 或两者组合。**

### 2.6 R661/R661A：manifest 修订链

R661 原结果不能用于 R662/R663。R661A 的修订不是“重跑同一研究”而是：

1. 原 R661 冻结字节保持不可变；R661A 重新预注册、运行、发布。原 R661 result/Markdown/Runner 不覆盖。
2. R661A factor table 覆盖 258 个因子：
   - `already_tested_component=45`
   - `coverage_limited=11`
   - `direct_candidate=1`
   - `inverse_candidate=1`
   - `state_candidate=120`
   - `redundant=2`
   - `not_computable=5`
   - `weak_diagnostic=73`
3. 60 个因子的 `future_data_status=unknown`；R661A Markdown 的 `lookahead_all_pass=true` 只表示候选/已选路线的数据完整性检查，不能解释成 258 个因子全部 clear。
4. 5 个 auction 字段只有 cutoff 后 `2026-12-03` 分区，没有历史 prefix；其 `not_computable` 有独立输入绑定 amendment。
5. 35 个 prior-component provenance 做了 label-only 修正：25 个 R632B weak/reject/candidate，10 个 baseline/core component；原 result/Markdown/Runner 字节不变。
6. `inventory_turnover_improvement_yoy` 和 `amihud_20d` 是 prior components，不是新轴；前者还是 `statistical_pass`，但不能作为 R662/R663 的新增发现。
7. `inventory_growth_minus_cogs_growth` 的 R661A coverage 为 63.39%，主处置保持 `coverage_limited`；R662 明确绑定了 R468 负知识，并禁止零填充。

R663 必须使用 R661A 最终 result/prereg/amendment 链，而不是 R661 原 result 的字符串 verdict。`state_candidate=120` 是在候选选择之后生成的 posthoc 标签，不能作为 R663 的直接候选证据。

### 2.7 R662：三轴、blend 与选择语义

R662R5 是 `diagnostic_simulation`，不是前向 OOS，也不是新正式回测：

- 原实验 84 条 manifest；R662R5 新增正式回测 0 条，复用原 84 条 + base 12 条，确定性 replay 96 次。
- 84 条 manifest 保留 summary 与成交数，但没有原曲线；replay 验证只覆盖 summary/成交数。
- base 为 R659A `K7 cash-quality 0.25 p10/c3`。
- 三个候选方向：margin high、industry low、inventory low；固定总候选权重 0.10；inventory no zero fill；blend 使用可用候选等权均值、总权重仍为 0.10。

#### 三轴的直接负贡献

下表的“相对 base”均为 full 2x 年化收益差；所有变体的 full 年化收益都低于 base 22.17%。

| 轴/变体 | full 2x 年化 | 相对 base | full MDD | validation 超额 | validation 相对 base | 处置 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| base | 22.17% | 0 | -13.21% | -4.90% | 0 | reference_control |
| margin raw 0.10 | 21.89% | -0.29pp | -15.49% | -10.49% | -5.59pp | `retain_balanced` |
| margin residual 0.10 | 21.54% | -0.63pp | -15.12% | -10.49% | -5.59pp | `watch_stateful` |
| industry raw low 0.10 | 19.97% | -2.23pp | -11.45% | +0.24% | +5.13pp | `watch_stateful` |
| industry residual low 0.10 | 19.48% | -2.72pp | -13.08% | +0.85% | +5.75pp | `watch_stateful` |
| inventory raw low 0.10 | 21.77% | -0.40pp | -15.80% | -5.81% | -0.91pp | `coverage_limited_conditional` |
| inventory residual low 0.10 | 21.36% | -0.82pp | -18.26% | -5.81% | -0.91pp | `coverage_limited_conditional` |
| available-candidate blend | 20.93% | -1.25pp | -15.68% | -1.53% | +3.37pp | `watch_stateful` |

解释：

- **margin 轴**：selected variant margin_raw_w0p10 是 margin raw 0.10。full 收益下降 0.29pp，MDD 恶化 2.28pp；validation 从 -4.90% 降到 -10.49%，确认失败。train 三折中 F1/F2 分别 +2.42pp/+2.41pp，但 F3 为 -11.48pp，min incremental Sharpe -1.738，compounded incremental return -8.69%，q=0.998。它被选中只是因为它是唯一三折 Pareto 点，不代表胜出。
- **industry 轴**：full 收益下降 2.23pp（raw）或 2.72pp（residual），但 MDD 改善约 1.76pp/0.12pp，validation 转正。它是“降收益换回撤/validation”的平衡参照，不是高收益候选。不得把 validation 正值倒推为可回选。
- **inventory 轴**：coverage 63.39%，full 收益下降 0.40pp/0.82pp，raw MDD 恶化 2.59pp，residual MDD 恶化 5.05pp；R468 旧负知识未消除。禁止零填充；在覆盖补齐前不应当高收益候选。
- **blend**：full 收益下降 1.25pp，validation 改善到 -1.53%，但仍是负超额且 full 不如 base；只能作 `watch_stateful` 平衡观察，不能作为 R663 的“多轴组合”新证据。

#### 选择语义上的负知识

R662 的 train-only 规则在数学上执行了，但没有“无赢家”出口：

- 唯一 Pareto 点 margin_raw_w0p10；
- compounded incremental return -8.69%，total incremental return -7.17%；
- min fold incremental Sharpe -1.738，q=0.998；
- validation 确认 false，selected-minus-base -5.59pp。

这说明：**Pareto 前沿非空不等于存在正贡献候选。R663 应把“全部前沿点均不为正/不显著”写成显式空结果分支，输出 `selected_variant=null`，而不是在负前沿上选最低伤害点。**

## 3. R663 设计审计

### 3.1 已经正确写入的部分

- 计划第 7 行：恢复机制与研究实验分离；不继承 R662 的恢复计数。
- 计划第 15 行：只用截止 2026-11-05 的既有历史数据。
- 计划第 17 行：固定当前 HS300 只作诊断，`historical_pit_claim=false`，披露幸存者偏差。
- 计划第 18 行：方向在 train 内冻结，validation 仅确认，recent 仅披露。
- 计划第 19 行：`direction=low` 是非负暴露预算，不是负权重或做空；缺失不填零；`coverage_limited` 保持状态。
- 计划第 20 行：保留所有变体，报告成本与风险画像。
- 计划第 24 行：明确“不把 R662 三轴重新包装”。
- 计划第 32 行：逐窗行情树、矩阵 symbols/dates/rows/close、代码、helper、源结果、因子定义和成本都要绑定。
- 计划第 40 行：train 选参、validation 确认、recent 披露；不回选。

### 3.2 冻结前需要补的阻断项

#### A. 把“不重包装”变成可执行的排除表

R663 计划没有列明 R662 三轴的具体 factor ID、variant、权重、方向和结果哈希。建议在 Task 1 之前新增：

```text
prior_negative_axes:
  margin_change:
    factor_id: ext_alt_hs300_margin_chg_1m_low
    tested_variants: [margin_raw_w0p10, margin_residual_w0p10]
    source: R662R5 result JSON 5deb...
    action: exclude_from_r663_new_axis
  industry_momentum:
    factor_id: ext_alt_hs300_industry_mom_20d
    tested_variants: [industry_raw_w0p10, industry_residual_w0p10]
    source: R662R5 result JSON 5deb...
    action: exclude_as_high_return_candidate; reference_only_for_drawdown_validation
  inventory_efficiency:
    factor_id: inventory_growth_minus_cogs_growth
    tested_variants: [inventory_raw_w0p10, inventory_residual_w0p10]
    source: R662R5 result JSON 5deb... + R468 d0db...
    action: coverage_limited; no retest_before_full_coverage
  available_candidate_blend:
    tested_variant: blend_raw_w0p10
    source: R662R5 result JSON 5deb...
    action: exclude_as_high_return_candidate
```

没有这张表，R663 的“同轴去重”仍依赖执行者记忆。

#### B. 定义“新轴”而不是“新变换”

R663 应明确：以下变化都不算新轴：

- raw → residual；
- 0.10 → 0.05；
- 加状态开关；
- 加行业上限；
- 改持有期/止损；
- 把已测轴做 blend。

只有以下之一可作为新轴依据：

- 不同的经济数据字段，且不是已测轴的派生；
- 不同的 PIT 数据源或明确的新信息集；
- 明确的新机制假设，并且在 train 内冻结、validation 不参与选择；
- 覆盖率/数据条件发生实质变化，且 amendment 绑定新数据。

#### C. 处理 R661A 的 posthoc 标签

建议在 R663 预注册中写死：

- `already_tested_component`、`redundant`、`not_computable`、`coverage_limited` 不直接进入新候选。
- `state_candidate=120` 只可作状态假设的负知识；不能把 `posthoc state` 的 train t 当作独立候选证据。
- `weak_diagnostic` 只有在给出独立机制和新预注册时才能进候选，且不能复用 validation/recent 的标签。
- `future_data_status=unknown` 的 60 个因子不得进入候选。
- `coverage < 0.75` 的因子不得被零填充；只能标 `coverage_limited` 并等待数据补齐。

如果 R663 计划中的“应计项、量价相关、短期风险”来自 R661A 的 `state_candidate`，必须补充“不是复用 posthoc state 标签”的说明；其中 `short_term_risk_reversal` 已由 R652A H 直接测过，除非有全新的经济定义，否则不应作为新轴。

#### D. 增加空结果分支

R663 应在预注册中增加：

```text
selection_no_winner_rule:
  condition: 所有 train frontier points 的 incremental annual excess <= 0
            或所有点 min fold incremental Sharpe <= 0
            或唯一 frontier point 的 compounded incremental return <= 0
  result: selected_variant = null
  validation: not_run_as_confirmation
  output: diagnostic_only_no_winner
```

R662 的 selected variant 就是一个反例：唯一 Pareto 点仍有 -8.69% 的 compounded incremental return。R663 不能把“必须选一个”当成预注册要求。

#### E. 复用边界与证据预算

R662R5 的负知识必须写成：

- 84 条原 manifest = 复用原证据，不是新 run；
- 12 条 base = 复用；
- 96 次 replay = 确定性重放，不是新正式证据；
- R662R5 `active_version=null`，不能把 R662 的 recovery count 继承到 R663；
- R663 若要跑新组合，应重新预注册、重新绑定、重新计数。

计划第 7 行已提到“不继承恢复计数”，但 Task 2/3 还没有明确 `new_formal_run_count=0` 在 R662R5 中的语义。应把这条写进 R663 的 known limits 和 preflight。

#### F. 集中度与成本的继承方式

R221/R232/R257 的 C2/C3/C4 是旧预注册的硬门；当前标准把集中度列为披露，不再单一硬否决。R663 应采用：

- 预注册集中度指标（symbol top1/top3/top5、HHI、industry top1/top5、HHI、最大单票亏损/毛利）；
- 不因单月亏损、单一 MDD、bootstrap 单项直接删除；
- 但如果收益优势只来自一个股票或一个行业，不能晋升为高收益候选；
- 成本至少 2x/3x，5x 只作压力披露；若 3x 下超额消失，应标 `cost_fragile`。

## 4. R663 可直接使用的排除清单

以下条目可直接粘贴到 R663 的 Task 1/预注册检查中：

1. R221/R232/R257 复合线已测：不再用同一历史样本调权重、持仓数、持有期或止损；最多作为财务质量血缘组件，且必须换独立样本/新数据。
2. R468 operating-efficiency sleeve 已拒绝：`inventory_growth_minus_cogs_growth` 在覆盖补齐前不作高收益候选，禁止零填充。
3. R652A 的 low_amount、low_amount_20、log_amount 是同一方向轴；short_term_risk_reversal、merton_dd、quality_value_defensive、cash_quality 已测；不作为 R663 新轴。
4. R652A 的残差化变体多数 validation 翻转；残差化不能单独作为新轴或 alpha 证据。
5. R654 的 EP residual/mix 未超过 EP raw；R663 若再用 EP 残差，必须有新机制，不接受“相关性更低”作为唯一理由。
6. R655/R656 的低成交额、Merton、组合状态全部 `state_tested_not_promoted`；不得以状态化名义重测。
7. R661 原 result 已 invalidated；R663 只读取 R661A 最终 result、prereg、label-only amendment、auction binding 和 ResearchLedger 替代链。
8. R661A 的 60 个 `future_data_status=unknown` 因子不进候选；5 个 auction 字段没有历史 prefix，保持 not_computable。
9. R661A 的 35 个 prior-component 标签修订不改结果字节；引用时使用最终标签，不引用原 R661 的 `admitted_for_research` 字符串。
10. R662 的 margin/industry/inventory 三轴及 blend 不作为 R663 新轴；industry 只能作为已知的降收益/降 MDD/validation 参照。
11. R662R5 的 84 条 manifest + 12 条 base + 96 次 replay 不是新收益样本；R663 不得复用其 run budget 作为新实验预算。
12. R662 的负前沿选择是反例；R663 必须有 `selected_variant=null` 的空结果路径。
13. 所有候选必须带：source hash、sidecar、PIT/coverage 状态、缺失策略、方向、权重、变换类型、同轴声明、与 R662 的 novelty 证据。
14. 所有候选必须声明 `historical_pit_claim=false`（固定当前成分）并披露幸存者偏差；不能把 R663 结果称为前向 OOS。

## 5. 对 R663 计划的建议插入位置

- Task 1 第一项之前：加入 prior-negative exclusion registry 和 `axis_novelty` 判定。
- Task 1 的“重新读取 R661A 258 行 factor_table”之后：加入 disposition eligibility map，明确 `state_candidate`、`coverage_limited`、`future_data_status=unknown` 的处理。
- Task 2 的“固定每个候选的直接/残差增量形式”之后：加入 transformation-only 否决规则。
- Task 3 的 train 选择步骤之后：加入 `selection_no_winner_rule`。
- Task 4 的 known limits：加入 R662R5 的 0 新增/84 复用/12 base/96 replay 语义。

## 6. 复核边界

本审计没有：

- 运行任何回测或研究 runner；
- 执行 `run_with_evidence`；
- 联网、采集、同步、设置定时任务；
- 修改 R221/R232/R257/R468/R652A/R654/R655/R656/R661/R661A/R662 的冻结 JSON、Markdown、runner 或 sidecar；
- 修改生产数据、因子集 head 或 active version。

本审计只新增本 Markdown 及其 `.sha256`。源文件哈希与 sidecar 校验结果见第 1 节；本文件的 sidecar 由同名 `.sha256` 绑定。
