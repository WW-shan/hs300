# R566 冻结后声明补录说明

## 目的

R566 的预注册、runner、结果和 ledger 已按原始字节冻结。运行完成后发现 runner 缺少审计器要求的顶层
`RESEARCH_PREREGISTRATION` 声明。若直接在 runner 顶部补上声明，runner 哈希会从预注册绑定的
`42db761d...5d2e02` 变为其他值，破坏已发布证据链。

本补录只解决“审计声明缺失”，不修改研究本身。R566 结论仍为 `rejected`，没有 finalist，也没有重跑
同一构造。

## 补录内容

- runner 恢复为预注册绑定的原始字节和 SHA-256。
- `data/factor_research/research/research_contract_declaration_amendment.json` 记录 runner 路径、
  原始哈希、研究类型、预注册路径和补录原因，并配有同名 `.sha256`。
- 审计器只在 amendment 文件及其 sidecar 均有效、且 runner 当前哈希与 amendment 精确匹配时，
  使用 amendment 中的声明继续执行原有预注册与结果校验。
- 哈希漂移、sidecar 缺失、重复行或其他未登记 runner 仍按原规则失败；amendment 不能给其他 runner
  提供豁免。
- v64 资产台账登记 amendment 文件及其哈希。

## 未改变的内容

- 未修改研究问题、假设、候选、控制、样本窗口、门槛、成本口径、数据源或评价器。
- 未修改预注册 JSON、结果 JSON、Markdown、候选定义或 ResearchLedger 记录。
- 未因补录重跑研究，也未追溯把失败结果改写为通过。

## 验证

```bash
cd backend
uv run --frozen python ../scripts/audit_research_contract.py
uv run --frozen python ../scripts/audit_research_conformance.py
uv run --frozen python ../scripts/audit_research_research_assets.py
uv run pytest tests/test_research_contract.py tests/test_r566_intraday_overnight_structure.py -q
```
