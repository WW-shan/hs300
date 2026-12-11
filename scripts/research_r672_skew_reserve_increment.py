#!/usr/bin/env python3
"""R672 fixed 5% low-skew increments over the existing K7/R659A research chain.

This thin runner only declares R672's study.  Shared scoring, execution, replay,
risk analysis and publication remain in the existing research modules.  No
portfolio return is calculated before the immutable preregistration is frozen.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r668_revenue_growth_increment as shared  # noqa: E402
import research_r672_scoring as scoring  # noqa: E402
import research_r672_skew_reserve_config as config  # noqa: E402

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
)

_ORIGINAL_SHARED_LOAD_PREPARED = shared._load_prepared

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = config.RESEARCH_ID
RUNNER = "scripts/research_r672_skew_reserve_increment.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r672_skew_reserve_increment_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r672_skew_reserve_increment_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name("r672_skew_reserve_increment_attempt.json")
FACTOR_SET_ID = "research_ep_gated_v1"
FACTOR_SET_VERSION = 9
FACTOR_SET_PARENT_VERSION = 4
V9_FILE_SHA256 = "b35f4d885cacc1da49da54f8bbddb227e9824222335640129826d13cfbce3f40"
RESOLVER_DEFINITION_FINGERPRINT = "sha256:e6683ab1403751c7596791eaec53397a91826f44de4eb1d21c027917fa434534"
R671A2_RESULT_SHA256 = "3cb0b01173258af3f6fbe22b77e2391238aba956f1b3a5a3a3af66d9555ca345"
R671A2_PREREGISTRATION_SHA256 = "4fc361462fd91616b76d05fe2cd2cb77636dd81d75a9e6b76d6e86158f0d88ab"
R671A2_MARKDOWN_SHA256 = "f5aa7d85241ef3b0870802dae94b9618df10266aa6c18f38597b13d3102ecc67"
R671A2_RUNNER_SHA256 = "a16744e7c4b541417f3195bc4ecdfe19cbe5f61401448b40abf2359cf7696818"
R662R5_RESULT_SHA256 = "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
R662R5_PREREGISTRATION_SHA256 = "dbfbd18b6fd2f6609ec1bb10b98f7f8ed5e7420ea26af050b08f85da31a965f8"
R663C_RESULT_SHA256 = "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297"
R663C_PREREGISTRATION_SHA256 = "967e7f17d2cd32ded0bf351fd1a2adf3c942f987669d788359c8131a8c8c0c86"
R664B_RESULT_SHA256 = "dba0728b16cc80e379c137d0eb6f9d8da7cf1bc0ff16ba6901305f39013263e5"
R664B_PREREGISTRATION_SHA256 = "8a0ddcdc67c4055a85d11b75285e21826dff464a062a910fb2d75ad3a411f9db"
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-12-r672-skew-reserve-increment.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-12-r672-skew-reserve-increment.md"
VARIANT_ORDER = (shared.BASE_VARIANT, *config.NEW_VARIANTS)
SCORE_FIELDS = {
    shared.BASE_VARIANT: shared.base.SCORE_FIELDS[shared.BASE_VARIANT],
    config.NEW_VARIANTS[0]: "r672_ret_skew_raw_w0p05_score",
    config.NEW_VARIANTS[1]: "r672_ret_skew_residual_w0p05_score",
}
RAW_RANK_FIELD = "_r672_ret_skew_low_rank"
RESIDUAL_RAW_FIELD = "_r672_ret_skew_rank_core_residual_raw"
RESIDUAL_RANK_FIELD = "_r672_ret_skew_rank_core_residual_rank"


def variant_specs() -> tuple[dict[str, Any], ...]:
    rows = [
        {
            "variant": shared.BASE_VARIANT,
            "kind": "base",
            "source": "R659A p10/c3 via R657A K7 cash-quality residual 0.25",
            "max_positions": shared.BASE_MAX_POSITIONS,
            "industry_cap": shared.BASE_INDUSTRY_CAP,
            "candidate_key": None,
            "mode": None,
            "candidate_weight": 0.0,
            "score_field": shared.base.SCORE_FIELDS[shared.BASE_VARIANT],
        }
    ]
    for variant, mode in ((config.NEW_VARIANTS[0], "raw"), (config.NEW_VARIANTS[1], "residual")):
        rows.append(
            {
                "variant": variant,
                "kind": "single",
                "source": f"R672 {config.FACTOR_ID} low {mode} fixed 0.05 overlay",
                "max_positions": shared.BASE_MAX_POSITIONS,
                "industry_cap": shared.BASE_INDUSTRY_CAP,
                "candidate_key": "ret_skew",
                "mode": mode,
                "candidate_weight": config.CANDIDATE_WEIGHT,
                "score_field": SCORE_FIELDS[variant],
            }
        )
    return tuple(rows)


def run_plan() -> dict[str, Any]:
    runs: list[dict[str, Any]] = []
    for spec in variant_specs():
        for fold in shared.FOLDS:
            runs.append({"phase": "train_fold", "variant": spec["variant"], "window": fold["id"], "cost": "2x"})
        for window, costs in shared._OUTER_COSTS.items():
            for cost in costs:
                runs.append({"phase": "outer", "variant": spec["variant"], "window": window, "cost": cost})
    new_runs = [row for row in runs if row["variant"] in config.NEW_VARIANTS]
    reuse_runs = [row for row in runs if row["variant"] == shared.BASE_VARIANT]
    counts = {"new": len(new_runs), "reuse": len(reuse_runs), "total": len(runs),
              "per_variant": {spec["variant"]: sum(row["variant"] == spec["variant"] for row in runs) for spec in variant_specs()}}
    expected = {"new": 24, "reuse": 12, "total": 36,
                "per_variant": {variant: 12 for variant in VARIANT_ORDER}}
    if counts != expected:
        raise RuntimeError(f"R672 frozen run budget changed: {counts}")
    return {"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "base_variant": shared.BASE_VARIANT,
            "new_variants": config.NEW_VARIANTS, "runs": runs, "new_runs": new_runs,
            "reuse_runs": reuse_runs, "counts": counts}


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R672 is a fixed historical diagnostic_simulation, not project_formal or synthetic_market_stress; GBM is not applicable.",
        },
        "parameter_mc": {
            "required": False,
            "status": "fixed_frozen",
            "reason": "R672 has exactly two fixed alternatives; train-only return-first selection and deterministic equity-curve bootstrap are disclosed.",
        },
    }


def run_new_formal_runs(binding: dict[str, Any], *, observed_manifests: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    service = binding["service"]
    hs300 = shared._r644()._r554()._load_hs300_returns(service)
    equal_weight = shared._r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    specs = {row["variant"]: row for row in variant_specs()}
    runs: dict[str, dict[str, Any]] = {}
    for row in run_plan()["new_runs"]:
        spec = specs[row["variant"]]
        if row["phase"] == "train_fold":
            fold = next(fold for fold in shared.FOLDS if fold["id"] == row["window"])
            start, end = fold["start"], fold["end"]
        else:
            start, end = shared.OUTER_WINDOWS[row["window"]]
        label = f"r672_{row['variant']}_{row['window']}_{row['cost']}"
        print(f"R672: running {label}", flush=True)
        run = shared._run_window(
            runtime=binding["runtime_fixed"], service=service,
            prepared=binding["prepared_by_window"][row["window"]],
            score_field=spec["score_field"], start=start, end=end,
            cost_label=row["cost"], label=label,
        )
        runs[f"{row['variant']}|{row['window']}|{row['cost']}"] = shared._record_formal_run(
            binding, run, phase=row["phase"], spec=spec, window=row["window"],
            cost=row["cost"], hs300=hs300, equal_weight=equal_weight,
            observed_manifests=observed_manifests,
        )
    if len(runs) != 24:
        raise RuntimeError("R672 new formal run count changed")
    return runs


def _source_bindings(root: Path) -> dict[str, Any]:
    paths = {
        "r661a_result": root / "data/factor_research/research/r661a_full_library_incremental_screen_result.json",
        "r661a_prereg": root / "data/factor_research/research/r661a_full_library_incremental_screen_preregistration.json",
        "r661a_markdown": root / "data/factor_research/research/r661a_full_library_incremental_screen_result.md",
        "r661a_runner": root / "scripts/research_r661a_full_library_incremental_screen.py",
        "r671a2_result": root / "data/factor_research/research/r671a2_skew_reserve_lineage_result.json",
        "r671a2_prereg": root / "data/factor_research/research/r671a2_skew_reserve_lineage_preregistration.json",
        "r671a2_markdown": root / "data/factor_research/research/r671a2_skew_reserve_lineage_result.md",
        "r671a2_runner": root / "scripts/research_r671a2_skew_reserve_lineage.py",
    }
    expected = {
        "r661a_result": shared.R661A_RESULT_SHA256,
        "r661a_prereg": shared.R661A_PREREGISTRATION_SHA256,
        "r661a_markdown": shared.R661A_MARKDOWN_SHA256,
        "r661a_runner": shared.R661A_RUNNER_SHA256,
        "r671a2_result": R671A2_RESULT_SHA256,
        "r671a2_prereg": R671A2_PREREGISTRATION_SHA256,
        "r671a2_markdown": R671A2_MARKDOWN_SHA256,
        "r671a2_runner": R671A2_RUNNER_SHA256,
    }
    for key, digest in expected.items():
        actual = shared.sha256(paths[key])
        if actual != digest:
            raise RuntimeError(f"R672 source {key} changed: {actual} != {digest}")
        if not key.endswith("_runner"):
            shared.verify_sidecar(paths[key])
    result = json.loads(paths["r671a2_result"].read_text(encoding="utf-8"))
    candidate = result["metrics"]["candidate"]
    if (result["conclusion"], result["gate_results"]["watch_candidate"], candidate["factor_id"],
        candidate["direction"], candidate["definition_fingerprint"]) != (
            "watch_only", True, config.FACTOR_ID, config.DIRECTION,
            config.CATALOG_DEFINITION_FINGERPRINT,
    ):
        raise RuntimeError("R672 source is not the frozen R671A2 low-skew watch")
    return {"paths": {key: str(path.relative_to(root)) for key, path in paths.items()},
            "sha256": {key: shared.sha256(path) for key, path in paths.items()},
            "watch_candidate": candidate, "negative_disclosure": result["metrics"]["statistics"]}


def _load_prepared(root: Path | None = None) -> dict[str, Any]:
    loaded = _ORIGINAL_SHARED_LOAD_PREPARED(root)
    coverage = loaded["candidate_coverage"].pop("revenue_growth")
    loaded["candidate_coverage"][config.FACTOR_ID] = coverage
    materialization = loaded["materialization"]
    materialization["candidate_coverage_full"][config.FACTOR_ID] = materialization[
        "candidate_coverage_full"
    ].pop("revenue_growth")
    return loaded


def _raw_residual_daily_rank_correlation(panel: Any) -> dict[str, Any]:
    rows = panel.group_by("date").agg(
        shared.pl.corr(shared.pl.col(shared.RAW_RANK_FIELD), shared.pl.col(shared.RESIDUAL_RANK_FIELD)).alias("correlation")
    ).filter(shared.pl.col("correlation").is_not_null() & shared.pl.col("correlation").is_finite()).sort("date")
    if rows.height == 0:
        return {"n_dates": 0, "mean": None, "mean_abs": None, "max_abs": None}
    values = rows["correlation"].to_numpy().astype(float)
    return {"n_dates": rows.height, "mean": float(shared.np.mean(values)),
            "mean_abs": float(shared.np.mean(shared.np.abs(values))),
            "max_abs": float(shared.np.max(shared.np.abs(values)))}


def _build_parameter_validation_artifacts(parameter_mc: dict[str, Any], output_directory: Path) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    if not points:
        raise RuntimeError("R672 parameter artifacts require a non-empty grid")
    output = Path(output_directory)
    built = shared.build_standard_parameter_artifacts(
        {"points": points, "bootstrap": parameter_mc.get("bootstrap") or {}},
        output,
        prefix="r672_skew_reserve_increment",
    )
    if len(built) != 3:
        raise RuntimeError("R672 standard parameter artifacts require exactly three PNGs")
    paths = [output / str(item["path"]) for item in built]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R672 standard parameter artifact is missing or empty")
    if parameter_mc.get("selected") is None:
        shared.base._annotate_no_selected_candidate(paths)
    manifest = [{"kind": str(item["kind"]), "path": path.name, "sha256": shared.sha256(path)}
                for item, path in zip(built, paths, strict=True)]
    attachments = [(str(item["path"]), path.read_bytes()) for item, path in zip(manifest, paths, strict=True)]
    if any(not content.startswith(b"\x89PNG\r\n\x1a\n") for _, content in attachments):
        raise RuntimeError("R672 standard parameter artifact is not a PNG")
    return manifest, attachments


def _publish_with_retry(*, data_dir: Path, preregistration_path: Path,
                        result: ResearchResultEnvelope, markdown: str,
                        attachments: list[tuple[str, bytes]]) -> Any:
    if not attachments:
        raise RuntimeError("R672 publication requires non-empty parameter artifacts")
    for attempt in range(10):
        try:
            return shared.publish_research_artifacts(
                data_dir,
                preregistration_path=preregistration_path,
                result=result,
                markdown=markdown,
                operation="r672_skew_reserve_increment_published",
                attachments=attachments,
            )
        except shared.FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(f"R672: ledger lock busy; retry {attempt + 2}/10 in {delay}s", file=sys.stderr, flush=True)
            shared.time.sleep(delay)
    raise RuntimeError("unreachable")


def _activate() -> None:
    """Adapt the frozen R668 module in-memory; never rewrite its bytes."""
    shared.RESEARCH_ID = RESEARCH_ID
    shared.FACTOR_ID = config.FACTOR_ID
    shared.DIRECTION = config.DIRECTION
    shared.CANDIDATE_WEIGHT = config.CANDIDATE_WEIGHT
    shared.NEW_VARIANTS = config.NEW_VARIANTS
    shared.VARIANT_ORDER = VARIANT_ORDER
    shared.SCORE_FIELDS = SCORE_FIELDS
    shared.RAW_RANK_FIELD = RAW_RANK_FIELD
    shared.RESIDUAL_RAW_FIELD = RESIDUAL_RAW_FIELD
    shared.RESIDUAL_RANK_FIELD = RESIDUAL_RANK_FIELD
    shared.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    shared.PREREG_PATH = PREREG_PATH
    shared.RESULT_PATH = RESULT_PATH
    shared.MARKDOWN_PATH = MARKDOWN_PATH
    shared.FACTOR_SET_VERSION = FACTOR_SET_VERSION
    shared.FACTOR_SET_PARENT_VERSION = FACTOR_SET_PARENT_VERSION
    shared.V8_FILE_SHA256 = V9_FILE_SHA256
    shared.RESOLVER_DEFINITION_FINGERPRINT = RESOLVER_DEFINITION_FINGERPRINT
    shared.variant_specs = variant_specs
    shared.run_plan = run_plan
    shared.selection_protocol = scoring.selection_protocol
    shared.select_incremental_risk_return = scoring.select_incremental_risk_return
    shared.candidate_rank_frame = lambda frame: scoring.candidate_rank_frame(frame, RAW_RANK_FIELD)
    shared.residualize_candidate_rank = lambda frame: scoring.residualize_candidate_rank(
        frame, RAW_RANK_FIELD, RESIDUAL_RAW_FIELD, RESIDUAL_RANK_FIELD
    )
    shared._source_bindings = _source_bindings
    shared._candidate_binding = _candidate_binding
    shared._load_prepared = _load_prepared
    shared.verify_factor_set_v8 = verify_factor_set_v9
    shared.verify_r668_supporting_hashes = verify_supporting_hashes
    shared._scientific_design = _scientific_design
    shared._preregistration_payload = _preregistration_payload
    shared._result_source_hashes = _result_source_hashes
    shared.known_limits = known_limits
    shared._render_markdown = _render_markdown
    shared.validation_confirmation = validation_confirmation
    shared.run_new_formal_runs = run_new_formal_runs
    shared.standard_validation_declaration = standard_validation_declaration
    shared._build_parameter_validation_artifacts = _build_parameter_validation_artifacts


def output_policy() -> dict[str, Any]:
    return {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False}


def selection_protocol() -> dict[str, Any]:
    return scoring.selection_protocol()


def verify_factor_set_v9(root: Path = ROOT) -> dict[str, Any]:
    path = root / "data/factor_research/sets" / FACTOR_SET_ID / "versions" / "v0009.json"
    if shared.verify_sidecar(path) != V9_FILE_SHA256:
        raise RuntimeError("R672 factor-set v9 bytes changed")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if (payload["set_id"], payload["version"], payload["parent_version"]) != (FACTOR_SET_ID, 9, 4):
        raise RuntimeError("R672 factor-set identity changed")
    member = next(row for row in payload["members"] if row["factor_id"] == config.FACTOR_ID)
    expected = (config.DIRECTION, config.CANDIDATE_WEIGHT, "watch", True, RESOLVER_DEFINITION_FINGERPRINT)
    actual = (member["direction"], float(member["weight"]), member["membership_status"], member["research_only"], member["definition_fingerprint"])
    if actual != expected:
        raise RuntimeError("R672 member is not the frozen low 0.05 watch definition")
    if payload["scope"].get("universe") != "fixed_r661a_283":
        raise RuntimeError("R672 must not reselect from the mutable current-member cache")
    head = json.loads((path.parents[1] / "head.json").read_text(encoding="utf-8"))
    if head["watch_version"] != 4 or head["active_version"] is not None:
        raise RuntimeError("R672 must not move shared watch head or activate")
    return {"file_sha256": V9_FILE_SHA256, "content_sha256": payload["content_sha256"], "version": 9,
            "parent_version": 4, "watch_head_version": head["watch_version"], "active_version": None,
            "member": member, "scope": payload["scope"]}


def verify_supporting_hashes(root: Path = ROOT) -> dict[str, str]:
    if not PREREG_PATH.is_file():
        raise RuntimeError("R672 supporting verification requires a frozen preregistration")
    expected = json.loads(PREREG_PATH.read_text(encoding="utf-8"))["input_hashes"]
    paths = {
        "r672_scoring_helper_sha256": ROOT / "scripts/research_r672_scoring.py",
        "r672_config_sha256": ROOT / "scripts/research_r672_skew_reserve_config.py",
        "r672_shared_execution_sha256": ROOT / "scripts/research_r668_revenue_growth_increment.py",
        "r672_shared_scoring_sha256": ROOT / "scripts/research_r668_scoring.py",
        "r672_tests_sha256": ROOT / "backend/tests/test_research_r672_skew_reserve_increment.py",
        "r672_scoring_tests_sha256": ROOT / "backend/tests/test_research_r672_scoring.py",
        "r672_factor_set_tests_sha256": ROOT / "backend/tests/test_research_r672_factor_set.py",
        "r672_spec_sha256": SPEC_PATH,
        "r672_plan_sha256": PLAN_PATH,
        "r672_shared_execution_tests_sha256": ROOT / "backend/tests/test_research_r668_revenue_growth_increment.py",
    }
    actual = {key: shared.sha256(path) for key, path in paths.items()}
    for key, value in actual.items():
        if expected.get(key) != value:
            raise RuntimeError(f"R672 supporting bytes changed after freeze: {key}")
    return actual


def _candidate_binding(root: Path) -> dict[str, Any]:
    result = json.loads((root / "data/factor_research/research/r671a2_skew_reserve_lineage_result.json").read_text(encoding="utf-8"))
    candidate = result["metrics"]["candidate"]
    if (candidate["factor_id"], candidate["direction"], candidate["definition_fingerprint"]) != (
        config.FACTOR_ID, config.DIRECTION, config.CATALOG_DEFINITION_FINGERPRINT
    ):
        raise RuntimeError("R672 candidate lineage changed")
    return {**candidate, "weight": config.CANDIDATE_WEIGHT, "research_only": True,
            "coverage_full": candidate["source_coverage_ratio_full"],
            "source_disposition": "weak_diagnostic_reserve_not_state_candidate",
            "residual_semantics": config.RESIDUAL_SEMANTICS,
            "prior_negative": ["R249_60d_low_skew", "R261_low_lottery_composite", "R663_lottery_shape_exclusion"],
            "r671a2_train_partial_nw_t": candidate["source_train_partial_nw_t"],
            "r671a2_validation_partial_nw_t": candidate["source_validation_partial_nw_t"],
            "max_ret_train_rank_corr": result["metrics"]["correlation_disclosure"]["max_ret_20d"]["mean_signed"]}


def _scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "question": "Can low 20-day skew improve the frozen K7 portfolio after cost with adequate return-risk compensation?",
        "hypothesis": "A fixed small raw or K7-rank-residual skew overlay may add return; weak statistical watch is not portfolio proof.",
        "base": "R659A p10/c3 plus R657A K7 cash-quality 0.25 prepared score",
        "factor_id": config.FACTOR_ID, "direction": config.DIRECTION, "candidate_weight": config.CANDIDATE_WEIGHT,
        "variant_families": {"raw": "daily low percentile rank", "residual": "daily low rank OLS against rank(core_score), residual high rank"},
        "residual_semantics": config.RESIDUAL_SEMANTICS,
        "windows": {**{name: {"start": str(start), "end": str(end)} for name, (start, end) in shared.OUTER_WINDOWS.items()},
                     **{fold["id"]: {"start": str(fold["start"]), "end": str(fold["end"])} for fold in shared.FOLDS}},
        "execution": shared.FROZEN_EXECUTION,
        "run_budget": run_plan()["counts"],
        "selection": selection_protocol(),
        "validation_policy": {"selected_excess": ">0", "selected_minus_base": ">0", "no_tolerance_confirmation": True},
        "negative_knowledge": ["R249_60d_skew", "R261_low_lottery_composite", "R663_lottery_shape_exclusion", "R662R5_negative_increment_selector", "R663C_single_fold_veto", "R664B_fixed_005_negative_knowledge", "R668_fixed_005_negative_knowledge"],
        "risk_profile": ["annualized_return", "annualized_excess", "cumulative_excess", "sharpe", "excess_sharpe", "sortino", "calmar", "max_drawdown", "tracking_error", "avg_win_loss_ratio", "profit_factor", "win_rate", "upside_capture", "downside_capture", "2x", "3x", "5x"],
        "broad_vetoes_forbidden": ["monthly_profit", "single_fold_sharpe", "single_window_mdd", "bootstrap", "concentration"],
        "standard_validation": standard_validation_declaration(),
        "data_policy": {"cutoff": str(shared.CUTOFF), "local_only": True, "network": False, "schedule": False, "hs300_dynamic_filter": False, "fixed_symbols": 283},
    }


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = shared._load_prepared(root)
    source = loaded["source_binding"]
    design = _scientific_design()
    hashes, comparison = shared._merge_bound_input_hashes(source["input_hashes"], shared._r661a()._input_hashes(root))
    shared.verify_current_runtime_code(source["runtime_code_binding"])
    hashes.update({
        "r671a2_result_sha256": R671A2_RESULT_SHA256,
        "r671a2_preregistration_sha256": R671A2_PREREGISTRATION_SHA256,
        "r671a2_runner_sha256": R671A2_RUNNER_SHA256,
        "r662r5_result_sha256": R662R5_RESULT_SHA256,
        "r662r5_preregistration_sha256": R662R5_PREREGISTRATION_SHA256,
        "r663c_result_sha256": R663C_RESULT_SHA256,
        "r663c_preregistration_sha256": R663C_PREREGISTRATION_SHA256,
        "r664b_result_sha256": R664B_RESULT_SHA256,
        "r664b_preregistration_sha256": R664B_PREREGISTRATION_SHA256,
        "r672_factor_set_v9_sha256": V9_FILE_SHA256,
        "r672_score_binding_sha256": loaded["score_fingerprint"],
        "r672_score_diagnostics_sha256": shared.canonical_sha256(loaded["score_diagnostics"]),
        "r672_run_plan_sha256": shared.canonical_sha256(run_plan()),
        "r672_selection_protocol_sha256": shared.canonical_sha256(selection_protocol()),
        "r672_scientific_design_sha256": shared.canonical_sha256(design),
        **verify_supporting_hashes_without_freeze(),
    })
    sections = shared.preregistration_selection_sections()
    snapshot = copy.deepcopy(source["snapshot_binding"])
    sample_windows = {window: {"start": spec["start"], "end": spec["end"], "load_start": loaded["prepared_matrix"][window]["start"], "load_end": loaded["prepared_matrix"][window]["end"], "sessions": loaded["prepared_matrix"][window]["dates"]} for window, spec in design["windows"].items()}
    gates = {**source["source_payloads"]["r657a"].get("gates", {}), **sections["gates"],
             "formal_chain": {"new_runs": 24, "base_replays": 12, "entrypoint": "StrategyBacktestService.run_with_evidence", "guard": "require_formal_evidence", "manifest_sha256_required": True, "run_id_required": True, "typed_config_required": True, "base_replay_checks_nonempty": True},
             "selection_scope": "train_only", "validation_used_for_selection": False, "recent_used_for_selection": False,
             "known_limits": known_limits()}
    helper_paths = ["scripts/research_r672_scoring.py", "scripts/research_r672_skew_reserve_config.py", "scripts/research_r668_revenue_growth_increment.py", "scripts/research_r668_scoring.py", "scripts/research_r664_factor_reuse.py"]
    return ResearchPreregistration.model_validate({
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "question": design["question"], "hypothesis": design["hypothesis"], "study_scope": "research_only",
        "runner": RUNNER, "runner_sha256": shared.sha256(Path(__file__).resolve()),
        "data_source": "project_local_fixed_283_R661A_R657A_R659A_R671A2_cutoff_2026_11_05_no_network",
        "input_hashes": hashes,
        "parameters": {**design, **sections["parameters"], "portfolio_binding_required": True, "known_limits": known_limits(),
                       "prepared_matrix_binding": {"windows": loaded["prepared_matrix"], "score_binding": loaded["score_binding"]},
                       "bound_research_helpers": {path: {"owner_research_id": RESEARCH_ID, "role": "R672 scoring or existing shared execution; no independent portfolio evidence", "sha256": shared.sha256(ROOT / path)} for path in helper_paths},
                       "runtime_code_binding": source["runtime_code_binding"], "snapshot_binding": snapshot,
                       "current_runtime_verified": True, "universe": source["universe"], "input_hash_comparison": comparison,
                       "source_hashes": loaded["r668_sources"], "candidate_coverage": loaded["candidate_coverage"],
                       "score_diagnostics": loaded["score_diagnostics"], "output_policy": output_policy()},
        "sample": {"coverage": source["universe"]["coverage_window"], "windows": sample_windows, "pit_end": str(shared.CUTOFF), "universe_policy": "fixed_r661a_283", "historical_pit_claim": False, "survivorship_bias": "acknowledged", "symbols": 283, "hs300": False},
        "execution": {"matching": "open_t+1", "cost_multiplier": 2, "cost_stress_multiplier": 3, "cost_warning_multiplier": 5, "leverage": "none", "max_exposure_pct": 1.0},
        "gates": gates,
        "falsification_checks": ["two fixed low-skew raw/rank-core-residual 0.05 alternatives only", "mean and compounded train incremental returns must both be positive", "single-fold Sharpe, month, MDD, bootstrap and concentration are not standalone vetoes", "24 new formal plus 12 exact base replay", "fixed 283, hs300=False, no current cache selection", "positive validation absolute excess and increment required for confirmation", "no network, schedule, orders, paper targets or active version"],
        "output_policy": output_policy(), "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }).model_dump(mode="json")


def verify_supporting_hashes_without_freeze() -> dict[str, str]:
    paths = {
        "r672_scoring_helper_sha256": ROOT / "scripts/research_r672_scoring.py",
        "r672_config_sha256": ROOT / "scripts/research_r672_skew_reserve_config.py",
        "r672_shared_execution_sha256": ROOT / "scripts/research_r668_revenue_growth_increment.py",
        "r672_shared_scoring_sha256": ROOT / "scripts/research_r668_scoring.py",
        "r672_tests_sha256": ROOT / "backend/tests/test_research_r672_skew_reserve_increment.py",
        "r672_scoring_tests_sha256": ROOT / "backend/tests/test_research_r672_scoring.py",
        "r672_factor_set_tests_sha256": ROOT / "backend/tests/test_research_r672_factor_set.py",
        "r672_spec_sha256": SPEC_PATH,
        "r672_plan_sha256": PLAN_PATH,
        "r672_shared_execution_tests_sha256": ROOT / "backend/tests/test_research_r668_revenue_growth_increment.py",
    }
    return {key: shared.sha256(path) for key, path in paths.items()}


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R672 frozen study must run against the repository root")
    digest = shared.verify_sidecar(PREREG_PATH)
    frozen = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != shared.sha256(Path(__file__).resolve()):
        raise RuntimeError("R672 runner changed after preregistration")
    verify_supporting_hashes(root)
    expected = ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R672 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": digest}


def freeze_preregistration() -> Path:
    payload = _preregistration_payload()
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    shared.base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def dry_diagnostic() -> dict[str, Any]:
    return {"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "status": "design_only_no_portfolio_returns",
            "design": _scientific_design(), "counts": run_plan()["counts"], "output_policy": output_policy()}


def binding_summary() -> dict[str, Any]:
    loaded = _load_prepared(ROOT)
    return {"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "status": "binding_only_no_portfolio_returns",
            "counts": run_plan()["counts"], "candidate": loaded["candidate_binding"],
            "factor_set": {key: loaded["factor_set"][key] for key in ("file_sha256", "content_sha256", "version", "parent_version", "watch_head_version", "active_version")},
            "candidate_coverage": loaded["candidate_coverage"], "score_fingerprint": loaded["score_fingerprint"],
            "prepared_matrix": loaded["prepared_matrix"], "score_binding": loaded["score_binding"],
            "base_score_reconstruction_max_abs_diff": loaded["score_diagnostics"]["base_score_reconstruction_max_abs_diff"],
            "residual_semantics": config.RESIDUAL_SEMANTICS,
            "raw_residual_daily_rank_correlation": _raw_residual_daily_rank_correlation(loaded["panel"]),
            "output_policy": output_policy()}


def preflight() -> dict[str, Any]:
    binding = _verify_binding(ROOT)
    loaded = _load_prepared(ROOT)
    runtime = shared.verify_current_runtime_code(loaded["source_binding"]["runtime_code_binding"])
    checks = {"counts_24_12": run_plan()["counts"]["new"] == 24 and run_plan()["counts"]["reuse"] == 12,
              "base_score_exact": loaded["score_diagnostics"]["base_score_reconstruction_max_abs_diff"] <= 1e-9,
              "v9_watch_only": loaded["factor_set"]["active_version"] is None,
              "fixed_283_hs300_false": all(row["symbols"] == 283 for row in loaded["prepared_matrix"].values()),
              "selection_protocol_canonical": shared.preregistration_selection_sections()["parameters"] == shared.preregistration_selection_sections()["gates"],
              "no_single_fold_veto": selection_protocol()["min_incremental_sharpe_role"] == "disclosure_only_no_veto",
              "rank_core_residual": loaded["materialization"]["residual_diagnostics"]["control"] == "rank(core_score)",
              "coverage_full": all(value >= 0.99 for value in loaded["materialization"]["candidate_coverage_full"]["ret_skew_20d"].values()),
              "current_runtime_code_exact": runtime["exact_match"], "no_active": output_policy()["active_version"] is None}
    if not all(checks.values()):
        raise RuntimeError(f"R672 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {"research_id": RESEARCH_ID, "status": "pass", "preregistration_sha256": binding["preregistration_sha256"], "checks": checks, "counts": run_plan()["counts"], "score_fingerprint": loaded["score_fingerprint"]}


def validation_confirmation(selection: dict[str, Any], all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    selected = selection.get("selected_variant")
    if selected is None:
        return {"selected_variant": None, "validation_confirmed": False, "not_run_as_confirmation": True, "status": "not_run", "reselect_performed": False}
    selected_excess = float(all_runs[f"{selected}|validation|2x"]["metrics"]["excess_hs300_annual"])
    base_excess = float(all_runs[f"{shared.BASE_VARIANT}|validation|2x"]["metrics"]["excess_hs300_annual"])
    if not math.isfinite(selected_excess) or not math.isfinite(base_excess):
        raise RuntimeError("R672 validation has non-finite excess")
    difference = selected_excess - base_excess
    confirmed = selected_excess > 0.0 and difference > 0.0
    reasons = [] if confirmed else ["validation_absolute_excess_or_increment_not_positive"]
    return {"selected_variant": selected, "selected_validation_excess": round(selected_excess, 10),
            "base_variant": shared.BASE_VARIANT, "base_validation_excess": round(base_excess, 10),
            "selected_minus_base": round(difference, 10), "validation_confirmed": confirmed,
            "status": "confirmed_positive" if confirmed else "not_confirmed", "failure_reasons": reasons,
            "not_run_as_confirmation": False, "reselect_performed": False, "role": "confirm_only_no_reselection"}


def _result_source_hashes(root: Path) -> list[str]:
    names = [
        "r661a_full_library_incremental_screen_result.json",
        "r661a_full_library_incremental_screen_preregistration.json",
        "r671a2_skew_reserve_lineage_result.json",
        "r671a2_skew_reserve_lineage_preregistration.json",
        "r662r5_recovery_result.json",
        "r662r5_recovery_preregistration.json",
        "r663c_factor_reuse_result.json",
        "r663c_factor_reuse_preregistration.json",
        "r664b_factor_reuse_result.json",
        "r664b_factor_reuse_preregistration.json",
        "r668_revenue_growth_increment_result.json",
        "r659a_cash_quality_execution_budget_result.json",
        "r657a_k6_cash_quality_result.json",
    ]
    return list(dict.fromkeys([shared.verify_sidecar(root / "data/factor_research/research" / name) for name in names] + [V9_FILE_SHA256]))


def known_limits() -> list[str]:
    return ["R672 is diagnostic_simulation on a fixed 283-symbol pool; historical_pit_claim=false and survivorship/selection bias remain.",
            "R671A2 is watch_only, not portfolio alpha; ret_skew has 0.569223 mean train rank correlation with max_ret_20d.",
            "Only two fixed 0.05 raw/ranked-core-residual alternatives; no direction, weight, horizon or state search.",
            "Selection requires positive mean and compounded train incremental return; minimum-fold Sharpe is disclosed only.",
            "Validation confirms only when absolute excess and increment are both positive; recent is disclosure only.",
            "R249/R261/R663 and R662/R663/R664/R668 selection-protocol negative knowledge are retained.",
            "Fixed R659A p10/c3 and R657A K7 cash-quality 0.25; base replay is not new formal evidence.",
            "No forward OOS, active version, orders, paper target, production enablement, network collection or scheduled task."]


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    selection = metrics["selection"]
    lines = ["# R672 低偏度固定小权重 K7 增量诊断", "", "- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。",
             f"- train winner：`{selection['selected_variant']}`；validation：`{metrics['validation_confirmation']['status']}`。",
             "- 新增 24 条正式历史回测，12 条 base replay；近期只披露、不回选。",
             "- 两项 train 收益资格先于收益—风险 Pareto；最低折 Sharpe/月度/MDD/bootstrap/集中度不单独否决。",
             "- residual 明确使用 `rank(core_score)`；R249/R261/R663 与 R662–R668 选择负知识保留。", "",
             "| variant | full 2x 年化收益 | full 2x 年化超额 | Sharpe | excess Sharpe | MDD | 盈亏比 | profit factor |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for variant in shared.VARIANT_ORDER:
        row = metrics["risk_return"]["profiles"][variant]["full"]["2x"]
        lines.append(f"| {variant} | {row['annualized_return']:.4f} | {row['annualized_excess']:.4f} | {row['sharpe']:.4f} | {row['excess_sharpe']:.4f} | {row['max_drawdown']:.4f} | {row['avg_win_loss_ratio']} | {row['profit_factor']} |")
    lines.extend(["", "## 限制", *[f"- {item}" for item in payload["known_limits"]]])
    return "\n".join(lines) + "\n"


def _run_study() -> dict[str, Any]:
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists() or ATTEMPT_PATH.exists():
        raise FileExistsError("R672 result or failed attempt already exists")
    binding = _verify_binding(ROOT)
    loaded = _load_prepared(ROOT)
    observed_manifests: list[dict[str, Any]] = []
    statistics_computed = False
    try:
        preflight_result = preflight()
        sample_result = shared.sample_only(ROOT, observed_manifests=observed_manifests)
        candidate_samples = [shared.sample_candidate_only(ROOT, variant=variant) for variant in config.NEW_VARIANTS]
        replayed = shared.replay_reused_curves(loaded)
        if not scoring.all_base_replays_exact(replayed):
            raise RuntimeError("R672 base replay checks missing or inexact")
        formal_new = run_new_formal_runs(loaded, observed_manifests=observed_manifests)
        statistics_computed = True
        all_runs = {**replayed, **formal_new}
        publish_checks = shared._assert_publish_gate(preflight_result, sample_result, candidate_samples, replayed, formal_new, all_runs)
        points = [shared._aggregate_fold_point(variant, all_runs) for variant in config.NEW_VARIANTS]
        selection = shared._train_only_selection(points)
        validation = validation_confirmation(selection, all_runs)
        selection["validation_confirmation"] = validation
        service = loaded["service"]
        hs300 = shared._r644()._r554()._load_hs300_returns(service)
        performance = shared.performance_analysis(all_runs, hs300, loaded["runtime_fixed"]["industries"])
        standard_validation, parameter_mc, attachments = shared.standard_validation_analysis(all_runs, selection, validation)
        rows = shared.dispositions(selection, validation, performance, loaded["score_diagnostics"])
        gate = shared.selection_gate(selection)
        gate.update({"validation_confirmation_status": validation["status"], "validation_confirmed": validation["validation_confirmed"], "not_run_as_confirmation": validation["not_run_as_confirmation"], "all_variants_preserved": True})
        gate_results = {"new_formal_run_count": 24, "reused_base_run_count": 12, "published_evidence_records": 36,
                        "all_replays_exact": scoring.all_base_replays_exact(replayed), "publish_checks": publish_checks,
                        **gate, "active_version": None, "candidate_coverage": loaded["candidate_coverage"],
                        "standard_validation_artifact_count": len(parameter_mc["artifacts"])}
        metrics = {"design": _scientific_design(), "candidates": loaded["candidate_binding"], "candidate_coverage": loaded["candidate_coverage"],
                   "score_diagnostics": loaded["score_diagnostics"], "selection": selection, "selection_details": shared.selection_details(selection, all_runs),
                   "validation_confirmation": validation, "risk_return": performance, "dispositions": rows,
                   "standard_validation": standard_validation, "parameter_mc": parameter_mc, "run_budget": run_plan()["counts"],
                   "runs": [shared.base._public_run(all_runs[key]) for key in sorted(all_runs)]}
        result = ResearchResultEnvelope.model_validate({"schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
            "runner": RUNNER, "runner_sha256": shared.sha256(Path(__file__).resolve()), "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "conclusion": "diagnostic_only", "gate_results": gate_results,
            "metrics": metrics, "source_result_hashes": _result_source_hashes(ROOT), "formal_evidence": None, "known_limits": known_limits(),
            "negative_knowledge": ["R671A2 is only a watch; R249/R261/R663 negative lineage remains.", "No winner is negative knowledge, not an instruction to expand weight or state grids."], "output_policy": output_policy()})
        markdown = _render_markdown({"metrics": metrics, "known_limits": known_limits()})
        published = _publish_with_retry(data_dir=ROOT / "data", preregistration_path=PREREG_PATH, result=result, markdown=markdown, attachments=attachments)
        return {**result.model_dump(mode="json"), "published": {"result_path": str(published.result_path.relative_to(ROOT)), "result_sha256": published.result_sha256, "markdown_path": str(published.markdown_path.relative_to(ROOT)), "markdown_sha256": published.markdown_sha256, "ledger_record_id": published.ledger_record_id}}
    except BaseException as exc:
        if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
            shared._write_attempt(ATTEMPT_PATH, exc, preregistration_sha256=binding["preregistration_sha256"], runner_sha256=shared.sha256(Path(__file__).resolve()), run_plan_sha256=shared.canonical_sha256(run_plan()), observed_manifests=observed_manifests, statistics_computed=statistics_computed)
        raise


def main(argv: list[str] | None = None) -> int:
    _activate()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--binding-summary", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(dry_diagnostic(), ensure_ascii=False, indent=2))
    elif args.binding_summary:
        print(json.dumps(binding_summary(), ensure_ascii=False, indent=2, default=str))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2))
    elif args.run:
        print(json.dumps(_run_study(), ensure_ascii=False, indent=2))
    else:
        parser.error("only --design-check is allowed before review and freezing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
