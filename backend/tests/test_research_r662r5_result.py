from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data" / "factor_research" / "research"
RESULT = RESEARCH / "r662r5_recovery_result.json"
MARKDOWN = RESEARCH / "r662r5_recovery_result.md"
LEDGER = ROOT / "data" / "factor_research" / "ledger" / "records.jsonl"
BACKTEST_RUNS_DIR = ROOT / "data" / "backtest_runs"

ORIGINAL_SOURCE = "r662_saved_manifest_deterministic_replay"
BASE_SOURCE = "published_R659A_base_deterministic_replay"
BASE_VARIANT = "base_k7_cq_w0p25_p10_c3"
SELECTED_VARIANT = "margin_raw_w0p10"
EXPECTED_VARIANTS = {
    BASE_VARIANT,
    SELECTED_VARIANT,
    "margin_residual_w0p10",
    "industry_raw_w0p10",
    "industry_residual_w0p10",
    "inventory_raw_w0p10",
    "inventory_residual_w0p10",
    "blend_raw_w0p10",
}
EXPECTED_DISPOSITION_STATUSES = {
    "reference_control",
    "retain_balanced",
    "watch_stateful",
    "coverage_limited_conditional",
}
STALE_BUDGET_TOKENS = (
    "新增 84 条正式回测",
    "新增84条正式回测",
    "新增 84 条",
    "新增84条",
)


def _load_result() -> dict:
    assert RESULT.is_file(), f"missing R662R5 result: {RESULT}"
    return json.loads(RESULT.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _assert_summary_fields(run: dict, summary: dict) -> None:
    assert summary["n_trades"] == run["trade_count"]
    assert run["stats"]["n_trades"] == run["trade_count"]
    for key, value in summary.items():
        if key == "n_trades":
            continue
        assert run["stats"][key] == value


def _assert_record_summary(run: dict, record: dict) -> None:
    _assert_summary_fields(run, record["result_summary"])


def _local_manifest_path(manifest_path: str) -> Path:
    relative = Path(manifest_path)
    assert relative.parts and relative.parts[0] == "backtest_runs"
    return BACKTEST_RUNS_DIR.joinpath(*relative.parts[1:])


def _assert_local_manifest(
    run: dict,
    manifest_path: str,
    expected_sha256: str,
    *,
    expected_summary: dict | None = None,
) -> None:
    path = _local_manifest_path(manifest_path)
    assert path.is_file(), f"local evidence audit missing manifest: {path}"
    assert _sha256(path) == expected_sha256
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert manifest["run_id"] == run["run_id"]
    summary = manifest["result_summary"]
    if expected_summary is not None:
        assert summary == expected_summary
    _assert_summary_fields(run, summary)


def test_r662r5_result_has_96_independent_replay_run_ids() -> None:
    result = _load_result()
    runs = result["metrics"]["runs"]
    assert result["research_id"] == "R662R5"
    assert result["research_type"] == "diagnostic_simulation"
    assert len(runs) == 96
    assert len({run["run_id"] for run in runs}) == 96
    assert len({run["manifest_path"] for run in runs}) == 96
    assert len({run["manifest_sha256"] for run in runs}) == 96
    assert Counter(run["source"] for run in runs) == Counter({ORIGINAL_SOURCE: 84, BASE_SOURCE: 12})
    for run in runs:
        evidence = run["formal_evidence"]
        assert evidence["run_id"] == run["run_id"]
        assert evidence["manifest_path"] == run["manifest_path"]
        assert evidence["manifest_sha256"] == run["manifest_sha256"]
        assert evidence["persistence"] == "saved"
        assert evidence["lookahead"] == "passed"
        assert evidence["execution_timing"] == "passed"


def test_r662r5_84_original_manifest_summaries_and_trade_counts_are_exact() -> None:
    result = _load_result()
    records = result["metrics"]["recovery_binding"]["manifest_records"]
    runs = [run for run in result["metrics"]["runs"] if run["source"] == ORIGINAL_SOURCE]
    assert len(records) == len(runs) == 84
    runs_by_id = {run["run_id"]: run for run in runs}
    assert len(runs_by_id) == 84
    for record in records:
        run = runs_by_id[record["run_id"]]
        assert run["manifest_path"] == record["manifest_path"]
        assert run["manifest_sha256"] == record["manifest_sha256"]
        assert run["variant"] == record["variant"]
        assert run["window"] == record["window"]
        assert run["cost"] == record["cost"]
        assert run["phase"] == record["phase"]
        assert run["replay_checks"]["stats_match"] is True
        assert run["replay_checks"]["trade_count_match"] is True
        _assert_record_summary(run, record)
    assert result["metrics"]["recovery_verification"] == {
        "all_replays_exact": True,
        "base_curve_sha_all_exact": True,
        "base_stats_and_trade_count_all_exact": True,
        "original_summary_and_trade_count_all_exact": True,
    }
    assert result["gate_results"]["original_summary_and_trade_count_checks"] is True


def test_r662r5_12_base_curves_summaries_and_trade_counts_are_exact() -> None:
    result = _load_result()
    runs = [run for run in result["metrics"]["runs"] if run["source"] == BASE_SOURCE]
    assert len(runs) == 12
    for run in runs:
        checks = run["replay_checks"]
        assert checks["curve_sha_match"] is True
        assert checks["stats_match"] is True
        assert checks["trade_count_match"] is True
        expected_curve_sha = checks["expected_curve_sha256"]
        assert expected_curve_sha == checks["actual_curve_sha256"]
        assert len(expected_curve_sha) == 64
        assert all(character in "0123456789abcdef" for character in expected_curve_sha)
        assert run["stats"]["n_trades"] == run["trade_count"]
        for key in (
            "annual_return",
            "max_drawdown",
            "n_trades",
            "sharpe",
            "total_return",
            "win_rate",
        ):
            assert key in run["stats"]
    verification = result["metrics"]["recovery_verification"]
    assert verification["base_curve_sha_all_exact"] is True
    assert verification["base_stats_and_trade_count_all_exact"] is True
    assert result["gate_results"]["base_curve_sha_checks"] is True


def test_r662r5_local_manifest_evidence_audit() -> None:
    """Local evidence audit: verify saved manifest files when the ignored data tree exists."""
    result = _load_result()
    runs_by_id = {
        run["run_id"]: run for run in result["metrics"]["runs"] if run["source"] == ORIGINAL_SOURCE
    }
    records = result["metrics"]["recovery_binding"]["manifest_records"]
    assert len(records) == len(runs_by_id) == 84
    expected_paths = [_local_manifest_path(record["manifest_path"]) for record in records]
    base_runs = [run for run in result["metrics"]["runs"] if run["source"] == BASE_SOURCE]
    assert len(base_runs) == 12
    expected_paths.extend(_local_manifest_path(run["manifest_path"]) for run in base_runs)
    if not any(path.is_file() for path in expected_paths):
        pytest.skip("local evidence audit requires data/backtest_runs manifests")
    for record in records:
        _assert_local_manifest(
            runs_by_id[record["run_id"]],
            record["manifest_path"],
            record["manifest_sha256"],
            expected_summary=record["result_summary"],
        )
    for run in base_runs:
        _assert_local_manifest(run, run["manifest_path"], run["manifest_sha256"])


def test_r662r5_evidence_counts_are_84_original_12_base_0_new() -> None:
    result = _load_result()
    gates = result["gate_results"]
    assert gates["new_formal_run_count"] == 0
    assert gates["reused_original_formal_run_count"] == 84
    assert gates["reused_base_run_count"] == 12
    assert gates["replay_count"] == 96
    assert gates["published_evidence_records"] == 96
    assert gates["new_return_runs_executed"] == 0
    recovery = result["metrics"]["recovery_binding"]
    assert recovery["new_formal_run_count"] == 0
    assert recovery["new_formal_runs_reused"] == 84
    assert recovery["reused_original_formal_run_count"] == 84
    assert recovery["reused_base_run_count"] == 12
    assert recovery["base_formal_runs_reused"] == 12
    assert recovery["replay_count"] == 96
    assert recovery["new_return_runs_executed"] == 0
    assert recovery["evidence_count_semantics"] == {
        "new_formal_run_count": 0,
        "new_return_runs_executed": 0,
        "replay_count": 96,
        "reused_base_run_count": 12,
        "reused_original_formal_run_count": 84,
    }
    assert result["metrics"]["recovery_run_budget"] == gates["recovery_run_budget"]
    assert result["metrics"]["recovery_run_budget"]["scope"] == "recovery_replay_only"
    assert result["metrics"]["recovery_run_budget"]["original_r662_historical_manifest_count"] == 84


def test_r662r5_train_selection_and_validation_no_reselection() -> None:
    result = _load_result()
    selection = result["metrics"]["selection"]
    validation = result["metrics"]["validation_confirmation"]
    assert selection["selected_variant"] == SELECTED_VARIANT
    assert selection["selected_parameter"] == SELECTED_VARIANT
    assert selection["selected_point"]["variant"] == SELECTED_VARIANT
    assert selection["selected_point"]["selected"] is True
    assert selection["return_pareto_frontier"] == [SELECTED_VARIANT]
    assert selection["base_role"] == "reference_control_not_selection_candidate"
    assert selection["selection_policy"] == (
        "train_internal_three_fold_incremental_excess_pareto_then_max_min_incremental_sharpe"
    )
    assert len(selection["points"]) == 7
    for point in selection["points"]:
        assert set(point["fold_rows"]) == {"f1", "f2", "f3"}
    assert validation["reselect_performed"] is False
    assert validation["role"] == "confirm_only_no_reselection"
    assert validation["selected_variant"] == SELECTED_VARIANT
    assert validation["validation_confirmed"] is False
    assert result["gate_results"]["selected_variant"] == SELECTED_VARIANT
    assert result["gate_results"]["validation_confirmation"] == validation
    assert result["metrics"]["candidates"]["validation_used_for_selection"] is False
    assert result["metrics"]["candidates"]["recent_used_for_selection"] is False
    constraints = result["metrics"]["standard_validation"]["parameter_mc"]["constraints"]
    assert constraints["validation_confirmed"] is False
    assert constraints["recent_used_for_selection"] is False


def test_r662r5_all_variant_dispositions_are_preserved_non_hard_gate() -> None:
    result = _load_result()
    rows = result["metrics"]["dispositions"]
    assert len(rows) == 8
    assert {row["variant"] for row in rows} == EXPECTED_VARIANTS
    assert {row["variant"] for row in rows} == {run["variant"] for run in result["metrics"]["runs"]}
    assert all(row["hard_gate"] is False for row in rows)
    assert all(row["deleted"] is False for row in rows)
    assert {row["status"] for row in rows} == EXPECTED_DISPOSITION_STATUSES
    assert all(row["validation_confirmed"] is not True for row in rows)
    selected = [row for row in rows if row["selected"]]
    assert len(selected) == 1
    assert selected[0]["variant"] == SELECTED_VARIANT
    assert selected[0]["status"] == "retain_balanced"
    assert Counter(row["status"] for row in rows) == Counter(
        result["gate_results"]["disposition_status_counts"]
    )


def test_r662r5_active_version_is_null_and_output_policy_is_research_only() -> None:
    result = _load_result()
    assert result["conclusion"] == "diagnostic_only"
    assert result["formal_evidence"] is None
    assert result["gate_results"]["active_version"] is None
    assert result["output_policy"] == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_r662r5_markdown_budget_text_does_not_conflict_with_known_limits() -> None:
    result = _load_result()
    markdown = MARKDOWN.read_text(encoding="utf-8")
    budget = result["metrics"]["recovery_run_budget"]
    limits = result["known_limits"]
    assert budget == result["gate_results"]["recovery_run_budget"]
    assert budget["new_formal_run_count"] == 0
    assert budget["reused_original_formal_run_count"] == 84
    assert budget["reused_base_run_count"] == 12
    assert budget["replay_count"] == 96
    assert budget["new_return_runs_executed"] == 0
    expected_line = "- 证据预算：本轮新增正式0，复用原R662 manifest84，复用base12，确定性replay96。"
    assert expected_line in markdown
    assert markdown.count("证据预算：") == 1
    for token in STALE_BUDGET_TOKENS:
        assert token not in markdown
    joined_limits = "\n".join(limits)
    for token in STALE_BUDGET_TOKENS:
        assert token not in joined_limits
    assert "R662R5 本轮正式回测新增 0 条" in joined_limits
    assert "复用原 84 条 manifest 与 base 12 条" in joined_limits
    assert "仅执行 96 次确定性 replay" in joined_limits
    for item in limits:
        assert item in markdown


def test_r662r5_result_sidecar_and_ledger_hash_are_consistent() -> None:
    result = _load_result()
    result_digest = _sha256(RESULT)
    result_sidecar = (
        RESULT.with_name(RESULT.name + ".sha256").read_text(encoding="ascii").split()[0]
    )
    assert result_sidecar == result_digest
    markdown_digest = _sha256(MARKDOWN)
    markdown_sidecar = (
        MARKDOWN.with_name(MARKDOWN.name + ".sha256").read_text(encoding="ascii").split()[0]
    )
    assert markdown_sidecar == markdown_digest
    assert result["runner_sha256"] == _sha256(ROOT / result["runner"])
    preregistration = RESEARCH / "r662r5_recovery_preregistration.json"
    assert result["preregistration_sha256"] == _sha256(preregistration)
    assert (
        preregistration.with_name(preregistration.name + ".sha256")
        .read_text(encoding="ascii")
        .split()[0]
        == result["preregistration_sha256"]
    )

    matches = []
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        refs = record.get("evidence_refs") or []
        if any(str(ref.get("path", "")).endswith("r662r5_recovery_result.json") for ref in refs):
            matches.append(record)
    assert len(matches) == 1
    record = matches[0]
    fingerprints = record["input_fingerprints"]
    assert fingerprints["research_id"] == "R662R5"
    assert fingerprints["result_sha256"] == result_digest
    assert fingerprints["output_sha256"] == f"sha256:{result_digest}"
    assert fingerprints["markdown_sha256"] == f"sha256:{markdown_digest}"
    assert {
        "path": "factor_research/research/r662r5_recovery_result.json",
        "sha256": f"sha256:{result_digest}",
    } in fingerprints["evidence_sha256"]
