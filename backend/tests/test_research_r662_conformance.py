from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data" / "factor_research" / "research"
R662_RUNNERS = {
    "scripts/research_r662_incremental_factor_injection.py": (
        "data/factor_research/research/r662_incremental_factor_injection_preregistration.json"
    ),
    "scripts/research_r662a_incremental_factor_recovery.py": (
        "data/factor_research/research/r662a_incremental_factor_recovery_preregistration.json"
    ),
    "scripts/research_r662b_incremental_factor_recovery.py": (
        "data/factor_research/research/r662b_incremental_factor_recovery_preregistration.json"
    ),
    "scripts/research_r662_final_recovery.py": (
        "data/factor_research/research/r662r_recovery_preregistration.json"
    ),
    "scripts/research_r662r2_recovery.py": (
        "data/factor_research/research/r662r2_recovery_preregistration.json"
    ),
    "scripts/research_r662r3_recovery.py": (
        "data/factor_research/research/r662r3_recovery_preregistration.json"
    ),
    "scripts/research_r662r4_recovery.py": (
        "data/factor_research/research/r662r4_recovery_preregistration.json"
    ),
    "scripts/research_r662r5_recovery.py": (
        "data/factor_research/research/r662r5_recovery_preregistration.json"
    ),
}
R662_AMENDMENT_RUNNERS = {
    "scripts/research_r662a_incremental_factor_recovery.py",
    "scripts/research_r662b_incremental_factor_recovery.py",
    "scripts/research_r662_final_recovery.py",
}
R662_FAILED_ATTEMPTS = {
    "scripts/research_r662_incremental_factor_injection.py": "r662_attempt1_failure.json",
    "scripts/research_r662a_incremental_factor_recovery.py": "r662a_attempt1_failure.json",
    "scripts/research_r662b_incremental_factor_recovery.py": "r662b_attempt1_failure.json",
    "scripts/research_r662_final_recovery.py": "r662r_attempt1_failure.json",
    "scripts/research_r662r2_recovery.py": "r662r2_attempt1_failure.json",
    "scripts/research_r662r3_recovery.py": "r662r3_attempt1_failure.json",
    "scripts/research_r662r4_recovery.py": "r662r4_attempt1_failure.json",
}


def _current_asset_ledger_path() -> Path:
    candidates = list(RESEARCH.glob("research_asset_ledger_*.json"))
    versions = [
        (match.group(1), int(match.group(2)), path)
        for path in candidates
        if (match := re.search(r"research_asset_ledger_(\d{4}-\d{2}-\d{2})_v(\d+)\.json$", path.name))
    ]
    assert versions
    return max(versions, key=lambda row: (row[0], row[1]))[2]


def test_r662_conformance_registration_covers_every_runner() -> None:
    payload = json.loads(
        (RESEARCH / "research_conformance_audit_2026-11-23.json").read_text(
            encoding="utf-8"
        )
    )
    rows = {row["runner"]: row for row in payload["runners"]}
    discovered = {
        runner
        for runner in rows
        if Path(runner).name.startswith("research_r662")
    }
    assert discovered == set(R662_RUNNERS)
    for runner in R662_RUNNERS:
        row = rows[runner]
        assert row["status"] == "diagnostic_custom_simulation"
        assert row["research_type"] == "diagnostic_custom_simulation"
        assert row["standard_research_type"] == "diagnostic_custom_simulation"
        assert row["formal_run_with_evidence"] is False
        assert row["sha256"] == hashlib.sha256((ROOT / runner).read_bytes()).hexdigest()
    assert payload["gates"]["non_project_backtest_or_custom_simulation"] == 0


def test_r662_declaration_amendment_only_covers_byte_bound_recovery_runners() -> None:
    amendment = json.loads(
        (RESEARCH / "research_contract_declaration_amendment.json").read_text(
            encoding="utf-8"
        )
    )
    rows = {row["path"]: row for row in amendment["rows"]}
    assert R662_AMENDMENT_RUNNERS.issubset(rows)
    assert not (set(R662_RUNNERS) - R662_AMENDMENT_RUNNERS) & set(rows)
    for runner in R662_AMENDMENT_RUNNERS:
        row = rows[runner]
        assert row["research_type"] == "diagnostic_simulation"
        assert row["preregistration"] == R662_RUNNERS[runner]
        assert row["sha256"] == hashlib.sha256((ROOT / runner).read_bytes()).hexdigest()


def test_r662_contract_registration_covers_every_runner() -> None:
    contract = json.loads(
        (RESEARCH / "research_contract_audit_2026-11-24.json").read_text(
            encoding="utf-8"
        )
    )
    contract_rows = {row["path"]: row for row in contract["runners"]}
    for runner in R662_RUNNERS:
        row = contract_rows[runner]
        assert row["research_type"] == "diagnostic_simulation"
        assert row["preregistration"] == R662_RUNNERS[runner]
    for runner in set(R662_RUNNERS) - {
        "scripts/research_r662r4_recovery.py",
        "scripts/research_r662r5_recovery.py",
    }:
        assert contract_rows[runner]["status"] == "failed_attempt"
    assert contract_rows["scripts/research_r662r2_recovery.py"]["status"] == "failed_attempt"
    assert contract_rows["scripts/research_r662r3_recovery.py"]["status"] == "failed_attempt"
    # R662R4 has a frozen preregistration but no published result yet. While
    # that remains true the contract audit must keep fail-closed instead of
    # silently treating the construction-only runner as valid. If the round
    # later publishes a result (or records a genuine failed attempt), the same
    # check must accept that explicit terminal state without hiding any error.
    r4 = contract_rows["scripts/research_r662r4_recovery.py"]
    r4_errors = [error for error in contract["errors"] if "r662r4" in error]
    other_errors = [error for error in contract["errors"] if "r662r4" not in error]
    # A newly frozen R664A recovery is allowed to be pending its result, but
    # unrelated contract failures must never be hidden behind this R662 test.
    assert set(other_errors) <= {
        "result_artifact_missing:data/factor_research/research/r664a_factor_reuse_result.json",
        "result_artifact_missing:data/factor_research/research/r664a_factor_reuse_result.md",
        "result_artifact_missing:data/factor_research/research/r664b_factor_reuse_result.json",
        "result_artifact_missing:data/factor_research/research/r664b_factor_reuse_result.md",
    }
    if r4["status"] == "contract_invalid":
        assert r4_errors == [
            "result_artifact_missing:data/factor_research/research/r662r4_recovery_result.json",
            "result_artifact_missing:data/factor_research/research/r662r4_recovery_result.md",
        ]
    else:
        assert r4["status"] in {"failed_attempt", "contract_valid"}
        assert r4_errors == []

    # R662R5 is the terminal recovery round: it either records its own failed
    # attempt or publishes the recovered result, never both.  Keep the audit
    # extensible without weakening the explicit terminal-state checks above.
    r5 = contract_rows["scripts/research_r662r5_recovery.py"]
    r5_errors = [error for error in contract["errors"] if "r662r5" in error]
    assert r5_errors == []
    assert r5["status"] in {"failed_attempt", "contract_valid"}
    if r5["status"] == "failed_attempt":
        assert (RESEARCH / "r662r5_attempt1_failure.json").is_file()
        assert not (RESEARCH / "r662r5_recovery_result.json").exists()
    else:
        assert (RESEARCH / "r662r5_recovery_result.json").is_file()
        assert (RESEARCH / "r662r5_recovery_result.md").is_file()


def test_r662_failed_attempt_chain_is_bound_without_rewriting_bytes() -> None:
    for runner, attempt_name in R662_FAILED_ATTEMPTS.items():
        attempt_path = RESEARCH / attempt_name
        assert attempt_path.is_file()
        sidecar = attempt_path.with_name(attempt_path.name + ".sha256")
        attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
        assert sidecar.read_text(encoding="ascii").split()[0] == hashlib.sha256(
            attempt_path.read_bytes()
        ).hexdigest()
        assert attempt["attempted_runner_sha256"] == hashlib.sha256(
            (ROOT / runner).read_bytes()
        ).hexdigest()
        assert attempt["attempted_preregistration_sha256"] == hashlib.sha256(
            (ROOT / R662_RUNNERS[runner]).read_bytes()
        ).hexdigest()
        assert attempt["impact"] == {"result_published": False}
        assert attempt["status"] == "attempt_1_failed_before_result_publication"


def test_r662_current_asset_ledger_registers_negative_knowledge() -> None:
    ledger_path = _current_asset_ledger_path()
    assert re.fullmatch(r"research_asset_ledger_\d{4}-\d{2}-\d{2}_v\d+\.json", ledger_path.name)
    payload = json.loads(ledger_path.read_text(encoding="utf-8"))
    rows = {
        row["path"]: row
        for row in payload["rows"]
        if row.get("kind") == "runner"
    }
    assert set(R662_RUNNERS) <= set(rows)
    for runner in R662_RUNNERS:
        row = rows[runner]
        assert row["status"] == "diagnostic_custom_simulation"
        assert row["research_type"] == "diagnostic_custom_simulation"
        assert row["formal_evidence"] is False
        assert row["disposition"] == "keep_as_negative_knowledge"
    amendment_path = RESEARCH / "research_contract_declaration_amendment.json"
    amendment_rows = [
        row
        for row in payload["rows"]
        if row.get("kind") == "research_contract_amendment"
    ]
    assert len(amendment_rows) == 1
    assert amendment_rows[0]["sha256"] == hashlib.sha256(
        amendment_path.read_bytes()
    ).hexdigest()


def test_previous_asset_ledgers_v176_through_v179_are_preserved() -> None:
    for name in (
        "research_asset_ledger_2026-12-10_v176.json",
        "research_asset_ledger_2026-12-10_v177.json",
        "research_asset_ledger_2026-12-10_v178.json",
        "research_asset_ledger_2026-12-10_v179.json",
    ):
        path = RESEARCH / name
        assert path.is_file()
        sidecar = path.with_name(path.name + ".sha256")
        assert sidecar.read_text(encoding="ascii").split()[0] == hashlib.sha256(
            path.read_bytes()
        ).hexdigest()


def test_r663_failure_chain_uses_attempt_paths_not_inherited_result_paths() -> None:
    module_source = (ROOT / "scripts" / "audit_research_contract.py").read_text(
        encoding="utf-8"
    )
    assert 'glob(f"{round_prefix}_attempt*.json")' in module_source
    assert 'stem in {"r663a_factor_reuse", "r663b_factor_reuse"}' in module_source
    contract = json.loads(
        (RESEARCH / "research_contract_audit_2026-11-24.json").read_text(
            encoding="utf-8"
        )
    )
    rows = {row["path"]: row for row in contract["runners"]}
    assert rows["scripts/research_r663a_factor_reuse.py"]["status"] == "failed_attempt"
    assert not any("r663a_factor_reuse_result" in error for error in contract["errors"])

    for name in ("r663a_factor_reuse", "r663b_factor_reuse"):
        assert rows[f"scripts/research_{name}.py"]["status"] == "failed_attempt"
