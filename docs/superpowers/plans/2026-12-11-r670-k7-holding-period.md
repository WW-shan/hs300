# R670 执行计划

1. **设计与失败测试**：固定三变体、24 新正式+12 replay、R670 选择协议；
   写测试并确认 runner 缺失导致失败。完成标准：测试意图可追溯，不读取未来
   窗口选参。
2. **实现与输入绑定**：新增独立 runner，复用 R659A source/prepared 和正式
   `run_with_evidence` 链，不改任何旧 runner/结果。完成标准：七个 prepared
   window 的 283 symbols、K7 score arrays、代码/行情/名单哈希完全一致；40/60/80
   期限进入 config 和 signature。
3. **冻结前验证**：design/binding-only 不读组合收益；validation 2x 基线样本
   精确重放，40/80 非证据样本确认无新 manifest。跑 R670、R659A/R664/R668/R669
   相关测试、Ruff、三审计和 diff check；独立 DCO 提交并推送。
4. **预注册冻结**：运行 `--freeze-preregistration`，校验 runner、测试、规格、
   计划、行情树、prepared matrices、runtime code、选择协议哈希；预注册不可覆盖，
   独立 DCO 提交并推送。
5. **正式历史运行**：preflight 后做 12 条基线 replay 和 24 条新正式回测。
   逐条核对 saved/lookahead/execution timing、manifest、typed config 和真实期限。
   失败写不可变 attempt，不覆盖或悄悄重选。
6. **统计与发布**：仅用三折 train 选参；validation 确认/recent 披露。独立
   复算逐日收益差 Sharpe、复合增量、成本后风险画像，生成真实曲线 bootstrap
   和三张 PNG，不可变发布 JSON/Markdown/sidecar 并绑定 ledger。
7. **最终验收与路线**：跑聚焦、合同/卫生测试和全量后端，Ruff、三审计、
   ledger verify、diff check；结果审计和研究史记录限制、负知识与下一轮。
   完成标准：工作区与 origin/main 同步，不启用 active，不增加任何采集或定时。

DeepSeek 若可用，仅做独立只读复核；401 等失败不能计作审查通过。主代理负责
最终实现、全部数字复算与发布结论。用户已明确授权每个验证阶段提交并推送。
