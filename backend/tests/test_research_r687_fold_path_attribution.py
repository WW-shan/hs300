from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r687_fold_path_attribution.py"


def _runner():
    assert RUNNER.is_file(), f"missing R687 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r687_fold_path_attribution_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(variant: str, window: str, cost: str, **values: Any) -> dict[str, Any]:
    yearly = values.pop("yearly", [])
    excess = values.pop("excess", 0.0)
    total = values.pop("total", 0.0)
    trades = values.pop("trades", 10)
    starts = {
        "f1": "2022-05-05",
        "f2": "2023-01-01",
        "f3": "2024-01-01",
        "train": "2022-05-05",
        "validation": "2025-01-01",
        "recent": "2025-10-14",
        "full": "2022-05-05",
    }
    ends = {
        "f1": "2022-12-31",
        "f2": "2023-12-31",
        "f3": "2024-12-31",
        "train": "2024-12-31",
        "validation": "2025-10-13",
        "recent": "2026-11-05",
        "full": "2026-11-05",
    }
    return {
        "variant": variant,
        "window": window,
        "cost": cost,
        "trade_count": trades,
        "run_id": values.pop(
            "run_id", hashlib.sha256(f"{variant}|{window}|{cost}".encode()).hexdigest()[:10]
        ),
        "manifest_sha256": values.pop(
            "manifest_sha256",
            hashlib.sha256(f"manifest|{variant}|{window}|{cost}".encode()).hexdigest(),
        ),
        "start": values.pop("start", starts[window]),
        "end": values.pop("end", ends[window]),
        "metrics": {
            "excess_hs300_annual": excess,
            "comparison": {
                "strategy_return": total,
                "yearly": [{"year": year, "strategy_return": value} for year, value in yearly],
            },
        },
    }


def _profile(annual: float, mdd: float, ratio: float, pf: float, trades: int) -> dict[str, Any]:
    return {
        "annualized_return": annual,
        "max_drawdown": mdd,
        "avg_win_loss_ratio": ratio,
        "profit_factor": pf,
        "trade_count": trades,
    }


def _control_runs() -> list[dict[str, Any]]:
    return [
        _run("control", "f1", "2x", yearly=[("2022", 0.10)], trades=10),
        _run("control", "f2", "2x", yearly=[("2023", 0.09)], trades=13),
        _run("control", "f3", "2x", yearly=[("2024", 0.08)], trades=15),
        _run(
            "control",
            "train",
            "2x",
            yearly=[("2022", 0.10), ("2023", 0.09), ("2024", 0.11)],
            excess=0.25,
            total=0.08,
            trades=17,
        ),
        _run("control", "full", "2x", trades=19),
        _run("control", "full", "3x", trades=19),
        _run("control", "full", "5x", trades=19),
        _run("control", "train", "3x", trades=17),
        _run("control", "validation", "2x", trades=21),
        _run("control", "validation", "3x", trades=21),
        _run("control", "recent", "2x", trades=23),
        _run("control", "recent", "3x", trades=23),
    ]


def _source(research_id: str, result_name: str) -> dict[str, Any]:
    candidate = "candidate"
    control = "control"
    candidate_runs = [
        _run(candidate, "f1", "2x", yearly=[("2022", 0.12)], trades=11),
        _run(candidate, "f2", "2x", yearly=[("2023", 0.09)], trades=12),
        _run(candidate, "f3", "2x", yearly=[("2024", 0.10)], trades=14),
        _run(
            candidate,
            "train",
            "2x",
            yearly=[("2022", 0.08), ("2023", 0.07), ("2024", 0.12)],
            excess=0.30,
            total=0.10,
            trades=16,
        ),
        _run(candidate, "full", "2x", trades=18),
        _run(candidate, "full", "3x", trades=18),
        _run(candidate, "full", "5x", trades=18),
        _run(candidate, "train", "3x", trades=16),
        _run(candidate, "validation", "2x", trades=20),
        _run(candidate, "validation", "3x", trades=20),
        _run(candidate, "recent", "2x", trades=22),
        _run(candidate, "recent", "3x", trades=22),
    ]
    runs = candidate_runs + [dict(row) for row in _control_runs()]
    return {
        "research_id": research_id,
        "research_type": "diagnostic_simulation",
        "conclusion": "diagnostic_only",
        "runner": f"scripts/{result_name.removesuffix('_result.json')}.py",
        "metrics": {
            "selection": {
                "points": [
                    {
                        "variant": candidate,
                        "selected": True,
                        "selection_eligible": True,
                        "mean_incremental_excess_annual": 0.01,
                        "compounded_incremental_return": 0.03,
                    }
                ],
                "selected_variant": candidate,
                "validation_confirmation": {
                    "status": "not_confirmed",
                    "validation_confirmed": False,
                    "reselect_performed": False,
                },
            },
            "validation_confirmation": {
                "status": "not_confirmed",
                "validation_confirmed": False,
                "reselect_performed": False,
            },
            "runs": runs,
            "risk_return": {
                "profiles": {
                    candidate: {"full": {"2x": _profile(0.20, -0.10, 1.5, 2.0, 18)}},
                    control: {"full": {"2x": _profile(0.18, -0.12, 1.3, 1.8, 19)}},
                },
                "fold_profiles": {
                    candidate: {"f1": {"2x": _profile(0.20, -0.10, 1.5, 2.0, 11)}},
                    control: {"f1": {"2x": _profile(0.18, -0.12, 1.3, 1.8, 10)}},
                },
            },
        },
    }


def _fixtures(module) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, str]]:
    sources = {
        research_id: _source(research_id, result_name)
        for research_id, result_name in module.SOURCE_RESULTS.items()
    }
    control = {
        "research_id": "R673A",
        "metrics": {"design": {"control_variant": "control"}, "runs": _control_runs()},
    }
    hashes = {
        f"source_{research_id.lower()}_result_sha256": f"{index:064x}"
        for index, research_id in enumerate(module.SOURCE_IDS, start=1)
    }
    r683 = sources["R683"]
    amendment = {
        "rows": [
            {
                "round": "R683",
                "result": "data/factor_research/research/" + module.SOURCE_RESULTS["R683"],
                "result_sha256": hashes["source_r683_result_sha256"],
                "conclusion_unchanged": r683["conclusion"],
                "selected_variant_unchanged": r683["metrics"]["selection"]["selected_variant"],
                "validation_status_unchanged": r683["metrics"]["validation_confirmation"]["status"],
            }
        ]
    }
    return sources, control, amendment, hashes


def test_scope_is_read_only_and_cli_is_explicit() -> None:
    module = _runner()
    assert module.RESEARCH_ID == "R687"
    assert module.RESEARCH_TYPE == "derived_analysis_only"
    assert (
        module.RESEARCH_PREREGISTRATION
        == "data/factor_research/research/r687_fold_path_attribution_preregistration.json"
    )
    assert module.PREREG == module.RESEARCH_PREREGISTRATION
    assert module.SOURCE_IDS == (
        "R675A",
        "R676V5",
        "R677A",
        "R678",
        "R679",
        "R680",
        "R681",
        "R682",
        "R683",
        "R684",
        "R685",
    )
    assert module.FOLD_YEARS == (("f1", "2022"), ("f2", "2023"), ("f3", "2024"))
    assert module.output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_fake_sample_reports_path_conflicts_and_preserves_selection() -> None:
    module = _runner()
    sources, control, amendment, hashes = _fixtures(module)
    result = module.build_attribution(
        sources,
        control_result=control,
        r683_amendment=amendment,
        result_hashes=hashes,
    )
    first = result["rounds"][0]
    assert first["research_id"] == "R675A"
    assert first["train_2x"]["annual_excess_delta_pp"] == pytest.approx(5.0)
    assert first["train_2x"]["total_return_delta_pp"] == pytest.approx(2.0)
    assert first["selection"]["mean_incremental_excess_annual"] == pytest.approx(0.01)
    assert first["selection"]["compounded_incremental_return"] == pytest.approx(0.03)
    assert first["selection"]["selected_variant"] == "candidate"
    assert first["selection"]["validation_confirmation"]["status"] == "not_confirmed"
    folds = {row["fold"]: row for row in first["folds"]}
    assert folds["f1"]["fold_delta_pp"] == pytest.approx(2.0)
    assert folds["f1"]["continuous_train_delta_pp"] == pytest.approx(-2.0)
    assert folds["f1"]["sign_conflict"] is True
    assert folds["f2"]["sign_conflict"] is False
    assert folds["f3"]["sign_conflict"] is False
    assert result["coupling_summary"] == {
        "round_count": 11,
        "fold_alignment_pair_count": 33,
        "sign_conflict_pair_count": 11,
        "rounds_with_sign_conflict": 11,
    }
    risk = first["full_2x_risk"]
    assert risk["candidate"]["profit_factor"] == pytest.approx(2.0)
    assert risk["candidate"]["avg_win_loss_ratio"] == pytest.approx(1.5)
    assert risk["control"]["max_drawdown"] == pytest.approx(-0.12)
    assert risk["candidate"]["trade_count"] == 18


@pytest.mark.parametrize("bad", [None, True, float("nan"), float("inf")])
def test_required_numeric_fields_fail_closed(bad: object) -> None:
    module = _runner()
    sources, control, amendment, hashes = _fixtures(module)
    target = next(
        row
        for row in sources["R675A"]["metrics"]["runs"]
        if row["variant"] == "candidate" and row["window"] == "train" and row["cost"] == "2x"
    )
    target["metrics"]["comparison"]["yearly"][0]["strategy_return"] = bad
    with pytest.raises(RuntimeError, match="finite number"):
        module.build_attribution(
            sources,
            control_result=control,
            r683_amendment=amendment,
            result_hashes=hashes,
        )


def test_control_variant_mismatch_fails_closed() -> None:
    module = _runner()
    sources, control, amendment, hashes = _fixtures(module)
    control["metrics"]["design"]["control_variant"] = "other-control"
    with pytest.raises(RuntimeError, match="control variant"):
        module.build_attribution(
            sources,
            control_result=control,
            r683_amendment=amendment,
            result_hashes=hashes,
        )


def test_r683_amendment_lineage_mismatch_fails_closed() -> None:
    module = _runner()
    sources, control, amendment, hashes = _fixtures(module)
    amendment["rows"][0]["result_sha256"] = "f" * 64
    with pytest.raises(RuntimeError, match="R683 amendment"):
        module.build_attribution(
            sources,
            control_result=control,
            r683_amendment=amendment,
            result_hashes=hashes,
        )


def test_preregistration_payload_validates_with_fake_identity() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    module = _runner()
    identity = {
        key: f"{index:064x}" for index, key in enumerate(module.identity_hash_keys(), start=1)
    }
    payload = module.preregistration_payload(
        identity=identity,
        runner_sha256="a" * 64,
    )
    prereg = ResearchPreregistration.model_validate(payload)
    assert prereg.research_id == "R687"
    assert prereg.research_type == "derived_analysis_only"
    assert prereg.parameters["comparison"]["control_research_id"] == "R673A"
    assert prereg.parameters["comparison"]["blind"] is False
    assert prereg.parameters["standard_validation"]["gbm"]["required"] is False
    assert prereg.gates["new_backtests_executed"] == 0
    assert prereg.gates["single_window_veto_used"] is False
    assert prereg.output_policy.active_version is None


def test_design_check_does_not_build_attribution(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _runner()
    monkeypatch.setattr(module, "source_identity_hashes", lambda _root: {"source": "a" * 64})
    monkeypatch.setattr(
        module,
        "build_attribution",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("must not run attribution")),
    )
    checked = module.design_check(ROOT)
    assert checked["source_identity_verified"] is True
    assert checked["conclusions_computed"] is False


def _write_json(path: Path, payload: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return digest


def _temp_repo(module, root: Path) -> Path:
    (root / "scripts").mkdir(parents=True)
    (root / "backend/tests").mkdir(parents=True)
    (root / "docs/superpowers/plans").mkdir(parents=True)
    (root / "docs/superpowers/specs").mkdir(parents=True)
    shutil.copy2(RUNNER, root / module.RUNNER)
    shutil.copy2(Path(__file__), root / module.TEST)
    (root / module.PLAN).write_text("fake R687 plan\n", encoding="utf-8")
    (root / module.SPEC).write_text("fake R687 spec\n", encoding="utf-8")
    sources, control, amendment, _ = _fixtures(module)
    result_dir = root / "data/factor_research/research"
    r683_digest = ""
    for research_id, result_name in module.SOURCE_RESULTS.items():
        digest = _write_json(result_dir / result_name, sources[research_id])
        if research_id == "R683":
            r683_digest = digest
    amendment["rows"][0]["result_sha256"] = r683_digest
    _write_json(result_dir / module.CONTROL_RESULT, control)
    _write_json(result_dir / module.AMENDMENT, amendment)
    return root


def test_control_run_identity_must_match_r673a_by_window_and_cost() -> None:
    module = _runner()
    sources, control, amendment, hashes = _fixtures(module)
    changed = next(
        row
        for row in sources["R675A"]["metrics"]["runs"]
        if row["variant"] == "control" and row["window"] == "train" and row["cost"] == "2x"
    )
    changed["run_id"] = "different-run"
    with pytest.raises(RuntimeError, match="control run identity"):
        module.build_attribution(
            sources, control_result=control, r683_amendment=amendment, result_hashes=hashes
        )


def test_cli_starts_from_backend_directory() -> None:
    result = subprocess.run(
        [sys.executable, "../scripts/research_r687_fold_path_attribution.py", "--help"],
        cwd=ROOT / "backend",
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "--design-check" in result.stdout


def test_real_contract_freeze_and_publish_loop_uses_tmp_path(tmp_path: Path) -> None:
    from app.factor_research.ledger import ResearchLedger

    module = _runner()
    temp_root = _temp_repo(module, tmp_path)
    prereg = module.freeze_preregistration(temp_root)
    assert prereg.is_file()
    assert module.design_check(temp_root)["preregistration_input_hashes_match"] is True
    published = module.run_study(temp_root)
    assert published["published"]["created"] is True
    result_path = temp_root / published["published"]["result_path"]
    markdown_path = temp_root / published["published"]["markdown_path"]
    assert result_path.is_file() and markdown_path.is_file()
    ledger = ResearchLedger(temp_root / "data")
    ledger.verify()
    rows = [
        row for row in ledger.records() if row.operation == "r687_fold_path_attribution_published"
    ]
    assert len(rows) == 1
    assert rows[0].verdict == "diagnostic_only"
