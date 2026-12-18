from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/audit_research_contract.py"
AMENDMENT = "data/factor_research/research/r804_unrun_disposition_amendment.json"
RUNNERS = (
    "scripts/research_r804_execution_macro_impact.py",
    "scripts/research_r804a_terminal_impact.py",
    "scripts/research_r804a_macro_impact.py",
    "scripts/research_r804b_terminal_impact.py",
    "scripts/research_r804b_macro_impact.py",
)
PREREGS = (
    "r804_t_r714_terminal_impact_preregistration.json",
    "r804_m_r775_macro_impact_preregistration.json",
    "r804a_t_r714_terminal_impact_preregistration.json",
    "r804a_m_r775_macro_impact_preregistration.json",
    "r804b_t_r714_terminal_impact_preregistration.json",
    "r804b_m_r775_macro_impact_preregistration.json",
)


def audit_module():
    spec = importlib.util.spec_from_file_location("audit_research_contract_r804_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture_root(tmp_path: Path) -> Path:
    paths = [
        AMENDMENT,
        "data/factor_research/research/r804_superseded_unrun_amendment.json",
        *RUNNERS,
        *(f"data/factor_research/research/{name}" for name in PREREGS),
    ]
    for relative in paths:
        source = ROOT / relative
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        sidecar = source.with_name(source.name + ".sha256")
        if sidecar.is_file():
            shutil.copyfile(sidecar, destination.with_name(destination.name + ".sha256"))
    prior_sidecar = ROOT / "data/factor_research/research/r804_superseded_unrun_amendment.json.sha256"
    shutil.copyfile(
        prior_sidecar,
        tmp_path / "data/factor_research/research/r804_superseded_unrun_amendment.json.sha256",
    )
    return tmp_path


def test_unrun_disposition_binds_all_six_blocked_drafts_and_five_runners(tmp_path: Path) -> None:
    module = audit_module()
    root = _fixture_root(tmp_path)

    superseded, errors = module._load_unrun_disposition(root)

    assert errors == []
    assert superseded == dict.fromkeys(RUNNERS, "superseded_unrun")


def test_unrun_disposition_rejects_runner_tampering(tmp_path: Path) -> None:
    module = audit_module()
    root = _fixture_root(tmp_path)
    runner = root / "scripts/research_r804b_terminal_impact.py"
    runner.write_text(runner.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8")

    superseded, errors = module._load_unrun_disposition(root)

    assert superseded == {}
    assert errors and errors[0].startswith("unrun_disposition_invalid:runner SHA-256:")


def test_result_flags_do_not_waive_result_contract_for_other_runners(tmp_path: Path) -> None:
    module = audit_module()
    prereg_path = tmp_path / "r900_unrelated_preregistration.json"
    prereg_path.write_text("{}", encoding="utf-8")
    from types import SimpleNamespace

    prereg = SimpleNamespace(
        research_type="diagnostic_simulation",
        parameters={
            "freeze_only_pending": True,
            "run_status": "blocked_pending_research_review_and_verified_push",
        },
        gates={"execution_enabled": False},
    )

    errors = module._result_errors(tmp_path, prereg, prereg_path)

    assert errors == [
        "result_artifact_missing:r900_unrelated_result.json",
        "result_artifact_missing:r900_unrelated_result.md",
    ]
