# R667 中期财务增量统计预检 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不重跑参数网格的前提下，预注册并检验两个财务候选在 K7 控制下的 20/60 日横截面增量信息。

**Architecture:** 独立 R667 纯统计 helper 复用 R661A 的因子面板、PIT 财务构建与冻结评分，主 runner 负责字节绑定和不可变发布。不修改历史结果、生产策略或调度。

**Tech Stack:** Python 3.12、Polars、NumPy、项目 `stats_v2`、pytest、ResearchLedger。

**Spec:** `docs/superpowers/specs/2026-12-11-r667-medium-horizon-financial-increment.md`

## Global Constraints

只读本地历史至 2026-11-05；train-only 处置，validation/recent/full 仅披露；不采集、不同步、无定时任务、无订单、无 active、无生产启用；任何复现/时间边界失败 fail-closed。

### Task 1: 候选血缘与独立设计审查
- [x] 主代理阅读整个项目近期主线、研究规范及 K7 基线。
- [x] 两名 DeepSeek 分别审查候选血缘、同轴历史与统计独立性。
- [x] 主代理裁定并记录设计；不得用 validation 选方向。

### Task 2: 纯统计 helper 与聚焦测试
**Files:** Create `scripts/research_r667_financial_increment_stats.py`、Create `backend/tests/test_research_r667_financial_increment_stats.py`。
- [x] 先写小样本失败测试：全局交易日历的 20/60 日标签、purge、无零填、方向固定、partial IC、train-only 处置、未舍入 gate。
- [x] 实现最小 helper，不读文件、不运行组合、不发布结果。
- [x] 运行测试、Ruff，报告具体命令与结果，由主代理复核。

### Task 3: runner、预注册和失败留痕
**Files:** Create `scripts/research_r667_financial_increment_screen.py`、Create `backend/tests/test_research_r667_financial_increment_screen.py`；最小修改 `scripts/audit_research_conformance.py`。
- [x] 绑定 R661A、R657A/R659A、面板构建器、数据树、运行时、helper/测试。
- [x] 测试冻结后 runner/输入变更拒绝、方向与期限固定、无输出策略。
- [ ] 先 design-check/preflight，独立审查后冻结预注册；真实统计只能 `--run-and-publish`。
- [ ] 失败产生不可变非证据 attempt，不改预注册，不生成结果。

### Task 4: 发布、独立复核和项目收尾
**Files:** R667 result/Markdown/sidecars、研究审计、资产清单、研究历史（仅在成功发布后）。
- [ ] 主代理独立复算并验证 train-only 规则；DeepSeek 独立审查。
- [ ] 运行聚焦 pytest、Ruff、三审计和 diff 检查；发布正式证据为空。
- [ ] 每阶段 `git commit -s` 并推送；等待测试、CI 与所有子代理结束。
