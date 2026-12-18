# R801 补齐历史成员价格后的固定池幸存者偏差审计

## 研究问题

R790 发现 R630 当前固定 283 池等权年化 14.48%，R381 历史全成员等权 8.92%，偏差约 +5.56pp/年。但 R790 的 `load_prices` 使用 `data/kline_daily_enriched` 的 close，而该数据在 2026 年之前只覆盖约 300 个 symbol，R381 历史成员中的 160 个（被剔除/退市股）没有 2026 年前价格——历史全成员等权序列并不完整。

按 [research-standard.md §1.7](../research-standard.md)（用户 2026-12-18 批准的历史数据补齐），R797 已补齐这 160 只（160/160，220,873 行，2020-12-31 .. 2026-11-05，腾讯 hfq 重锚 qfq 等价序列）。本轮用补齐后的完整历史成员价格重做同一幸存者偏差审计：固定池偏差的方向和量级是否变化。

## 口径

- **成员**：R381 `data/research/r381_membership/daily_snapshots.parquet`（reconstruction_proxy，非严格历史 vintage）；当前池取 R630 冻结结果的 283 只。
- **价格**：本地 `data/kline_daily_enriched` close 与 R797 补齐 `data/research/r797_membership_price_supplement/part.parquet` close 合并。
  - R797 补齐序列锚定在 2026-11-05，与本地 enriched（锚定 2026-12-07）复权基准不同；**按 symbol 整体采用补齐序列**（凡补齐覆盖的 symbol 不用 enriched），不做同一 symbol 的跨锚拼接；跨 symbol 合并去重 `(symbol, date)`。
- **窗口**：取窗口 2022-05-05 .. 2026-11-05（与 R790 相同）。
- **等权组合**：`historical_all`（R381 全成员）、`historical_current_intersection`（历史∩当前）、`current_fixed`（R630 当前 283）、`historical_only`（仅历史出现）；用日收益等权、日度调仓。
- **偏差**：`current_fixed - historical_all`（pp/年）与 `current_fixed - historical_current_intersection`（pp/年）。
- **研究类型**：`derived_analysis_only`；不做新回测、不选参、不改 R714/R775/R794 的状态。

## 与 R790 的唯一差异

`load_prices` 合并 R797 补齐数据（按 symbol 整体替换，跨 symbol 去重），并在输入哈希中绑定 R797 `part.parquet` 与 `manifest.json`（sidecar 校验）。其余定义、窗口、等权口径与 R790 完全一致。

## 验收与限制

- CLI：`--design-check` / `--freeze-preregistration` / `--preflight` / `--run`；结果 JSON/MD、台账与审计文档按现有共享发布链。
- 必须报告：两组年化收益、偏差（pp/年）、覆盖（symbols/rows/dates）、补齐来源与 SHA-256。
- 限制：
  - R381 日度成员是 reconstruction_proxy，不是严格历史 vintage。
  - 等权组合不是 R714/R775 因子策略；偏差只说明固定池方向和量级，不作因果 alpha 结论。
  - R797 补齐序列来自腾讯 `hfq` 重锚，与本项目 `adj_factor` 管道口径不完全相同；日收益存在取整噪声（中位约 0.14%）。
  - 本审计不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单；数据补齐已在 R797 完成并冻结。
  - 历史数据补齐不构成前向 OOS。
