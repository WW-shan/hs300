from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r657_k6_cash_quality.py"
R657A_RUNNER = ROOT / "scripts" / "research_r657a_k6_cash_quality.py"


def _load_runner() -> Any:
    assert RUNNER.is_file(), f"missing R657 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location("research_r657_k6_cash_quality_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_runner_path(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_plan_has_exactly_two_new_variants_and_24_new_runs() -> None:
    module = _load_runner()
    plan = module.run_plan()

    assert set(plan["new_variants"]) == {"k6_cq_w0p10", "k6_cq_w0p25"}
    assert set(plan["reuse_variants"]) == {"base_k6", "k7_cq_w0p25"}
    assert plan["counts"] == {
        "new": 24,
        "reuse": 24,
        "total": 48,
        "per_variant": {
            "base_k6": 12,
            "k6_cq_w0p10": 12,
            "k6_cq_w0p25": 12,
            "k7_cq_w0p25": 12,
        },
    }

    for variant in plan["new_variants"]:
        rows = [row for row in plan["runs"] if row["variant"] == variant]
        assert len(rows) == 12
        assert sum(row["phase"] == "train_fold" for row in rows) == 3
        assert sum(row["phase"] == "outer" for row in rows) == 9


def test_two_new_variants_and_k6_contract_are_frozen() -> None:
    module = _load_runner()
    variants = {row["variant"]: row for row in module.variant_specs()}

    assert variants["k6_cq_w0p10"]["cash_quality_weight"] == 0.10
    assert variants["k6_cq_w0p25"]["cash_quality_weight"] == 0.25
    assert variants["k6_cq_w0p10"]["K"] == 6
    assert variants["k6_cq_w0p25"]["K"] == 6
    assert variants["k6_cq_w0p10"]["w_ep"] == 1.5
    assert variants["k6_cq_w0p25"]["w_ep"] == 1.5
    assert variants["k6_cq_w0p10"]["fallback_w"] == 0.0
    assert variants["k6_cq_w0p25"]["fallback_w"] == 0.0

    assert module.base_contract() == {
        "mode": "K6/w1.5",
        "K": 6,
        "w_ep": 1.5,
        "fallback_w": 0.0,
        "residual_regressor": "core_score/100",
        "residual_min_cross_section": 30,
    }
    assert module.execution_contract() == {
        "top_rank": 20,
        "max_positions": 10,
        "industry_cap": 3,
        "max_hold_days": 60,
        "stop_loss": -0.12,
        "position_sizing": "equal",
        "matching": "open_t+1",
        "leverage": "none",
        "max_exposure_pct": 1.0,
    }


def test_base_and_slot_e_reuse_hashes_match_published_artifacts() -> None:
    module = _load_runner()
    binding = module.reuse_binding()

    base = binding["base_k6"]
    assert base["source_variant"] == "conditional_state_ep_b_k6_w1p5"
    assert base["result_sha256"] == (
        "baea373f9109cd0eccc44eb096387bd86d1040f913dacb4948551464053bfb5e"
    )
    assert base["runner_sha256"] == (
        "8b18d2137de9259e187152057610b0656c307c46ea3c06c3c578a04cc8b22d81"
    )
    assert base["score_binding"]["full"] == (
        "363bb37aeb43e1a8a51e8c29e8bc934297752493b1aff2aa8cae24bdf247c5fa"
    )
    assert len(base["manifest_records"]) == 12
    assert sum(row["phase"] == "outer" for row in base["manifest_records"]) == 9
    assert sum(row["phase"] == "train_fold" for row in base["manifest_records"]) == 3

    slot_e = binding["k7_cq_w0p25"]
    assert slot_e["source_variant"] == "cash_quality_residual_w0p25"
    assert slot_e["slot"] == "E"
    assert slot_e["result_sha256"] == (
        "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
    )
    assert slot_e["runner_sha256"] == (
        "a91d1e7086e8c105388f86d2964fa331422769c83f84f5ec3760ed18ec359596"
    )
    assert slot_e["score_binding"]["full"] == (
        "1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06"
    )
    assert len(slot_e["manifest_records"]) == 12


def test_scoring_uses_r652a_daily_rank_ols_residual_and_composite() -> None:
    module = _load_runner()
    r652a = module._r652a()

    symbols = [f"S{i:03d}" for i in range(40)]
    core = [float(i) for i in range(40)]
    cash_quality = [float((i * 17) % 41) for i in range(40)]
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 3)] * 40,
            "symbol": symbols,
            "core_score": core,
            "_n_active": [6] * 40,
            "_fallback": [False] * 40,
            "_core_numerator": [10.0] * 40,
            "_core_denominator": [1.0] * 40,
            "_r657_rank_ep_raw": [i / 39.0 for i in range(40)],
            "uf_cash_quality": cash_quality,
        }
    )

    scored, diagnostics = module.materialize_cash_quality_scores(frame)
    assert diagnostics["residual_min_cross_section"] == 30
    assert diagnostics["reused_helper"] == "R652A._residualize_rank_against_core"

    residual_corr = (
        scored.select(
            pl.corr("_r657_cash_quality_residual_raw", "core_score")
        ).item()
    )
    assert abs(float(residual_corr)) < 1e-10

    ep_weight = (
        pl.when(pl.col("_fallback"))
        .then(0.0)
        .otherwise(pl.when(pl.col("_n_active") >= 6).then(1.5).otherwise(0.0))
    )
    expected = scored.select(
        r652a._score_expr(
            numerator=pl.col("_core_numerator"),
            denominator=pl.col("_core_denominator"),
            ep_weight=ep_weight,
            ep_rank=pl.col("_r657_rank_ep_raw"),
            candidate_weight=0.25,
            candidate_rank=pl.col("_r657_rank_cash_quality_residual"),
        ).alias("expected")
    ).to_series()
    actual = scored[module.SCORE_FIELDS["k6_cq_w0p25"]]
    assert actual.to_list() == pytest.approx(expected.to_list(), abs=1e-12)


def test_run_entry_delegates_to_r578_and_rejects_bad_formal_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_runner()
    calls: list[dict[str, Any]] = []

    def fake_run_window(runtime: Any, service: Any, prepared: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append({"runtime": runtime, "service": service, "prepared": prepared, **kwargs})
        return {
            "formal_evidence": {
                "run_id": "1234567890",
                "manifest_sha256": "a" * 64,
                "persistence": "saved",
                "lookahead": "passed",
                "execution_timing": "passed",
            }
        }

    monkeypatch.setattr(module, "_r578", lambda: SimpleNamespace(_run_window=fake_run_window))
    result = module.run_backtest_window(
        runtime={"runtime": True},
        service=object(),
        prepared=object(),
        score_field=module.SCORE_FIELDS["k6_cq_w0p10"],
        start=date(2022, 5, 5),
        end=date(2022, 12, 31),
        cost_label="2x",
        label="r657_test",
    )
    assert result["formal_evidence"]["persistence"] == "saved"
    assert calls[0]["sizing"] == "equal"
    assert calls[0]["score_field"] == module.SCORE_FIELDS["k6_cq_w0p10"]

    monkeypatch.setattr(
        module,
        "_r578",
        lambda: SimpleNamespace(_run_window=lambda *args, **kwargs: {"formal_evidence": {}}),
    )
    with pytest.raises(RuntimeError, match="formal evidence"):
        module.run_backtest_window(
            runtime={},
            service=object(),
            prepared=object(),
            score_field=module.SCORE_FIELDS["k6_cq_w0p25"],
            start=date(2022, 5, 5),
            end=date(2022, 12, 31),
            cost_label="2x",
            label="r657_bad",
        )


def test_dry_diagnostic_never_starts_a_backtest(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load_runner()

    def forbidden(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("dry diagnostic must not run a backtest")

    binding = {
        variant: {
            "result_sha256": "1" * 64,
            "runner_sha256": "2" * 64,
            "manifest_records": [{"run_id": f"{index:010d}"} for index in range(12)],
            "manifest_set_sha256": "3" * 64,
        }
        for variant in ("base_k6", "k7_cq_w0p25")
    }
    monkeypatch.setattr(module, "run_backtest_window", forbidden)
    monkeypatch.setattr(module, "reuse_binding", lambda root=None: binding)
    report = module.dry_diagnostic()
    assert report["status"] == "dry_diagnostic_only"
    assert report["counts"]["new"] == 24
    assert report["counts"]["reuse"] == 24
    assert report["counts"]["total"] == 48
    assert report["backtests_started"] == 0
    assert report["output_policy"]["active_version"] is None


def test_sidecar_verification_fails_closed(tmp_path: Path) -> None:
    module = _load_runner()
    artifact = tmp_path / "artifact.json"
    artifact.write_text("{}\n", encoding="utf-8")
    artifact.with_name(artifact.name + ".sha256").write_text(
        f"{'0' * 64}  {artifact.name}\n", encoding="ascii"
    )
    with pytest.raises(RuntimeError, match="sidecar"):
        module.verify_sidecar(artifact)

    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    artifact.with_name(artifact.name + ".sha256").write_text(
        f"{digest}  {artifact.name}\n", encoding="ascii"
    )
    assert module.verify_sidecar(artifact) == digest


def test_stage2_freezes_all_seven_windows_and_execution_order() -> None:
    module = _load_runner()
    windows = module.all_windows()

    assert list(windows) == ["full", "train", "validation", "recent", "f1", "f2", "f3"]
    assert {name: spec["kind"] for name, spec in windows.items()} == {
        "full": "outer",
        "train": "outer",
        "validation": "outer",
        "recent": "outer",
        "f1": "train_internal_fold",
        "f2": "train_internal_fold",
        "f3": "train_internal_fold",
    }
    assert module.execution_steps() == (
        "freeze_preregistration",
        "preflight",
        "nonevidence_diagnostic",
        "formal_new_runs_24",
        "replay_reused_curves_24",
        "train_only_selection",
        "standard_validation",
        "publish_48_evidence_records",
    )


def test_stage2_contract_has_no_validation_or_monthly_hard_gate() -> None:
    module = _load_runner()
    design = module.scientific_design()

    assert design["selection_protocol"]["selection_scope"] == "train_only"
    assert design["selection_protocol"]["validation_used_for_selection"] is False
    assert design["selection_protocol"]["recent_used_for_selection"] is False
    assert design["validation_policy"]["role"] == "confirm_only_no_reselection"
    assert design["diagnostic_policy"] == {
        "monthly": "diagnostic_only_no_veto",
        "bootstrap": "diagnostic_only_no_veto",
        "time_concentrated": "diagnostic_only_no_veto",
        "correlation": "diagnostic_only_no_veto",
        "cost_5x": "stress_disclosure_only",
    }


def test_stage2_budget_and_reuse_replay_are_frozen() -> None:
    module = _load_runner()
    design = module.scientific_design()

    assert design["run_budget"] == {
        "nonevidence_diagnostic_runs": 1,
        "new_formal_runs": 24,
        "reused_evidence_runs": 24,
        "reused_curve_replay_runs": 24,
        "published_evidence_runs": 48,
    }
    assert design["reuse_policy"]["require_curve_sha_match"] is True
    assert design["reuse_policy"]["require_stats_match"] is True
    assert design["reuse_policy"]["require_trade_count_match"] is True
    assert design["reuse_policy"]["failure_mode"] == "write_attempt_then_R657A"


def test_attempt_record_is_immutable(tmp_path: Path) -> None:
    module = _load_runner()
    path = tmp_path / "r657_attempt1_failure.json"
    first = module.write_attempt(path, RuntimeError("first"), preregistration_sha256=None)
    assert first == path
    assert path.is_file()
    assert path.with_name(path.name + ".sha256").is_file()

    with pytest.raises(FileExistsError):
        module.write_attempt(path, RuntimeError("second"), preregistration_sha256=None)


def test_r657a_has_new_identity_and_fixed_runtime_preflight() -> None:
    module = _load_runner_path(R657A_RUNNER, "research_r657a_k6_cash_quality_test")
    assert module.RESEARCH_ID == "R657A"
    assert module.RUNNER == "scripts/research_r657a_k6_cash_quality.py"
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "r657a_k6_cash_quality_preregistration.json"
    )
    source = R657A_RUNNER.read_text(encoding="utf-8")
    assert 'loaded["runtime_code_binding"].get("code_sha256")' in source
    assert 'loaded["runtime_code_binding"].get("files")' in source


def test_frozen_r657_runner_hash_still_matches_preregistration() -> None:
    prereg_path = ROOT / "data/factor_research/research/r657_k6_cash_quality_preregistration.json"
    payload = json.loads(prereg_path.read_text(encoding="utf-8"))
    assert hashlib.sha256(RUNNER.read_bytes()).hexdigest() == payload["runner_sha256"]
    assert not (ROOT / "data/factor_research/research/r657_k6_cash_quality_result.json").exists()
