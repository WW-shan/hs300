# R665/R665A 信用利差状态结果与审计

## 不可变证据链

- R665 在条件统计前冻结，SHA-256
  `3efa0b24652f93a4a812db087d759f0b1bd0423a039fc02926d8ccc90c2eeff5`。合同审计因
  `bound_research_helpers` 使用裸字符串而非对象在结果发布前失败；原 runner、预注册和
  `r665_credit_state_screen_attempt.json` 均保持不变。没有产生条件统计或结果。
- 审计器原先在 malformed helper 的失败谱系处理前调用 `.get()`，并在同一文件兼有
  helper/owner 时混淆 SHA 检查。已增加 fail-closed 路径和同路径回归测试；合同测试
  42 项通过，不允许未保留 attempt 的 malformed helper 豁免。
- R665A 只修正绑定元数据并记录恢复谱系，预注册 SHA-256
  `c06d872dc56b3ca3c065db9202d048618fd0eec87f6b128e83d498008e1ddc75`。统计 helper
  SHA-256 `d7d5f10ff7760e22dd6a6e46f4376a7671ae7fcf0a456b79de0dfbff9a4ff2a8` 不变。
- 已发布 `r665a_credit_state_screen_result.json` / `.md`，结果 SHA-256
  `11dfcce4079f22cf14679e66534427ac92164bd10988cc95cd205fceaf56122a`，ledger
  `lr_b9fedf11d97eaf631055cdf9`。合同审计 0 errors。

## 结果

原始 K7/R659A p10/c3 full 2x manifest `24ac4ccc15.json` 的 saved/lookahead/execution
timing 均通过。唯一只读 replay 的曲线 SHA、stats 和 209 笔交易数完全匹配；共同日超额
1092 个交易日，新增正式回测为 0。

| train 状态 | high/low n | 20/60 日条件累计差 | 控制后 high 日系数 | HAC p | horizon 块置换 p |
| --- | ---: | ---: | ---: | ---: | ---: |
| 20 日 | 296/79 | +0.0044665 | +0.00058033 | 0.5018 | 0.6903 |
| 60 日 | 296/39 | -0.0095588 | -0.00020248 | 0.2874 | 0.6164 |

信用覆盖 1092/1092，ERP 无缺失，turnover HHI 和 HS300 turnover z 各缺 14 个日期；
控制回归只用完整样本、不填零。recent 的 low 组仅 27，低于预注册的 30，因此条件差及
未控制 HAC 保留为 null；完整有序控制回归仍有足够样本，但其披露不参与选择。
没有按 validation/recent 回选。

结论为 `rejected`：20 日正向但 60 日转负，且统计支持弱。它不证明该因子永久无效，
但不能支持现在的动态敞口。保留负知识，不继续信用阈值、反向或 gate 后缀。

## 复核与下一步

发布 Markdown 沿用 `base._render_markdown` 的 R665 标题，属于 R665A 的不可变历史
字节，不原地改写；权威 identity、恢复谱系和结果内容以同目录 JSON/ledger 为准。

主代理用直接滚动中位数、显式 `t+1..t+h` 标签和独立 `[const, high]` OLS-HAC 矩阵
复算。full/train/validation 的六组样本数、条件差、HAC 标准误、控制后 high 系数及
其标准误全部精确一致；recent 样本不足按冻结规则保留不可计算。分组 HAC 的转移
协方差遗漏已在冻结前改为完整有序状态 OLS；布尔/溢出/无效置换均 fail-closed。

下一轮转向独立 ETF 份额市场状态（`etf_share_chg_1m`）的统计预检，先固定方向、T-1
对齐、20/60 日标签和 ERP/换手控制；不先回测敞口。若也不支持，转向 K7 高收益候选的
归因和独立确认，而非继续市场状态网格。全程只用截至 2026-11-05 的本地历史数据。
