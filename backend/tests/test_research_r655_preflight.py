from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r655_state_conditioned_reuse.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "research_r655_state_conditioned_reuse",
        RUNNER,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r653a_base_manifest_records_are_twelve_and_hash_valid() -> None:
    module = _runner()
    records = module._base_manifest_records()
    assert len(records) == 12
    assert sum(row["phase"] == "train_fold" for row in records) == 3
    assert sum(row["phase"] == "outer" for row in records) == 9
    assert {row["window"] for row in records if row["phase"] == "train_fold"} == {
        "f1",
        "f2",
        "f3",
    }
    for row in records:
        manifest = ROOT / "data" / row["manifest_path"]
        assert manifest.is_file()
        assert module._sha256(manifest) == row["manifest_sha256"]
        assert row["run_id"]
        assert row["formal_evidence"]["persistence"] == "saved"
        assert row["formal_evidence"]["lookahead"] == "passed"
        assert row["formal_evidence"]["execution_timing"] == "passed"


R655A_RUNNER = ROOT / "scripts" / "research_r655a_state_conditioned_reuse.py"


def _runner_a():
    spec = importlib.util.spec_from_file_location(
        "research_r655a_state_conditioned_reuse",
        R655A_RUNNER,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r655a_execution_contract_matches_r653a_base() -> None:
    module = _runner_a()
    checks = module._execution_contract_checks()
    assert checks["equal"] is True
    assert checks["r655a"]["top_rank"] == 20
    assert checks["r655a"]["max_positions"] == 10
    assert checks["r655a"]["industry_cap"] == 3
    assert checks["base_reuse_mode"] == "published_evidence_plus_deterministic_curve_replay"


def test_r655a_base_reuse_replays_all_twelve_curves_exactly() -> None:
    module = _runner_a()
    base = module.base
    r644 = base._r644()
    loaded = r644._r630()._load_fixed_panel_and_prepared(ROOT)
    reuse = base._base_reuse_binding(
        {
            "service": loaded["service"],
            "candidate_panel": loaded["candidate_panel"],
        }
    )
    assert reuse["record_count"] == 12
    assert reuse["outer_count"] == 9
    assert reuse["fold_count"] == 3
    assert reuse["manifest_hashes_valid"] is True
    assert reuse["curve_exact_match_all"] is True
    assert reuse["reuse_proven"] is True
    assert all(row["curve_exact_match"] for row in reuse["rows"])
    assert all(row["stats_exact_match"] for row in reuse["rows"])
    assert all(row["trade_count_exact_match"] for row in reuse["rows"])


R655B_RUNNER = ROOT / "scripts" / "research_r655b_state_conditioned_reuse.py"


def _runner_b():
    spec = importlib.util.spec_from_file_location(
        "research_r655b_state_conditioned_reuse",
        R655B_RUNNER,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r655b_score_diagnostics_binding_ignores_unstable_ols_float_summaries() -> None:
    module = _runner_b()
    common = {
        "base_score_digest_checks": {"full": {"exact_match": True}},
        "state_coverage": {"train": {"sessions": 649}},
        "score_diagnostics": {"off_or_missing_weight_zero": True},
        "base_reconstruction": {"exact_float_equal": True},
        "state_semantics": {"expanding_median_used": False},
    }
    first = {
        **common,
        "residual_diagnostics": {
            "liquidity": {
                "checks": {"raw_residual_orthogonal_to_core": {"full": True}},
                "algorithm_code_sha256": "a" * 64,
                "ols_by_window": {"full": {"mean_beta": 1.000000000001}},
            }
        },
    }
    second = {
        **common,
        "residual_diagnostics": {
            "liquidity": {
                "checks": {"raw_residual_orthogonal_to_core": {"full": True}},
                "algorithm_code_sha256": "a" * 64,
                "ols_by_window": {"full": {"mean_beta": 1.000000000002}},
            }
        },
    }
    assert module._stable_score_diagnostics_binding(first) == module._stable_score_diagnostics_binding(second)


def test_r655b_execution_contract_matches_r653a_base() -> None:
    module = _runner_b()
    checks = module._execution_contract_checks()
    assert checks["equal"] is True
    assert checks["r655b"]["top_rank"] == 20
    assert checks["r655b"]["max_positions"] == 10
    assert checks["r655b"]["industry_cap"] == 3
    assert checks["base_reuse_mode"] == "published_evidence_plus_deterministic_curve_replay"
