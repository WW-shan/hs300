#!/usr/bin/env python3
"""R618: leave-one-macro-out ablation of R578's 73-pair macro gate."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import statistics
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R618"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r618_macro_ablation_preregistration.json"
)
RUNNER = "scripts/research_r618_macro_ablation.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r618_macro_ablation_result.json"
MARKDOWN = RESEARCH / "r618_macro_ablation_result.md"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R577A_PREREG = RESEARCH / "r577a_pair_level_gate_amendment_preregistration.json"
R577A_RUNNER = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R576_PREREG = RESEARCH / "r576_macro_conditional_ic_preregistration.json"
R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R577_PREREG = RESEARCH / "r577_macro_conditional_confirmation_preregistration.json"
R577_RUNNER = ROOT / "scripts" / "research_r577_macro_conditional_confirmation.py"
R547_RUNNER = ROOT / "scripts" / "research_r547_incremental_factor_screen.py"
R542_RUNNER = ROOT / "scripts" / "research_r542_recent_failure_attribution.py"
R545_RUNNER = ROOT / "scripts" / "research_r545_stable7_risk_budget.py"
R554_RUNNER = ROOT / "scripts" / "research_r554_industry_neutral_confirmation.py"
R533_RUNNER = ROOT / "scripts" / "research_r533_core_formal_portfolio.py"
R530_RUNNER = ROOT / "scripts" / "research_r530_unified_factor_library_mc.py"

MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
V3_TIMESERIES = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
KLINE = DATA / "kline_daily_enriched"

WINDOWS: dict[str, tuple[date, date]] = {
    "train": (date(2022, 5, 5), date(2024, 12, 31)),
    "validation": (date(2025, 1, 1), date(2025, 10, 13)),
    "recent": (date(2025, 10, 14), date(2026, 11, 5)),
}
COSTS = ("2x",)
STRESS_COST = "3x"
NW_LAG = 20
BASELINE_TOLERANCE = 1e-10
AH_MACROS = ("ah_premium_chg_1m", "ah_premium_z")
AH_NEUTRAL_TOLERANCE = 0.005
AH_FRAGILE_TOLERANCE = -0.02
REDUNDANT_TOLERANCE = 1e-10
AH_MISSING_AFTER = "2026-10-16"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bytes_sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _tree_hash(root: Path) -> str:
    root = Path(root)
    digest = hashlib.sha256()
    paths = sorted(root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def _load_module(name: str) -> Any:
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _input_paths(root: Path = ROOT) -> dict[str, Path]:
    root = Path(root)
    relative_paths = {
        "r578_result": R578_RESULT,
        "r578_preregistration": R578_PREREG,
        "r578_runner": R578_RUNNER,
        "r577a_result": R577A_RESULT,
        "r577a_preregistration": R577A_PREREG,
        "r577a_runner": R577A_RUNNER,
        "r576_result": R576_RESULT,
        "r576_preregistration": R576_PREREG,
        "r576_runner": R576_RUNNER,
        "r577_result": R577_RESULT,
        "r577_preregistration": R577_PREREG,
        "r577_runner": R577_RUNNER,
        "r547_runner": R547_RUNNER,
        "r542_runner": R542_RUNNER,
        "r545_runner": R545_RUNNER,
        "r554_runner": R554_RUNNER,
        "r533_runner": R533_RUNNER,
        "r530_runner": R530_RUNNER,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
    }
    return {name: root / path.relative_to(ROOT) for name, path in relative_paths.items()}


def _input_hashes(root: Path = ROOT) -> dict[str, str]:
    root = Path(root)
    hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    hashes["v3_timeseries"] = _tree_hash(root / V3_TIMESERIES.relative_to(ROOT))
    hashes["kline_daily_enriched"] = _tree_hash(root / KLINE.relative_to(ROOT))
    return hashes


def _load_base_pairs(root: Path = ROOT) -> list[dict[str, Any]]:
    r578 = _load_module("research_r578_macro_gated_portfolio")
    return r578.load_confirmed_pairs(root)


def confirmed_pair_hash(pairs: list[dict[str, Any]]) -> str:
    return bytes_sha256(_canonical(pairs))


def variant_definitions(
    pairs: list[dict[str, Any]] | None = None,
    root: Path = ROOT,
) -> list[dict[str, Any]]:
    pairs = pairs if pairs is not None else _load_base_pairs(root)
    if len(pairs) != 73:
        raise RuntimeError(f"R618 requires the frozen 73-pair set, got {len(pairs)}")
    macros = sorted({str(row["macro_id"]) for row in pairs})
    if len(macros) != 18:
        raise RuntimeError(f"R618 requires 18 macros, got {len(macros)}")
    if not set(AH_MACROS).issubset(macros):
        raise RuntimeError("R618 AH macros are missing from the frozen pair set")

    specs: list[dict[str, Any]] = [
        {
            "variant_id": "full_baseline",
            "kind": "full_baseline",
            "removed_macros": [],
        }
    ]
    specs.extend(
        {
            "variant_id": f"leave_one__{macro}",
            "kind": "leave_one_macro_out",
            "removed_macros": [macro],
        }
        for macro in macros
    )
    specs.append(
        {
            "variant_id": "both_ah_removed",
            "kind": "joint_ah_removal",
            "removed_macros": list(AH_MACROS),
        }
    )

    variants: list[dict[str, Any]] = []
    for spec in specs:
        removed = set(spec["removed_macros"])
        variant_pairs = [row for row in pairs if str(row["macro_id"]) not in removed]
        if not variant_pairs:
            raise RuntimeError(f"R618 variant has no pairs: {spec['variant_id']}")
        factor_ids = {str(row["factor_id"]) for row in variant_pairs}
        if factor_ids != {str(row["factor_id"]) for row in pairs}:
            raise RuntimeError(
                f"R618 variant loses a factor entirely: {spec['variant_id']}"
            )
        variants.append(
            {
                **spec,
                "pair_count": len(variant_pairs),
                "pairs_sha256": confirmed_pair_hash(variant_pairs),
            }
        )
    return variants


def _variant_pairs(
    pairs: list[dict[str, Any]], variant: dict[str, Any]
) -> list[dict[str, Any]]:
    removed = set(variant["removed_macros"])
    subset = [row for row in pairs if str(row["macro_id"]) not in removed]
    if confirmed_pair_hash(subset) != variant["pairs_sha256"]:
        raise RuntimeError(f"R618 variant pair hash mismatch: {variant['variant_id']}")
    return subset


def _prepare_score_basis(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    pairs = r578.load_confirmed_pairs(root)
    factor_ids = sorted(r578.FACTOR_DIRECTIONS)
    macros = sorted({str(row["macro_id"]) for row in pairs})

    membership = r578._load_membership(root)
    candidate_panel = r578._load_price_panel(root, membership)
    factor_frame = r578._load_factor_frame(root)
    macro_frame = r578._load_macro_frame(root)

    frame = (
        candidate_panel.select("symbol", "date")
        .join(factor_frame, on=["symbol", "date"], how="left")
        .sort(["date", "symbol"])
    )
    for factor_id in factor_ids:
        count = pl.col(factor_id).is_not_null().sum().over("date")
        rank = pl.col(factor_id).rank(method="average").over("date")
        percentile = ((rank - 1.0) / (count - 1.0).clip(lower_bound=1.0)).clip(0, 1)
        directional = (
            percentile
            if r578.FACTOR_DIRECTIONS[factor_id] == "high"
            else 1.0 - percentile
        )
        frame = frame.with_columns(
            pl.when(
                pl.col(factor_id).is_not_null()
                & (count >= r578.MIN_CROSS_SECTION)
            )
            .then(directional)
            .otherwise(None)
            .alias(f"_rank_{factor_id}")
        )

    r576 = _load_module("research_r576_macro_conditional_ic")
    state_frames = []
    for macro_id in macros:
        state = r576.state_frame(
            macro_frame,
            macro_id,
            start=r578.START,
            train_end=r578.TRAIN_END,
        )
        state_frames.append(
            state.select("date", pl.col("_high").alias(f"_state_{macro_id}"))
        )
    states = state_frames[0]
    for extra in state_frames[1:]:
        states = states.join(extra, on="date", how="left")
    base = frame.join(states, on="date", how="left").sort(["date", "symbol"])
    return {
        "root": root,
        "all_pairs": pairs,
        "factor_ids": factor_ids,
        "macros": macros,
        "candidate_panel": candidate_panel,
        "base": base,
        "r578": r578,
    }


def build_score_panel_from_pairs(
    basis: dict[str, Any],
    pairs: list[dict[str, Any]],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    r578 = basis["r578"]
    factor_ids = basis["factor_ids"]
    allowed_pairs = basis["all_pairs"]
    pair_keys = {(str(row["factor_id"]), str(row["macro_id"]), str(row["direction"])) for row in allowed_pairs}
    if any(
        (str(row["factor_id"]), str(row["macro_id"]), str(row["direction"]))
        not in pair_keys
        for row in pairs
    ):
        raise RuntimeError("R618 variant introduced a pair outside the frozen set")

    pair_by_factor: dict[str, list[dict[str, Any]]] = {
        factor_id: [] for factor_id in factor_ids
    }
    for pair in pairs:
        pair_by_factor[str(pair["factor_id"])].append(pair)

    frame = basis["base"]
    for factor_id in factor_ids:
        factor_pairs = pair_by_factor[factor_id]
        if not factor_pairs:
            raise RuntimeError(f"R618 factor has no pairs after ablation: {factor_id}")
        votes = []
        for pair in factor_pairs:
            state = pl.col(f"_state_{pair['macro_id']}")
            active = (
                state == 1
                if pair["direction"] == "high_state_better"
                else state == 0
            )
            votes.append(
                pl.when(active)
                .then(1.0)
                .otherwise(pl.when(state.is_null()).then(None).otherwise(0.0))
            )
        # R578 contract: null-as-zero votes with the full factor-pair denominator.
        support = pl.sum_horizontal([vote.fill_null(0.0) for vote in votes]) / float(
            len(factor_pairs)
        )
        frame = frame.with_columns(support.alias(f"_support_{factor_id}"))

    active_cols = []
    for factor_id in factor_ids:
        alias = f"_active_{factor_id}"
        frame = frame.with_columns(
            (pl.col(f"_support_{factor_id}") >= 0.5).cast(pl.Int8).alias(alias)
        )
        active_cols.append(alias)
    frame = frame.with_columns(
        pl.sum_horizontal([pl.col(alias) for alias in active_cols]).alias(
            "_n_active"
        )
    )
    fallback = pl.col("_n_active") < r578.MIN_ACTIVE_FACTORS
    for factor_id in factor_ids:
        frame = frame.with_columns(
            pl.when(fallback)
            .then(1)
            .otherwise(pl.col(f"_active_{factor_id}"))
            .alias(f"_weight_{factor_id}")
        )
    numerator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(pl.col(f"_rank_{factor_id}"))
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    denominator = pl.sum_horizontal(
        [
            pl.when(
                (pl.col(f"_weight_{factor_id}") == 1)
                & pl.col(f"_rank_{factor_id}").is_not_null()
            )
            .then(1.0)
            .otherwise(0.0)
            for factor_id in factor_ids
        ]
    )
    core = pl.mean_horizontal(
        [pl.col(f"_rank_{factor_id}") for factor_id in factor_ids]
    ) * 100.0
    frame = frame.with_columns(
        (numerator / denominator * 100.0).alias("score"),
        core.alias("core_score"),
        pl.col("_n_active").alias("active_factor_count"),
    )
    panel = frame.select(
        "symbol", "date", "score", "core_score", "active_factor_count"
    ).sort(["date", "symbol"])
    coverage = {
        "rows": panel.height,
        "score_non_null": int(panel["score"].drop_nulls().len()),
        "core_non_null": int(panel["core_score"].drop_nulls().len()),
        "date_min": str(panel["date"].min()),
        "date_max": str(panel["date"].max()),
        "active_factor_mean": round(
            float(panel["active_factor_count"].mean()), 4
        ),
        "active_factor_min": int(panel["active_factor_count"].min()),
        "active_factor_max": int(panel["active_factor_count"].max()),
    }
    return panel, coverage


def _max_abs_diff(left: pl.Series, right: pl.Series) -> float:
    if len(left) != len(right):
        raise ValueError("cannot compare unequal series lengths")
    if not left.is_null().equals(right.is_null()):
        return float("inf")
    diff = (left.cast(pl.Float64) - right.cast(pl.Float64)).abs()
    value = diff.max()
    return 0.0 if value is None else float(value)


def compare_score_panels(
    reference: pl.DataFrame,
    candidate: pl.DataFrame,
) -> dict[str, Any]:
    columns = ["symbol", "date", "score", "core_score", "active_factor_count"]
    ref = reference.select(columns).sort(["date", "symbol"])
    cand = candidate.select(columns).sort(["date", "symbol"])
    identity_equal = (
        ref.height == cand.height
        and ref["symbol"].equals(cand["symbol"])
        and ref["date"].equals(cand["date"])
    )
    if not identity_equal:
        return {
            "pass": False,
            "identity_equal": False,
            "max_abs_score_diff": None,
            "max_abs_core_score_diff": None,
            "active_factor_count_equal": False,
        }
    score_diff = _max_abs_diff(ref["score"], cand["score"])
    core_diff = _max_abs_diff(ref["core_score"], cand["core_score"])
    active_equal = ref["active_factor_count"].equals(cand["active_factor_count"])
    return {
        "pass": score_diff < BASELINE_TOLERANCE
        and core_diff < BASELINE_TOLERANCE
        and active_equal,
        "identity_equal": identity_equal,
        "max_abs_score_diff": score_diff,
        "max_abs_core_score_diff": core_diff,
        "active_factor_count_equal": active_equal,
    }


def _published_coverage() -> dict[str, Any]:
    verify_sidecar(R578_RESULT)
    payload = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R578":
        raise RuntimeError("R618 source result is not R578")
    design = (payload.get("metrics") or {}).get("design") or {}
    if design.get("primary_variant") != "conditional_equal":
        raise RuntimeError("R578 primary variant is not conditional_equal")
    return dict(payload["metrics"]["coverage"])


def _coverage_matches_reference(
    coverage: dict[str, Any], published: dict[str, Any]
) -> bool:
    keys = (
        "rows",
        "score_non_null",
        "core_non_null",
        "date_min",
        "date_max",
        "active_factor_mean",
        "active_factor_min",
        "active_factor_max",
    )
    return all(coverage.get(key) == published.get(key) for key in keys)


def scientific_design(
    *,
    pairs: list[dict[str, Any]] | None = None,
    variants: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pairs = pairs if pairs is not None else _load_base_pairs(ROOT)
    variants = variants if variants is not None else variant_definitions(pairs)
    source_hashes = {
        "r578_result_sha256": sha256(R578_RESULT),
        "r578_preregistration_sha256": sha256(R578_PREREG),
        "r578_runner_sha256": sha256(R578_RUNNER),
        "r577a_result_sha256": sha256(R577A_RESULT),
        "r577a_preregistration_sha256": sha256(R577A_PREREG),
        "r577a_runner_sha256": sha256(R577A_RUNNER),
        "confirmed_pairs_sha256": confirmed_pair_hash(pairs),
    }
    known_limits = _known_limits()
    return {
        "question": (
            "R578's conditional_equal excess versus HS300 may depend on a small "
            "number of macro fields; in particular, does removing either or both "
            "stopped AH-premium fields preserve train, validation, and recent "
            "excess under the original null-as-zero gate?"
        ),
        "hypothesis": (
            "If leave-one-macro-out variants preserve or improve train and "
            "validation excess, the removed macro is redundant within the frozen "
            "73-pair gate; a material deterioration identifies dependence."
        ),
        "source_research_id": "R578",
        "source_hashes": source_hashes,
        "variant_count": len(variants),
        "main_variant_count": 19,
        "special_variant_count": 1,
        "confirmed_pair_count": len(pairs),
        "macro_count": len({str(row["macro_id"]) for row in pairs}),
        "factor_count": len({str(row["factor_id"]) for row in pairs}),
        "variants": variants,
        "null_as_zero_semantics": (
            "Exactly R578 build_score_panel: each factor support is the sum of "
            "active pair votes with null states filled to 0, divided by the "
            "variant's full pair count; active when support >= 0.5; fallback to "
            "all 13 factors when fewer than 2 factors are active."
        ),
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "pit_end": str(WINDOWS["recent"][1]),
        "costs": list(COSTS),
        "stress_cost": STRESS_COST,
        "stress_policy": (
            "Run 3x for full_baseline and the three leave-one variants with the "
            "largest absolute train excess delta after the complete 2x grid."
        ),
        "impact_sort_rule": (
            "Sort leave-one-macro variants by descending absolute train "
            "excess_hs300_annual delta versus full_baseline; ties by variant_id."
        ),
        "key_macro_rule": (
            "Among the 18 leave-one variants, the key macro is the most negative "
            "train excess delta (largest deterioration after removal)."
        ),
        "redundant_macro_rule": (
            f"Removal is redundant when train excess delta >= -{REDUNDANT_TOLERANCE:g}."
        ),
        "ah_rules": {
            "macros": list(AH_MACROS),
            "missing_after": AH_MISSING_AFTER,
            "neutral_or_better_tolerance": AH_NEUTRAL_TOLERANCE,
            "materially_fragile_threshold": AH_FRAGILE_TOLERANCE,
            "classification": (
                "materially_fragile if any train/validation/recent excess delta "
                f"<= {AH_FRAGILE_TOLERANCE:g}; redundant if all three deltas >= "
                f"-{AH_NEUTRAL_TOLERANCE:g}; otherwise mixed_non_material."
            ),
        },
        "daily_difference_metric": {
            "return_source": "R554._curve_returns on each window equity curve",
            "difference": "variant daily strategy return - baseline daily strategy return",
            "newey_west_lag": NW_LAG,
            "p_value": "two-sided normal p for H0 mean difference = 0",
            "correlation": "Pearson correlation of aligned daily strategy returns",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "diagnostic macro attribution; no synthetic-market stress claim",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "R578 construction and the 73-pair set are frozen; no parameter search",
            },
            "artifacts": [],
        },
        "gates": {
            "all_20_variants_2x_complete": True,
            "baseline_score_values_match_r578": True,
            "baseline_published_coverage_match": True,
            "all_formal_evidence_pass": True,
            "ah_special_variants_complete": True,
            "stress_3x_complete": True,
            "diagnostic_only": True,
            "known_limits": known_limits,
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _known_limits() -> list[str]:
    return [
        "R618 is diagnostic attribution, not project_formal evidence and not a new strategy admission.",
        "The 73 pairs were confirmed by R577A on the same historical factor and macro sample; this ablation is not independent out-of-sample evidence and does not use BH admission.",
        "The ablation preserves R578 null-as-zero voting: null macro states contribute zero votes with the full pair denominator. R599's null-aware voting correction is intentionally not applied.",
        "AH-premium fields are documented as null after 2026-10-16; recent-window results therefore describe both macro redundancy and the null-as-zero response to the missing tail.",
        "Confidence in an individual macro is limited by its pair multiplicity and factor overlap; leave-one-macro removal is not a clean causal intervention.",
        "Only the 2x cost is run for all 20 variants; 3x is a limited stress disclosure for baseline plus the top three leave-one variants.",
        "HS300 membership and industry history are reconstruction proxies rather than strict exchange-vintage PIT data.",
        "Equal sizing, open_t+1 execution, no leverage, and maximum exposure 100% are frozen from R578.",
        "No active version, orders, paper target, synchronization, collection, scheduler, or production enablement is produced.",
    ]


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(PREREG)
    pairs = _load_base_pairs(root)
    variants = variant_definitions(pairs, root)
    design = scientific_design(pairs=pairs, variants=variants)
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_v3_v5_pit_to_2026_11_05",
        "input_hashes": _input_hashes(root),
        "parameters": design,
        "sample": {
            **design["windows"],
            "pit_end": design["pit_end"],
            "membership_source": str(MEMBERSHIP.relative_to(ROOT)),
            "kline_source": str(KLINE.relative_to(ROOT)),
            "macro_source": str(V3_TIMESERIES.relative_to(ROOT)),
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gates"],
        "falsification_checks": [
            "baseline score, core_score, active_factor_count match R578.build_score_panel with max absolute diff < 1e-10",
            "every variant removes only pairs belonging to its declared macro set",
            "all 20 variants complete train/validation/recent at 2x",
            "baseline and the top three absolute-train-delta variants complete all windows at 3x",
            "all run_with_evidence receipts save persistence, lookahead, and execution timing",
            "AH single and joint removal differences are reported at all three windows",
            "null macro states remain zero votes with the full pair denominator",
            "no BH admission and no active version, orders, paper target, or production output",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    prereg_path = root / RESEARCH_PREREGISTRATION
    prereg_hash = verify_sidecar(prereg_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R618 runner hash no longer matches preregistration")
    expected = _input_hashes(root)
    for name, digest in expected.items():
        if prereg["input_hashes"].get(name) != digest:
            raise RuntimeError(f"R618 input changed: {name}")
    pairs = _load_base_pairs(root)
    variants = variant_definitions(pairs, root)
    if prereg["parameters"]["variants"] != variants:
        raise RuntimeError("R618 variant definitions changed")
    if prereg["parameters"]["source_hashes"]["confirmed_pairs_sha256"] != confirmed_pair_hash(pairs):
        raise RuntimeError("R618 confirmed pair hash changed")
    return {"preregistration_sha256": prereg_hash, "pairs": pairs, "variants": variants}


def _period_metrics(
    run: dict[str, Any],
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    r578 = _load_module("research_r578_macro_gated_portfolio")
    comparison = r554._period_comparison(run, hs300, equal_weight)
    observations = int(comparison["returns_observations"])
    annual_excess = r578._annualize(
        float(comparison["excess_hs300"]), observations
    )
    return {
        "comparison": comparison,
        "excess_hs300_annual": round(float(annual_excess), 8),
    }


def _daily_returns(curve: list[dict[str, Any]]) -> dict[str, float]:
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    return r554._curve_returns(curve)


def _difference_stats(
    candidate: dict[str, float],
    baseline: dict[str, float],
) -> dict[str, Any]:
    dates = sorted(set(candidate).intersection(baseline))
    if len(dates) < 3:
        return {
            "observations": len(dates),
            "mean_daily_difference": None,
            "newey_west_t": None,
            "p_value": None,
            "correlation": None,
        }
    diff = [candidate[day] - baseline[day] for day in dates]
    candidate_values = np.asarray([candidate[day] for day in dates], dtype=np.float64)
    baseline_values = np.asarray([baseline[day] for day in dates], dtype=np.float64)
    nw = stats_v2.newey_west_t(diff, lag=NW_LAG)
    if nw is None:
        t_stat = None
        p_value = 1.0
    else:
        t_stat, _mean, _se = nw
        p_value = float(2.0 * (1.0 - statistics.NormalDist().cdf(abs(t_stat))))
        t_stat = float(t_stat)
    if np.std(candidate_values) == 0.0 or np.std(baseline_values) == 0.0:
        correlation = None
    else:
        correlation = float(np.corrcoef(candidate_values, baseline_values)[0, 1])
    return {
        "observations": len(dates),
        "mean_daily_difference": round(float(np.mean(diff)), 12),
        "newey_west_t": round(t_stat, 8) if t_stat is not None else None,
        "p_value": round(p_value, 8),
        "correlation": round(correlation, 8) if correlation is not None else None,
    }


def _compact_run(
    run: dict[str, Any],
    *,
    window: str,
    cost: str,
    metrics: dict[str, Any],
    daily_returns: dict[str, float],
    baseline_daily_returns: dict[str, float] | None,
) -> dict[str, Any]:
    return {
        "window": window,
        "cost": cost,
        "start": run["start"],
        "end": run["end"],
        "strategy_return": metrics["comparison"]["strategy_return"],
        "hs300_return": metrics["comparison"]["hs300_return"],
        "excess_hs300_total": metrics["comparison"]["excess_hs300"],
        "excess_hs300_annual": metrics["excess_hs300_annual"],
        "returns_observations": metrics["comparison"]["returns_observations"],
        "annual_return": run["stats"].get("annual_return"),
        "sharpe": run["stats"].get("sharpe"),
        "max_drawdown": run["stats"].get("max_drawdown"),
        "stats": run["stats"],
        "trade_count": run["trade_count"],
        "daily_vs_baseline": (
            _difference_stats(daily_returns, baseline_daily_returns)
            if baseline_daily_returns is not None
            else {
                "observations": len(daily_returns),
                "mean_daily_difference": 0.0,
                "newey_west_t": None,
                "p_value": None,
                "correlation": 1.0,
            }
        ),
        "formal_evidence": run["formal_evidence"],
        "daily_returns_sha256": bytes_sha256(
            _canonical({day: round(value, 15) for day, value in sorted(daily_returns.items())})
        ),
    }


# R578._run_window calls require_formal_evidence(...) before returning; R618
# deliberately reuses that guarded project backtest helper without duplicating it.
def _run_variant(
    *,
    basis: dict[str, Any],
    variant: dict[str, Any],
    runtime: dict[str, Any],
    service: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    costs: tuple[str, ...],
    baseline_daily: dict[tuple[str, str], dict[str, float]] | None,
) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, float]]]:
    r578 = basis["r578"]
    pairs = _variant_pairs(basis["all_pairs"], variant)
    panel, coverage = build_score_panel_from_pairs(basis, pairs)
    rows: dict[str, Any] = {}
    raw_daily: dict[tuple[str, str], dict[str, float]] = {}
    for window, (start, end) in WINDOWS.items():
        print(
            f"[R618] run {variant['variant_id']} {window} {','.join(costs)}",
            flush=True,
        )
        prepared = r578._prepare(runtime, service, panel, start, end)
        for cost in costs:
            run = r578._run_window(
                runtime,
                service,
                prepared,
                score_field="score",
                sizing="equal",
                start=start,
                end=end,
                cost_label=cost,
                label=f"r618_{variant['variant_id']}_{window}_{cost}",
            )
            metrics = _period_metrics(run, hs300, equal_weight)
            returns = _daily_returns(run["curve"])
            reference_daily = (
                baseline_daily.get((window, cost)) if baseline_daily is not None else None
            )
            rows.setdefault(window, {})[cost] = _compact_run(
                run,
                window=window,
                cost=cost,
                metrics=metrics,
                daily_returns=returns,
                baseline_daily_returns=reference_daily,
            )
            raw_daily[(window, cost)] = returns
            del run
        del prepared
    return {
        "variant_id": variant["variant_id"],
        "kind": variant["kind"],
        "removed_macros": variant["removed_macros"],
        "pair_count": variant["pair_count"],
        "pairs_sha256": variant["pairs_sha256"],
        "coverage": coverage,
        "windows": rows,
    }, raw_daily


def _variant_row(variant_result: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "variant_id": variant_result["variant_id"],
        "kind": variant_result["kind"],
        "removed_macros": variant_result["removed_macros"],
        "pair_count": variant_result["pair_count"],
    }
    for window in WINDOWS:
        result = variant_result["windows"][window]["2x"]
        base = baseline["windows"][window]["2x"]
        row[window] = {
            "excess_hs300_annual": result["excess_hs300_annual"],
            "delta_vs_baseline": round(
                result["excess_hs300_annual"] - base["excess_hs300_annual"], 8
            ),
            "daily_difference": result["daily_vs_baseline"],
        }
    row["train_abs_delta"] = abs(row["train"]["delta_vs_baseline"])
    return row


def _impact_ranking(
    variants: dict[str, Any], baseline: dict[str, Any]
) -> dict[str, Any]:
    rows = []
    for variant_id, variant_result in variants.items():
        if variant_id == "full_baseline":
            continue
        row = _variant_row(variant_result, baseline)
        if variant_result["kind"] == "leave_one_macro_out":
            rows.append(row)
    rows.sort(
        key=lambda row: (-row["train_abs_delta"], row["variant_id"])
    )
    key_row = min(rows, key=lambda row: (row["train"]["delta_vs_baseline"], row["variant_id"]))
    redundant = [
        row["removed_macros"][0]
        for row in rows
        if row["train"]["delta_vs_baseline"] >= -REDUNDANT_TOLERANCE
    ]
    return {
        "ranking": rows,
        "key_macro": key_row["removed_macros"][0],
        "key_macro_train_delta": key_row["train"]["delta_vs_baseline"],
        "top3_abs_train_delta": [row["removed_macros"][0] for row in rows[:3]],
        "top3_variants": [row["variant_id"] for row in rows[:3]],
        "redundant_macros": redundant,
    }


def _ah_classification(row: dict[str, Any]) -> str:
    deltas = {
        window: row[window]["delta_vs_baseline"] for window in WINDOWS
    }
    if any(value <= AH_FRAGILE_TOLERANCE for value in deltas.values()):
        return "materially_fragile"
    if all(value >= -AH_NEUTRAL_TOLERANCE for value in deltas.values()):
        return "redundant_under_tolerance"
    return "mixed_non_material"


def _ah_analysis(
    variants: dict[str, Any], baseline: dict[str, Any]
) -> dict[str, Any]:
    ids = [
        "leave_one__ah_premium_chg_1m",
        "leave_one__ah_premium_z",
        "both_ah_removed",
    ]
    rows: dict[str, Any] = {}
    for variant_id in ids:
        row = _variant_row(variants[variant_id], baseline)
        rows[variant_id] = {
            **row,
            "classification": _ah_classification(row),
        }
    return {
        "variants": rows,
        "both_ah_classification": rows["both_ah_removed"]["classification"],
        "answer": (
            "AH removal is redundant under the frozen tolerance; the missing AH "
            "tail is unlikely to be the main source of R578 damage."
            if rows["both_ah_removed"]["classification"]
            == "redundant_under_tolerance"
            else "AH removal materially weakens R578"
            if rows["both_ah_removed"]["classification"] == "materially_fragile"
            else "AH removal has mixed, non-material effects under the frozen tolerance"
        ),
    }


def _gate_results(
    *,
    score_check: dict[str, Any],
    coverage_match: bool,
    variants: dict[str, Any],
    stress: dict[str, Any],
    expected_stress_variants: list[str],
) -> dict[str, Any]:
    expected_main = 20 * len(WINDOWS)
    actual_main = sum(
        cost == "2x"
        for variant in variants.values()
        for window in variant["windows"].values()
        for cost in window
    )
    expected_stress = len(expected_stress_variants) * len(WINDOWS)
    actual_stress = sum(
        cost == STRESS_COST
        for variant in stress.values()
        for window in variant["windows"].values()
        for cost in window
    )
    formal_evidence = [
        row["formal_evidence"]
        for variant in list(variants.values()) + list(stress.values())
        for window in variant["windows"].values()
        for row in window.values()
    ]
    checks = {
        "all_20_variants_2x_complete": actual_main == expected_main,
        "baseline_score_values_match_r578": bool(score_check["pass"]),
        "all_variants_have_complete_windows": all(
            set(variant["windows"]) == set(WINDOWS) for variant in variants.values()
        ),
        "ah_special_variants_complete": all(
            variant_id in variants
            for variant_id in (
                "leave_one__ah_premium_chg_1m",
                "leave_one__ah_premium_z",
                "both_ah_removed",
            )
        ),
        "stress_3x_complete": actual_stress == expected_stress,
        "all_formal_evidence_pass": bool(formal_evidence)
        and all(
            item.get("persistence") == "saved"
            and item.get("lookahead") == "passed"
            and item.get("execution_timing") == "passed"
            for item in formal_evidence
        ),
        "baseline_published_coverage_match": bool(coverage_match),
    }
    failed = [name for name, passed in checks.items() if not passed]
    return {
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "expected_main_runs": expected_main,
        "actual_main_runs": actual_main,
        "expected_stress_runs": expected_stress,
        "actual_stress_runs": actual_stress,
        "bh_admission_run": False,
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root)
    pairs = binding["pairs"]
    variants_def = binding["variants"]

    print("[R618] build R578 reference score panel", flush=True)
    r578 = _load_module("research_r578_macro_gated_portfolio")
    reference_panel, _reference_candidates, _reference_coverage = r578.build_score_panel(root)
    published_coverage = _published_coverage()

    print("[R618] build shared R618 score basis", flush=True)
    basis = _prepare_score_basis(root)
    baseline_pairs = _variant_pairs(pairs, variants_def[0])
    baseline_panel, baseline_coverage = build_score_panel_from_pairs(basis, baseline_pairs)
    score_check = compare_score_panels(reference_panel, baseline_panel)
    score_check["published_coverage_match"] = _coverage_matches_reference(
        baseline_coverage, published_coverage
    )
    if not score_check["pass"]:
        raise RuntimeError(f"R618 baseline score mismatch: {score_check}")
    if not score_check["published_coverage_match"]:
        raise RuntimeError(
            f"R618 baseline coverage differs from R578: {baseline_coverage} "
            f"vs {published_coverage}"
        )
    del reference_panel, baseline_panel

    r542 = _load_module("research_r542_recent_failure_attribution")
    r554 = _load_module("research_r554_industry_neutral_confirmation")
    runtime = r542.load_runtime(root)
    service = runtime["p5"].portfolio._service()
    hs300 = r554._load_hs300_returns(service)
    equal_weight = r554._load_equal_weight_returns(basis["candidate_panel"])

    variants: dict[str, Any] = {}
    baseline_daily: dict[tuple[str, str], dict[str, float]] | None = None
    for variant in variants_def:
        result, daily = _run_variant(
            basis=basis,
            variant=variant,
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
            costs=COSTS,
            baseline_daily=baseline_daily,
        )
        variants[variant["variant_id"]] = result
        if variant["variant_id"] == "full_baseline":
            baseline_daily = daily
    if baseline_daily is None:
        raise RuntimeError("R618 baseline daily returns are missing")

    baseline = variants["full_baseline"]
    impact = _impact_ranking(variants, baseline)
    ah_analysis = _ah_analysis(variants, baseline)
    stress_variant_ids = ["full_baseline", *impact["top3_variants"]]

    stress: dict[str, Any] = {}
    stress_baseline_daily: dict[tuple[str, str], dict[str, float]] | None = None
    for variant_id in stress_variant_ids:
        variant_def = next(
            row for row in variants_def if row["variant_id"] == variant_id
        )
        result, daily = _run_variant(
            basis=basis,
            variant=variant_def,
            runtime=runtime,
            service=service,
            hs300=hs300,
            equal_weight=equal_weight,
            costs=(STRESS_COST,),
            baseline_daily=stress_baseline_daily,
        )
        stress[variant_id] = result
        if variant_id == "full_baseline":
            stress_baseline_daily = daily
    if stress_baseline_daily is None:
        raise RuntimeError("R618 3x baseline daily returns are missing")

    gate = _gate_results(
        score_check=score_check,
        coverage_match=score_check["published_coverage_match"],
        variants=variants,
        stress=stress,
        expected_stress_variants=stress_variant_ids,
    )
    table_rows = []
    for variant_id, variant_result in variants.items():
        row = _variant_row(variant_result, baseline)
        table_rows.append(row)
    table_rows.sort(key=lambda row: (row["train"]["delta_vs_baseline"], row["variant_id"]))

    standard_validation = scientific_design(pairs=pairs, variants=variants_def)[
        "standard_validation"
    ]
    known_limits = _known_limits()
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    negative = list(gate["failed"])
    if gate["pass"]:
        negative.append(
            "No BH admission is performed: leave-one-macro ablation is a robustness diagnostic, not a search for a superior composition."
        )
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics = {
        "design": scientific_design(pairs=pairs, variants=variants_def),
        "baseline_consistency": {
            **score_check,
            "reference": "R578.build_score_panel",
            "baseline_coverage": baseline_coverage,
            "published_r578_coverage": published_coverage,
        },
        "variants": variants,
        "table_sorted_by_train_delta": table_rows,
        "impact_ranking": impact,
        "ah_analysis": ah_analysis,
        "stress_3x": {
            "variant_ids": stress_variant_ids,
            "variants": stress,
        },
        "gate": gate,
        "standard_validation": standard_validation,
        "known_limits": known_limits,
        "output_policy": scientific_design(pairs=pairs, variants=variants_def)[
            "output_policy"
        ],
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": generated_at,
        "conclusion": conclusion,
        "gate_results": gate,
        "metrics": metrics,
        "source_result_hashes": [
            sha256(R578_RESULT),
            sha256(R578_PREREG),
            sha256(R578_RUNNER),
            sha256(R577A_RESULT),
            sha256(R577A_PREREG),
            sha256(R577A_RUNNER),
            confirmed_pair_hash(pairs),
        ],
        "formal_evidence": None,
        "known_limits": known_limits,
        "negative_knowledge": negative,
        "output_policy": scientific_design(pairs=pairs, variants=variants_def)[
            "output_policy"
        ],
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.2%}"


def _num(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    baseline = metrics["variants"]["full_baseline"]
    impact = metrics["impact_ranking"]
    ah = metrics["ah_analysis"]
    gate = payload["gate_results"]
    lines = [
        "# R618 R578 宏观字段 leave-one-macro-out 消融",
        "",
        "> 研究类型：`diagnostic_simulation`；仅作归因/稳健性诊断，不是准入。",
        "> 20 个主变体 = baseline + 18 leave-one-macro + both_ah_removed。",
        f"> 窗口：train / validation / recent，PIT 截止 {metrics['design']['pit_end']}。",
        "> 主成本：2x；3x 只对 baseline 与 |train delta| top-3 做压力披露。",
        "> R578 原语义：null-as-zero；不引入 R599 null-aware voting。",
        "",
        "## 结论",
        "",
        f"- 结论：`{payload['conclusion']}`",
        f"- baseline train / validation / recent 年化超额：{_pct(baseline['windows']['train']['2x']['excess_hs300_annual'])} / {_pct(baseline['windows']['validation']['2x']['excess_hs300_annual'])} / {_pct(baseline['windows']['recent']['2x']['excess_hs300_annual'])}",
        f"- 关键 macro（去掉后 train 下降最多）：`{impact['key_macro']}`，delta {_pct(impact['key_macro_train_delta'])}",
        f"- 冗余 macro（train delta >= -{REDUNDANT_TOLERANCE:g}）："
        + (", ".join(f"`{item}`" for item in impact["redundant_macros"]) if impact["redundant_macros"] else "无"),
        f"- AH 双字段同时去掉：`{ah['both_ah_classification']}`；{ah['answer']}",
        "- BH 准入：未执行（`bh_admission_run=false`）。",
        "",
        "## Baseline 一致性",
        "",
        f"- max |score diff|：{metrics['baseline_consistency']['max_abs_score_diff']:.3e}",
        f"- max |core_score diff|：{metrics['baseline_consistency']['max_abs_core_score_diff']:.3e}",
        f"- active_factor_count 全等：{metrics['baseline_consistency']['active_factor_count_equal']}",
        f"- R578 发布 coverage 全等：{metrics['baseline_consistency']['published_coverage_match']}",
        "",
        "## 20 变体：2x 年化超额（按 train delta 升序）",
        "",
        "| 变体 | 去掉 macro | pairs | train | Δtrain | validation | Δval | recent | Δrecent | NW20 p(train) | corr(train) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["table_sorted_by_train_delta"]:
        lines.append(
            "| {variant} | {removed} | {pairs} | {train} | {dtrain} | {val} | {dval} | {recent} | {drecent} | {p} | {corr} |".format(
                variant=row["variant_id"],
                removed=", ".join(row["removed_macros"]) or "—",
                pairs=row["pair_count"],
                train=_pct(row["train"]["excess_hs300_annual"]),
                dtrain=_pct(row["train"]["delta_vs_baseline"]),
                val=_pct(row["validation"]["excess_hs300_annual"]),
                dval=_pct(row["validation"]["delta_vs_baseline"]),
                recent=_pct(row["recent"]["excess_hs300_annual"]),
                drecent=_pct(row["recent"]["delta_vs_baseline"]),
                p=_num(row["train"]["daily_difference"]["p_value"], 3),
                corr=_num(row["train"]["daily_difference"]["correlation"], 3),
            )
        )
    lines += [
        "",
        "## 消融影响排序",
        "",
        "按 |Δtrain excess_hs300_annual| 降序；关键 macro 取 train delta 最负者。",
        "",
        "| rank | macro removed | |Δtrain| | Δtrain |",
        "| ---: | --- | ---: | ---: |",
    ]
    for index, row in enumerate(impact["ranking"], start=1):
        lines.append(
            f"| {index} | `{row['removed_macros'][0]}` | {abs(row['train']['delta_vs_baseline']):.2%} | {_pct(row['train']['delta_vs_baseline'])} |"
        )
    lines += [
        "",
        "## AH 专项",
        "",
        "| 变体 | Δtrain | Δvalidation | Δrecent | 分类 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for variant_id, row in ah["variants"].items():
        lines.append(
            f"| `{variant_id}` | {_pct(row['train']['delta_vs_baseline'])} | {_pct(row['validation']['delta_vs_baseline'])} | {_pct(row['recent']['delta_vs_baseline'])} | `{row['classification']}` |"
        )
    lines += [
        "",
        f"- 判定容差：三窗口均不低于 -{AH_NEUTRAL_TOLERANCE:.1%} 为 redundant；任一窗口不高于 {AH_FRAGILE_TOLERANCE:.1%} 为 materially_fragile，其余 mixed_non_material。",
        f"- AH 字段停更披露：{metrics['design']['ah_rules']['macros']} 在 {AH_MISSING_AFTER} 后为 null；当前结果同时反映真实冗余与 null-as-zero 行为。",
        "",
        "## 3x 压力披露",
        "",
        "| 变体 | train | validation | recent |",
        "| --- | ---: | ---: | ---: |",
    ]
    for variant_id in metrics["stress_3x"]["variant_ids"]:
        variant = metrics["stress_3x"]["variants"][variant_id]
        lines.append(
            f"| `{variant_id}` | {_pct(variant['windows']['train']['3x']['excess_hs300_annual'])} | {_pct(variant['windows']['validation']['3x']['excess_hs300_annual'])} | {_pct(variant['windows']['recent']['3x']['excess_hs300_annual'])} |"
        )
    lines += [
        "",
        "## Gate",
        "",
    ]
    lines += [
        f"- {name}: {'通过' if passed else '未通过'}"
        for name, passed in gate["checks"].items()
    ]
    lines += [
        "",
        "## 标准验证",
        "",
        "- GBM：`not_applicable`（纯历史归因，无合成行情主张）",
        "- parameter MC：`not_applicable`（R578 参数与 73-pair 集冻结，无搜索）",
        "",
        "## 已知限制",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 证据",
        "",
        f"- R578 result SHA-256：`{sha256(R578_RESULT)}`",
        f"- R578 prereg SHA-256：`{sha256(R578_PREREG)}`",
        f"- R578 runner SHA-256：`{sha256(R578_RUNNER)}`",
        f"- 原始 73-pair hash：`{confirmed_pair_hash(_load_base_pairs())}`",
        "",
    ]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    envelope = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": payload["gate_results"],
            "metrics": payload["metrics"],
            "source_result_hashes": payload["source_result_hashes"],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=render_markdown(payload),
        operation="r618_macro_ablation_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        pairs = _load_base_pairs(ROOT)
        variants = variant_definitions(pairs, ROOT)
        print(
            json.dumps(
                {
                    "design": scientific_design(pairs=pairs, variants=variants),
                    "input_hashes": _input_hashes(ROOT),
                    "outputs_absent": not RESULT.exists() and not MARKDOWN.exists(),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R618 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "gate": payload["gate_results"],
                "baseline_consistency": payload["metrics"]["baseline_consistency"],
                "key_macro": payload["metrics"]["impact_ranking"]["key_macro"],
                "redundant_macros": payload["metrics"]["impact_ranking"]["redundant_macros"],
                "ah_analysis": payload["metrics"]["ah_analysis"],
                "stress_variants": payload["metrics"]["stress_3x"]["variant_ids"],
                "published_result": str(published.get("result_path")),
                "result_sha256": published.get("result_sha256"),
                "markdown_sha256": published.get("markdown_sha256"),
                "ledger_record_id": published.get("ledger_record_id"),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
