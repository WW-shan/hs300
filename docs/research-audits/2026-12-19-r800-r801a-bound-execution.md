# R800 / R801A 原字节执行说明

状态：执行前方案。此文件中的唯一 Python 代码块是本次两轮诊断的执行命令；不增加研究平台，也不修改冻结 runner。先提交、推送并核对远端，才允许使用 `run`；`verify` 只检查文件、覆盖和内容摘要，不计算收益。

R800 的 publisher 是模块本地别名，因此包装该别名；R801A 在函数内导入 publisher，因此包装共享模块属性。包装只在当前进程生效：计算完成后先重读全部必需源、sidecar、实际价格内容和日期轴，验证通过后才委托原有发布函数。原 runner 的评分、统计、结果构造和共享不可覆盖发布保持原样。失败立即抛出，不能先发布再补核验。

在仓库 backend 目录用现有 uv 环境运行本代码，`sys.argv[1:3]` 分别为 `R800|R801A`、`verify|run`。执行回执使用各轮独立文件且独占创建，再通过现有 ResearchLedger 追加引用。R801 原尝试只留失效记录，绝不运行。

```python
import hashlib
import importlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

ROOT = Path.cwd().parent.resolve()
DOC = ROOT / "docs/research-audits/2026-12-19-r800-r801a-bound-execution.md"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend")]
RESEARCH = ROOT / "data/factor_research/research"
PREFIXES = {
    "R800": "r800_index_reconstitution_event_screen_full",
    "R801A": "r801a_survivorship_price_recheck",
}
BINDING_HASHES = {
    "r800_index_reconstitution_event_screen_full": "3b6361ccafc4fc0abb4b2086ae969986f9a23ab4b2698de7e07ea1ea57f36a03",
    "r801a_survivorship_price_recheck": "97b9613963d53fa2aaf149b330d36a3a8882f4f38727ac3d4f36484c398dc749",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_file(item):
    path = ROOT / item["path"]
    if not path.is_file() or sha(path) != item["sha256"]:
        raise ValueError(f"Required source mismatch: {path}")
    side = item.get("sidecar")
    if side:
        check_file(side)
    if path.suffix in {".json", ".md"} or side:
        side_path = path.with_name(path.name + ".sha256")
        if not side_path.is_file() or side_path.read_text().split()[0] != sha(path):
            raise ValueError(f"Required sidecar mismatch: {path}")


def load_binding(prefix):
    path = RESEARCH / (prefix + "_input_binding.json")
    check_file({"path": str(path.relative_to(ROOT)), "sha256": BINDING_HASHES[prefix]})
    return json.loads(path.read_bytes())


def verify(research_id):
    # Both bindings also pin the actual imported R801 code and shared publisher.
    close_binding = load_binding(PREFIXES["R801A"])
    for item in close_binding["required_sources"].values():
        check_file(item)
    bad_plan = ROOT / close_binding["original_preregistration"]["incorrect_parameters_plan"]
    if bad_plan.exists():
        raise ValueError("Original omitted underscore plan must remain absent")
    if research_id == "R800":
        binding = load_binding(PREFIXES[research_id])
        check_file(binding["original_preregistration"])
        for item in binding["source_inputs"].values():
            check_file(item)
        module = importlib.import_module("research_" + PREFIXES[research_id])
        module._preflight()
        prices = module._load_prices(module._load_union_symbols(module._load_snapshots()))
        digest = hashlib.sha256()
        for day, symbol, value in prices.select("date", "symbol", "open").sort("date", "symbol").iter_rows():
            line = json.dumps([day.isoformat(), symbol, float(value).hex()], ensure_ascii=True, separators=(",", ":"))
            digest.update((line + chr(10)).encode("ascii"))
        actual = digest.hexdigest()
        expected = binding["price_panel"]["canonical_content_sha256"]
        if actual != expected or prices.height != binding["price_panel"]["rows"]:
            raise ValueError("R800 actual merged open mismatch")
        return {"content_sha256": actual, "rows": prices.height}
    module = importlib.import_module("research_" + PREFIXES[research_id])
    _, inputs, design = module.preflight()
    symbols = inputs["prices"]["symbol"].unique().to_list()
    for raw in (
        pl.scan_parquet(str(module.KLINE / "date=*/part.parquet"), extra_columns="ignore").select("symbol", "date", "close").collect(),
        pl.read_parquet(module.SUPPLEMENT).select("symbol", "date", "close"),
    ):
        raw = raw.with_columns(pl.col("date").cast(pl.Date)).filter(pl.col("symbol").is_in(symbols) & pl.col("date").is_between(module.START, module.END))
        if raw.select("symbol", "date").is_duplicated().any():
            raise ValueError("R801A duplicate key before frozen deduplication")
    prices = inputs["prices"]
    if prices.filter(pl.col("close").is_null() | ~pl.col("close").is_finite() | (pl.col("close") <= 0)).height:
        raise ValueError("R801A invalid close")
    actual = module.price_content_sha256(prices)
    expected = close_binding["merged_price_binding"]
    axis = design["coverage"]["common_return_axis"]
    if actual != expected["content_sha256"] or prices.height != expected["rows"]:
        raise ValueError("R801A actual merged close mismatch")
    if axis["sha256"] != close_binding["common_return_axis"]["sha256"] or axis["count"] != close_binding["common_return_axis"]["count"]:
        raise ValueError("R801A common axis mismatch")
    return {"content_sha256": actual, "rows": prices.height, "axis_sha256": axis["sha256"], "days": axis["count"]}


def main():
    research_id, action = sys.argv[1:3]
    prefix = PREFIXES[research_id]
    before = verify(research_id)
    if action == "verify":
        print(json.dumps({"research_id": research_id, "verification": before}))
        return
    if action != "run":
        raise ValueError("Expected verify or run")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    remote = subprocess.check_output(["git", "ls-remote", "origin", "refs/heads/main"], cwd=ROOT, text=True).split()[0]
    if head != remote:
        raise ValueError("Prerequisites must be pushed and remote verified")
    for path in (DOC, RESEARCH / (prefix + "_input_binding.json"), RESEARCH / (prefix + "_preregistration.json"), ROOT / ("scripts/research_" + prefix + ".py")):
        committed = subprocess.check_output(["git", "show", head + ":" + str(path.relative_to(ROOT))], cwd=ROOT)
        if committed != path.read_bytes():
            raise ValueError("Execution source not committed: " + str(path))
    from app.factor_research import research_contract

    module = importlib.import_module("research_" + prefix)
    target = module if research_id == "R800" else research_contract
    original_publish = target.publish_research_artifacts
    checks = []

    def checked_publish(*args, **kwargs):
        after_compute = verify(research_id)
        if after_compute != before:
            raise ValueError("Input drift after calculation; publication stopped")
        if research_id == "R800":
            expected_coverage = load_binding(prefix)["endpoint_coverage"]
            summaries = kwargs["result"].metrics["event_study"]
            for event_type, horizons in expected_coverage.items():
                for horizon, expected in horizons.items():
                    item = summaries[event_type][horizon]
                    if not (
                        item["event_level"]["n"] == expected["endpoint_covered_events"]
                        and item["event_date_cluster"]["n"] == item["event_dates"]
                        == expected["endpoint_covered_event_dates"]
                        and item["event_count_total"] == expected["event_count_total"]
                        and item["invalid_status_counts"] == expected["invalid_status_counts"]
                    ):
                        raise ValueError("R800 published event coverage mismatch")
        checks.append({"stage": "after_compute_before_publish", **after_compute})
        return original_publish(*args, **kwargs)

    target.publish_research_artifacts = checked_publish
    try:
        result = module.run_study()
    finally:
        target.publish_research_artifacts = original_publish
    after = verify(research_id)
    if after != before or len(checks) != 1:
        raise ValueError("Execution verification incomplete")
    receipt = {
        "research_id": research_id, "execution_head": head, "remote_verified_head": remote,
        "execution_document_sha256": sha(DOC), "verified_at": datetime.now(timezone.utc).isoformat(),
        "binding_sha256": sha(RESEARCH / (prefix + "_input_binding.json")),
        "before": before, "checks": checks, "after": after, "published": result,
        "original_runner_bytes_preserved": True, "active_version": None,
    }
    path = RESEARCH / (prefix + "_execution_verification.json")
    with path.open("xb") as stream:
        stream.write((json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + chr(10)).encode())
    with path.with_name(path.name + ".sha256").open("x") as stream:
        stream.write(sha(path) + "  " + path.name + chr(10))
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
```

R800 仍是成员重构上的事件统计，R801A 仍是已见初算数字的 gross 等权方法诊断；均不晋升候选，不生成订单，不修正或抵扣 R775/R794 的策略收益。
