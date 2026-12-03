# R-GATE-EXCESS-001 超额收益门禁重审

本报告只读取冻结结果，不重跑回测、不改参数、不改原始结果字节。

## 结论摘要

- 严格超额门禁通过：0 / 3
- 核心超额门禁通过：3 / 3
- 防御型捕获口径通过：3 / 3
- 验证期超额为正：0 / 3

## 指标与判定

| 原始研究 | 原结论 | 全样本超额年化 | 近期超额年化 | 验证期超额年化 | 超额Sharpe代理 | 下行捕获代理 | 上行捕获代理 | 严格门禁 | 核心门禁 | 建议 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| R555B | rejected | +8.18% | +19.21% | -16.16% | 0.70 | -0.58 | 0.70 | rejected | qualified_for_core_excess_review | watch_only |
| R557C | rejected | +13.58% | +14.00% | -24.72% | 1.07 | -1.19 | 0.96 | rejected | qualified_for_core_excess_review | watch_only |
| R558 | watch_only | +13.32% | +13.20% | -21.39% | 1.10 | -1.20 | 0.89 | rejected | qualified_for_core_excess_review | watch_only |

## 关键解释

严格门禁要求上行捕获 > 1；三个候选都是低波防御型，因而在 yearly 代理上行捕获 < 1，被严格门禁拒绝。
核心门禁只检查全样本超额年化、近期超额为正、超额 Sharpe 代理，三者均通过。
但三个候选的验证期超额均为负：它们在全样本和近期靠防御性跑赢，在 2025 年上涨验证期跑输 HS300。
因此它们只能作为 conditional/regime 研究候选，不是 standalone 超额 alpha。
这不是把原 rejected 改成 active：建议等级仍是 watch_only，需前向 OOS 和日频捕获复核。

## 已知限制

- This is a frozen-result re-audit; no backtest was rerun and no original result byte changed.
- Excess Sharpe is a strategy-volatility proxy, not daily tracking-error Sharpe.
- Capture metrics use yearly-frequency proxies because daily strategy and benchmark return series are not stored in the frozen result artifacts.
- The strict excess policy's upside capture > 1 gate is structurally incompatible with low-vol defensive strategies that still produce positive excess return.
- A core/defensive profile is diagnostic only until the frozen excess policy is explicitly amended.
- No active version, orders, paper targets or leverage are produced.

## 建议

1. 为超额政策增加 `capture_profile`：`symmetric`（现有严格口径）与 `defensive`（核心超额 + 下行捕获 < 1 + 上行捕获 > 0）。
2. 若要使用严格口径，需在后续正式运行中保存日频策略与基准收益序列，再计算真实的 tracking error、downside capture 和 upside capture。
3. 本重审不激活任何版本，不生成订单。
