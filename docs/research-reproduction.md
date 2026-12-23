# 研究证据复核与本地快照

在仓库根目录执行以下命令。复核过程仅读取现有输入，不启动回测、发布研究或刷新当前成分缓存。研究发布和失效处理沿用[研究标准](./research-standard.md)。

## 仅用仓库检出复核

```bash
cd backend
uv sync --extra dev --frozen
uv run --frozen pytest -q -rs tests/test_research_frozen_inputs.py tests/test_research_snapshot_gate.py tests/test_research_snapshot_audit.py tests/test_research_trial_audit.py tests/test_audit_research_ledger_evidence.py
uv run --frozen python -B ../scripts/audit_research_trials.py
```

- 冻结因子注册测试在临时目录读取历史字段分类表和 V8 字段定义，按原始字节校验 SHA-256。历史分类表取自版本 `74452125` 的上一个版本，夹具解压即可读取，无需补取 Git 历史。V8 配置在本机存在时优先校验本机文件。夹具不含行情或因子时序。
- 预注册、指标、候选网格和结果绑定可独立复核。依赖本地回测清单、公告、成分或行情面板的集成测试按各自输入判断是否跳过，`pytest -rs` 会列出缺件。跳过的测试不能作为行情已回放的依据。
- 试验审计同时读取旧的列表格式和 R809 按标签索引的 `metrics.runs`，后者使用 `price_index_excess`。它按台账前 483 条、试验注册前 159 条还原 R792 的 82 个日频 Sharpe 并核对原始哈希，将后续记录另列为 `current`。R791 的研究流程已失效，R792 仅为事后审计。原始脚本保留冻结字节，不能用作新研究的回放入口。R801 在发布前失效，后续研究见 R801A。

## 核对本地数据

以下命令仍在 `backend/` 执行。将 `SNAPSHOT` 指向已有且有权读取的同一版本数据根目录。省略 `--data-dir` 时读取仓库的 `data/`。无需复制或重拉基础行情，勿用备份覆盖工作中的数据。

```bash
SNAPSHOT=/path/to/authorized/data
uv run --frozen python -B ../scripts/audit_research_snapshot.py --data-dir "$SNAPSHOT"
uv run --frozen python -B ../scripts/audit_research_ledger_evidence.py --check --data-dir "$SNAPSHOT"
```

快照审计从仓库预注册读取预期哈希，核对 136 份去重的回测清单、R381 成分文件、R80 的 459 份公告分区，以及 R780 和 R787 绑定的利润表、资产负债表、现金流量表和财务指标文件。`missing` 列出缺件，`drift` 对照预期值与实测值，任一非空时返回 1。日常更新后的财报可能与冻结值不同。即使面板覆盖率仍达标，也不能据此宣称原研究已复现。完整回放另需对应的日线、扩展时序及研究环境。

台账审计的 `--check` 仅打印摘要。要保留逐项结果，可将其换成 `--output /path/to/new-report.json`，脚本同时生成校验文件，拒绝覆盖内容不同的现有文件。普通模式在 `unresolved` 非空时返回 1，`--strict` 还会报告已被替代的记录和已知历史缺口。请分别查看 `fully_ok`、`unverifiable` 和 `no_evidence_recorded`，退出码 0 不代表所有记录都可验证。

### 补齐第 106 条 R560F 附件

干净检出只含校验文件。需要有权访问的原始研究归档，按以下相对路径核对其中的附件。若需恢复文件，请在独立的研究快照中恢复同源原件，保留仓库里的原始校验文件。

```bash
artifact=factor_research/research/r560f_event_drift_confirmation_event_rows.parquet
cat "../data/$artifact.sha256"
shasum -a 256 "$SNAPSHOT/$artifact"
uv run --frozen python -B ../scripts/audit_research_ledger_evidence.py --check --data-dir "$SNAPSHOT"
```

附件 SHA-256 应为 `0b95e23c94dceffd48ec76c3dd157b4c805a4427e5d4f54d8a14d2cbd48276f1`。复核时脚本还会校验该快照内同名 `.parquet.sha256` 文件记录的摘要和文件名。缺少原件时保留第 106 条未解决状态，勿根据当前数据重建附件或更新旧摘要。
