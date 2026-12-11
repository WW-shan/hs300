# R670 冻结前审查

## 范围

R670 为 `diagnostic_simulation`，截至本文只允许设计/绑定检查、三次非证据样本和
12 条既有 60 日基线 replay；预注册尚未冻结，未创建任何 R670 正式 run_id 或结果。
只使用截至 2026-11-05 的本地历史数据，不联网、同步、采集或创建定时任务。

## 实现与根因复核

- 固定 K7 字段 `r657_k7_cq_w0p25_source_score`、p10/c3、stop=-0.12、T+1、
  无杠杆和 283 固定池；score fingerprint=`a4ee5ff64916ab9689c932ec101cdee6312262111a18a407ff2630c64e3104d3`。
- 40/60/80 期限进入 typed config 和 manifest 校验。期限也进入 prepared signature，
  40/80 使用项目 `prepare_matrix_optimization` 的本地 `market_data_override`，不将
  60 日矩阵换标签。共同区间 OHLCV、可交易性、K7 score 精确一致，且不越过 cutoff。
- 设计载荷经 `ResearchPreregistration` 验证，119 个 input hashes，40/80 各七个
  horizon prepared bindings，选择协议独立为 `r670_holding_period_canonical_v1`。
- 60 日 validation 2x 样本 40 笔精确匹配；40/80 样本分别 52/32 笔，均无正式保存。
- 全部 12 条 60 日 replay 的曲线 SHA、stats、交易数、prepared signature 精确通过；
  full 2x/3x/5x 均 209 笔，validation 2x/3x 均 40 笔。

## 已修正问题

- 初版直接比较 60 日 signature 会拒绝 40/80，已改为官方 prepare 链并绑定独立矩阵。
- replay 汇总曾因源键和 `p10_c3_h60` 不同、SHA 字符串被当 bool 而误报，现以显式
  variant 与四个布尔比较项判定，保留曲线 SHA 供审计；回归测试已覆盖。
- 审计静态启发式把正式调用等同 project_formal，已按 R668 模式登记 R670 为
  diagnostic；单条 manifest 仍必须 saved/lookahead/execution-timing 通过。

## 验证与审查缺口

- R670 34 tests 通过；相关 R659A/R664/R668/R669 与合同/卫生套件
  `207 passed, 2 skipped`；Ruff、`git diff --check` 通过。
- DeepSeek `r670_history_review` 因 OfficeAce HTTP 401 未产出复核；不得计为通过。
  主代理已独立复核真实 prepare、基线 replay、预算与协议，冻结后仍须独立复算。
- 既有 custom factor 注册警告不影响冻结 prepared score；未修改相关定义或重新
  推导动态成分。系统 Python 3.11 无法解析旧 runner 的嵌套 f-string，审计改用
  项目 uv 环境，未修改旧研究字节。
- 无赢家则 validation `not_run_as_confirmation`，不扩期限、止损、持仓或权重网格；
  不生成订单、纸面目标，不启用 active，watch head 仍为 v4。
