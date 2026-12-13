# R681 design-only plan

1. 新增 R681 薄 runner/test，以 R680 为发布链模板，复用 raw scoring、
   event-sparse loader、parameter artifact、preflight、publisher 与 R675 raw helper；
   只新增 R681 自己的文件，不修改共享模块或任何既有研究资产。
2. 固定候选为 `net_debt_to_equity_improvement_yoy` direction=low raw weight=0.05；
   控制 12 条 R673 equal manifest replay，候选 12 条新正式 run。
3. 冻结前硬绑定 R661A 定义指纹、full/train/validation/recent coverage、
   `constant_or_single_dates=71/71/0/0`、selected partial NW t
   `+2.276400/+1.409771/+1.729098/-1.915742`、reversed orientation、PIT verified、
   same-axis prior component `uf_merton_dd`、`candidate_eligible=false` 与
   `candidate_decision=null`。
4. 绑定 R680/R679/R678/R677A/R676V5/R661A/R673A/R657A 的 result/prereg/runner
   哈希，并绑定 R570 result/prereg/runner 哈希；R570 仅披露旧统计筛选
   `rejected`，不参与 R681 选择，也不声称验证或否证 R681。
5. 实现 coverage-limited 披露：实际 candidate-rank coverage 为
   f1/f2/f3/full/train/validation/recent =
   `0.514485/0.997692/0.998889/0.925972/0.875339/1.0/1.0`；最低 f1
   `0.514485` 低于 0.80，因此 `MIN_EVENT_SPARSE_WINDOW_COVERAGE=0.514485`，并同时
   在 payload/result/known_limits 披露源因子覆盖、candidate-rank 覆盖与缺失不填零。
6. 测试覆盖 raw low 字段、coverage-limited、ineligible lineage、null decision、
   12+12 预算、三张 `r681_net_debt_improvement_*` 参数图、选择双正、validation
   不参与选择、publisher/result identity、无 active/orders/network/schedule、
   R680/R679/R678 字节不变、design-check 不生成 R681 data、父模块隔离。
7. 仅运行 Ruff check、Ruff format --check、focused pytest、`--design-check`、
   `--binding-check` 和内存 `_preregistration_payload` 校验；不 freeze、不
   `--run`、不 commit、不 push。无 winner 时停止 net-debt-to-equity 同轴，不扩
   其他网格。
