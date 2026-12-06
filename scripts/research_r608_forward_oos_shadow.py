#!/usr/bin/env python3
"""R608: frozen R578 forward OOS shadow observation infrastructure.

This runner freezes the published R578/R577A/v5 rule stack, verifies historical
anchor parity, and appends independent, hash-chained daily research observations.
It never imports or calls the paper order/account path.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.locking import FileLock  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "non_return_research"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r608_forward_oos_shadow_v3_preregistration.json"
)

RESEARCH_ID = "R608"
RUNNER = "scripts/research_r608_forward_oos_shadow.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r608_forward_oos_shadow_v3_result.json"
MARKDOWN = RESEARCH / "r608_forward_oos_shadow_v3_result.md"
SHADOW_DIR = RESEARCH / "r608_forward_oos_shadow_v3"
ATTEMPT1_FAILURE = RESEARCH / "r608_attempt1_contract_failure.json"
ATTEMPT2_FAILURE = RESEARCH / "r608_attempt2_contract_failure.json"
ATTEMPT1_PREREG_SHA256 = "9257c0604a13151fefb7085e4295538f0e7b7103e75a926dcd08f9158a52d6be"
ATTEMPT1_DAILY_RELATIVE = "data/factor_research/research/r608_forward_oos_shadow/daily"
SPEC = SHADOW_DIR / "spec" / "frozen_r578.json"
SHADOW_LEDGER_RELATIVE = "data/factor_research/research/r608_shadow_observations.jsonl"
SHADOW_HEAD_RELATIVE = "data/factor_research/research/r608_shadow_head.json"
SHADOW_MANIFEST_RELATIVE = (
    "data/factor_research/research/r608_forward_oos_shadow_v3/manifest.json"
)
SHADOW_DAILY_RELATIVE = "data/factor_research/research/r608_forward_oos_shadow_v3/daily"
SHADOW_LOCK_RELATIVE = "data/factor_research/research/r608_shadow_write.lock"

R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R578_PREREG = RESEARCH / "r578_macro_gated_portfolio_preregistration.json"
R578_RUNNER = ROOT / "scripts/research_r578_macro_gated_portfolio.py"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R577A_PREREG = RESEARCH / "r577a_pair_level_gate_amendment_preregistration.json"
R577A_RUNNER = ROOT / "scripts/research_r577a_pair_level_gate_amendment.py"
R602_RESULT = RESEARCH / "r602_v5_macro_repair_portfolio_result.json"
R602_PREREG = RESEARCH / "r602_v5_macro_repair_portfolio_preregistration.json"
R602_RUNNER = ROOT / "scripts/research_r602_v5_macro_repair_portfolio.py"

V5_ROOT = DATA / "ext_data" / "alt_hs300_v5_2026_12_06"
V5_TIMESERIES = V5_ROOT / "timeseries"
V5_CONFIG = V5_ROOT / "config.json"
V5_VERIFICATION = DATA / "research" / "r600_repair" / "v5_verification.json"
V5_BUILD_MANIFEST = DATA / "research" / "r600_repair" / "v5_build_manifest.json"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
KLINE = DATA / "kline_daily_enriched"
INDEX_KLINE = DATA / "kline_index_daily"

ANCHOR_OBSERVATION_DATE = date(2026, 12, 2)
FORMAL_FORWARD_OOS_START = date(2026, 12, 7)
PREREG_CUTOFF_DATE = date(2026, 12, 6)
R578_START = date(2022, 5, 5)
R578_TRAIN_END = date(2024, 12, 31)
R578_VALIDATION_START = date(2025, 1, 1)
R578_VALIDATION_END = date(2025, 10, 13)
R578_RECENT_START = date(2025, 10, 14)
R578_ORIGINAL_END = date(2026, 11, 5)
COSTS = ("2x", "3x")
PRIMARY_COST = "2x"
STRESS_COST = "3x"
SYMBOL = "000300.SH"
MAX_POSITIONS = 10
MAX_HOLD_DAYS = 60
INDUSTRY_CAP = 3
STOP_LOSS = -0.12
ENTRY_SCORE = 70.0
EXIT_SCORE = 40.0
TOP_RANK = 20
MIN_CROSS_SECTION = 30
MACRO_MAX_AGE_DAYS = 45
MIN_FACTOR_COVERAGE = 0.90
CONFIRMED_PAIR_COUNT = 73
CONFIRMED_PAIR_HASH = "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c"
EXPECTED_R578_RESULT_SHA256 = "d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb"
EXPECTED_R578_PREREG_SHA256 = "4fc30a88fd092d2a369508fa979d8986bda9c516b0a8bccdfb95b1fd08dd098e"
EXPECTED_R578_RUNNER_SHA256 = "11343ffb05abd8739f3aa7eb971dabe42b95c0dabb620202edcb2f2d1c5bbdd3"
EXPECTED_R577A_RESULT_SHA256 = "21f2dc282c64048abf09967df1de65430de9e796180342b42f6101175e4c8a0e"
EXPECTED_R577A_PREREG_SHA256 = "5f9d6c44fccf0a4dfbbad53157e71bfbfc396f6a43ccc6ab977ef1cf1baed3c0"
EXPECTED_R577A_RUNNER_SHA256 = "792f1a53d90fdc3a57a2dcdca7a207b07eb4bc1fc6c338af60995015af00f509"
EXPECTED_V5_TREE_SHA256 = "0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952"
EXPECTED_V5_CONFIG_SHA256 = "64c2c5cada130bebdd4750f43e9d1a70294413557c13980ce5032e6049f53617"
EXPECTED_V5_VERIFICATION_SHA256 = "3ea870a7e514600af39a6f36110987aa33a56dd5df3cc2ce7798978e6815bbd2"
EXPECTED_MEMBERSHIP_SHA256 = "3c7bee9c7dd8cb318cd1038a560dd3742a36f63f1ecb45a07d24e77c1d24781d"
EXPECTED_INDUSTRY_SHA256 = "4f9fd44eb17e2a3acb5c91c0b6c15afb2595e36a9174f70de29611e6d3c6a30f"

FACTOR_DIRECTIONS: dict[str, str] = {
    "ext_alt_hs300_dividend_yield": "high",
    "ext_alt_hs300_fund_holding_ratio_low": "high",
    "ext_alt_hs300_holder_top10_share_chg_qoq": "high",
    "ext_alt_hs300_holder_top10_share_chg_yoy": "high",
    "ext_alt_hs300_lhb_event_count_20d_low": "high",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": "high",
    "ext_alt_hs300_short_ratio_low": "high",
    "ext_alt_hs300_idio_vol_20d_low": "high",
    "ext_alt_hs300_idio_vol_40d_low": "high",
    "ext_alt_hs300_idio_vol_60d_low": "high",
    "ext_alt_hs300_vol_of_vol_20d_low": "high",
    "ext_alt_hs300_vol_of_vol_60d_low": "high",
    "ext_alt_hs300_cs_spread_60d": "low",
}
MACRO_FIELDS: tuple[str, ...] = (
    "ah_premium_chg_1m",
    "ah_premium_z",
    "cpi_yoy",
    "hs300_turnover_z",
    "hsciei_mom_20d",
    "hsi_mom_20d",
    "hsi_rel_hs300_20d",
    "m1_m2_scissors",
    "m2_yoy",
    "margin_safety_z",
    "market_breadth_above_ma20",
    "market_trend_score",
    "nh_nl_diff_20d",
    "nh_nl_diff_z",
    "pmi",
    "qvix_z_252",
    "shibor_3m",
    "shibor_tightness_z",
)
KNOWN_V5_STALE_FIELDS = ("ah_premium_chg_1m", "ah_premium_z", "shibor_3m", "shibor_3m_chg_20d")

HARD_DAILY_CHECKS = (
    "daily_panel_date_matches",
    "benchmark_partition_exists",
    "benchmark_symbol_exists",
    "membership_count_300",
    "membership_is_pit",
    "macro_all_fresh",
    "factor_coverage_at_least_90pct",
    "v5_tree_hash_matches",
)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _canonical_text(value: Any) -> str:
    return _canonical_bytes(value).decode("utf-8")


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return _sha256_bytes(Path(path).read_bytes())


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise ValueError(f"invalid sidecar: {path}")
    return parts[0]


def _atomic_create(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_replace(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _write_sidecar(path: Path) -> str:
    digest = sha256(path)
    _atomic_replace(
        path.with_name(path.name + ".sha256"),
        f"{digest}  {path.name}\n".encode("ascii"),
    )
    return digest


def _write_immutable(path: Path, payload: Mapping[str, Any]) -> str:
    raw = (_canonical_text(payload) + "\n").encode("utf-8")
    _atomic_create(path, raw)
    _write_sidecar(path)
    return _sha256_bytes(raw)


def _write_immutable_or_same(path: Path, payload: Mapping[str, Any]) -> str:
    raw = (_canonical_text(payload) + "\n").encode("utf-8")
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        if not path.is_file() or not path.with_name(path.name + ".sha256").is_file():
            raise FileExistsError(f"partial immutable artifact: {path}")
        verify_sidecar(path)
        if path.read_bytes() != raw:
            raise ValueError(f"immutable artifact changed: {path}")
        return _sha256_bytes(raw)
    return _write_immutable(path, payload)


def _write_parquet_immutable_or_same(path: Path, frame: pl.DataFrame) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    frame.write_parquet(temporary)
    raw = temporary.read_bytes()
    temporary.unlink(missing_ok=True)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        if not path.is_file() or not path.with_name(path.name + ".sha256").is_file():
            raise FileExistsError(f"partial immutable parquet: {path}")
        verify_sidecar(path)
        if path.read_bytes() != raw:
            raise ValueError(f"immutable parquet changed: {path}")
        return _sha256_bytes(raw)
    _atomic_create(path, raw)
    _write_sidecar(path)
    return _sha256_bytes(raw)


def _load_script_module(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def frozen_stop_rules() -> dict[str, Any]:
    return {
        "minimum_operational_sessions": 250,
        "confirmatory_min_sessions": 1900,
        "confirmatory_max_sessions": 4400,
        "cost_axes": {
            "2x": {
                "fees_pct": 0.0004,
                "commission_pct": 0.0004,
                "stamp_tax_pct": 0.0005,
                "slippage_bps": 10,
                "cumulative_excess_stop": -0.30,
            },
            "3x": {
                "fees_pct": 0.0006,
                "commission_pct": 0.0006,
                "stamp_tax_pct": 0.0005,
                "slippage_bps": 15,
                "cumulative_excess_stop": -0.35,
            },
        },
        "rolling_60d": {
            "2x": {"threshold": -0.20},
            "3x": {"threshold": -0.25},
            "consecutive_days": 10,
        },
        "negative_60d_blocks": {
            "block_sessions": 60,
            "overlapping": False,
            "consecutive_blocks": 4,
            "condition": "cumulative_excess_lt_zero",
        },
        "data_gap": {
            "suspended_after_consecutive_sessions": 5,
            "terminated_after_consecutive_sessions": 20,
            "does_not_advance_effective_window": True,
        },
        "benchmark": {
            "symbol": SYMBOL,
            "session_coverage_required": True,
            "terminate_after_consecutive_missing_sessions": 2,
            "proxies_forbidden": True,
        },
        "integrity": {
            "chain_break_terminal": True,
            "source_hash_change_rejected": True,
        },
        "final_test": {
            "one_sided_newey_west_lag": 20,
            "one_sided_t_max": 1.645,
            "annual_excess_must_be_positive": True,
            "early_success_forbidden": True,
            "post_stop_rule_change_forbidden": True,
        },
        "five_x_warning_only": True,
        "no_parameter_rescue_after_stop": True,
    }


def sample_size_policy() -> dict[str, Any]:
    return {
        "recalculate_at_operational_sessions": 250,
        "minimum_confirmatory_sessions": 1900,
        "maximum_confirmatory_sessions": 4400,
        "alpha_one_sided": 0.05,
        "power": 0.80,
        "z_alpha_plus_z_beta": 2.4865,
        "minimum_economic_annual_excess": 0.08,
        "daily_sigma_cap_before_maximum": 0.01,
        "formula": (
            "N_final = min(4400, max(1900, ceil(((2.4865 * sigma_daily_excess) "
            "/ (annual_excess_hurdle / 252)) ** 2)))"
        ),
        "direction_dependent_adjustment_forbidden": True,
    }


def observation_policy() -> dict[str, Any]:
    return {
        "pre_registration_cutoff_date": str(PREREG_CUTOFF_DATE),
        "formal_forward_oos_start": str(FORMAL_FORWARD_OOS_START),
        "historical_anchor_observation_date": str(ANCHOR_OBSERVATION_DATE),
        "pre_freeze_records_count_as_oos": False,
        "membership_source": str(CURRENT_MEMBERS.relative_to(ROOT)),
        "membership_ttl_hours": 6,
        "membership_required_count": 300,
        "membership_required_sources": ["csindex", "em"],
        "membership_after_shadow_start": "daily official snapshot only",
        "membership_history_before_shadow_start": str(MEMBERSHIP.relative_to(ROOT)),
        "macro_max_age_days": MACRO_MAX_AGE_DAYS,
        "macro_null_as_zero_allowed": False,
        "benchmark_symbol": SYMBOL,
        "benchmark_coverage": "every trading session",
        "factor_min_cross_section": MIN_CROSS_SECTION,
        "factor_min_coverage": MIN_FACTOR_COVERAGE,
        "industry_mapping": "frozen_current_mapping_non_pit_proxy",
        "daily_ledger": SHADOW_LEDGER_RELATIVE,
        "daily_ledger_append_only": True,
    }


def _base_spec() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "rule_constants": {
            "primary_rule_source": "R578.conditional_equal",
            "max_positions": MAX_POSITIONS,
            "max_hold_days": MAX_HOLD_DAYS,
            "industry_cap": INDUSTRY_CAP,
            "stop_loss": STOP_LOSS,
            "trailing_stop": None,
            "entry_score": ENTRY_SCORE,
            "exit_score": EXIT_SCORE,
            "top_rank": TOP_RANK,
            "position_sizing": "equal",
            "max_exposure_pct": 1.0,
            "leverage": "none",
            "matching": "open_t+1",
            "signal_horizon": 5,
            "factor_directions": FACTOR_DIRECTIONS,
            "macro_fields": list(MACRO_FIELDS),
            "confirmed_pair_count": CONFIRMED_PAIR_COUNT,
            "confirmed_pairs_sha256": CONFIRMED_PAIR_HASH,
            "cost_axes": list(COSTS),
            "benchmark": SYMBOL,
        },
        "observation_policy": observation_policy(),
        "sample_size_policy": sample_size_policy(),
        "stop_rules": frozen_stop_rules(),
    }


def _source_paths() -> dict[str, Path]:
    return {
        "r578_result": R578_RESULT,
        "r578_preregistration": R578_PREREG,
        "r578_runner": R578_RUNNER,
        "r577a_result": R577A_RESULT,
        "r577a_preregistration": R577A_PREREG,
        "r577a_runner": R577A_RUNNER,
        "r602_result": R602_RESULT,
        "r602_preregistration": R602_PREREG,
        "r602_runner": R602_RUNNER,
        "v5_config": V5_CONFIG,
        "v5_verification": V5_VERIFICATION,
        "v5_build_manifest": V5_BUILD_MANIFEST,
        "r526_membership": MEMBERSHIP,
        "r526_industry": INDUSTRY,
        "r608_attempt1_failure": ATTEMPT1_FAILURE,
        "r608_attempt2_failure": ATTEMPT2_FAILURE,
    }


def _expected_source_hashes() -> dict[str, str]:
    return {
        "r578_result": EXPECTED_R578_RESULT_SHA256,
        "r578_preregistration": EXPECTED_R578_PREREG_SHA256,
        "r578_runner": EXPECTED_R578_RUNNER_SHA256,
        "r577a_result": EXPECTED_R577A_RESULT_SHA256,
        "r577a_preregistration": EXPECTED_R577A_PREREG_SHA256,
        "r577a_runner": EXPECTED_R577A_RUNNER_SHA256,
        "v5_config": EXPECTED_V5_CONFIG_SHA256,
        "v5_verification": EXPECTED_V5_VERIFICATION_SHA256,
        "r526_membership": EXPECTED_MEMBERSHIP_SHA256,
        "r526_industry": EXPECTED_INDUSTRY_SHA256,
    }


def _tree_hash_manifest(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.parent.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _source_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _source_paths().items()}
    hashes["v5_timeseries"] = _tree_hash_manifest(V5_TIMESERIES)
    hashes["confirmed_pairs"] = CONFIRMED_PAIR_HASH
    return hashes


def _verify_frozen_sources() -> dict[str, str]:
    hashes = _source_hashes()
    for name, expected in _expected_source_hashes().items():
        if hashes.get(name) != expected:
            raise RuntimeError(f"R608 frozen source changed: {name}")
    if hashes["v5_timeseries"] != EXPECTED_V5_TREE_SHA256:
        raise RuntimeError("R608 v5 tree hash changed")
    if hashes["confirmed_pairs"] != CONFIRMED_PAIR_HASH:
        raise RuntimeError("R608 confirmed pair hash changed")
    r578 = _load_script_module("research_r578_macro_gated_portfolio")
    pairs = r578.load_confirmed_pairs(ROOT)
    if r578.confirmed_pair_hash(pairs) != CONFIRMED_PAIR_HASH:
        raise RuntimeError("R608 canonical R577A pair set changed")
    for name, path in _source_paths().items():
        if path.with_name(path.name + ".sha256").exists():
            verify_sidecar(path)
    return hashes


def _spec_content_hash(spec: Mapping[str, Any]) -> str:
    return _sha256_bytes(
        _canonical_bytes({key: value for key, value in spec.items() if key != "spec_sha256"})
    )


def _spec_payload(source_hashes: Mapping[str, str]) -> dict[str, Any]:
    payload = _base_spec()
    payload["source_hashes"] = dict(source_hashes)
    payload["spec_sha256"] = _spec_content_hash(payload)
    return payload


def freeze_preregistration() -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        verify_preregistration()
        return PREREG
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R608 result exists before preregistration")
    source_hashes = _verify_frozen_sources()
    spec_payload = _spec_payload(source_hashes)
    spec_sha = str(spec_payload["spec_sha256"])
    design = {
        "question": (
            "Can the frozen R578 rule stack be observed forward with append-only, "
            "hash-chained daily evidence while preserving historical anchor parity?"
        ),
        "hypothesis": (
            "A frozen, no-order observation runner can produce complete daily PIT, "
            "macro, selection, execution-constraint and NAV evidence without paper "
            "orders or a return-conclusion claim."
        ),
        "classification": "forward_oos_shadow_observation_infrastructure",
        "historical_anchor_windows": {
            "train": [str(R578_START), str(R578_TRAIN_END)],
            "validation": [str(R578_VALIDATION_START), str(R578_VALIDATION_END)],
            "recent": [str(R578_RECENT_START), str(R578_ORIGINAL_END)],
        },
        "first_observation": {
            "date": str(ANCHOR_OBSERVATION_DATE),
            "independent_oos": False,
            "reason": "pre-registration cutover is 2026-12-06; this is a historical anchor record",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Non-return research infrastructure; no claimed strategy return path.",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "R578/R577A/v5 parameters, pairs, thresholds and cost axes are frozen.",
            },
        },
        "spec_sha256": spec_sha,
        "stop_rules": frozen_stop_rules(),
        "observation_policy": observation_policy(),
        "sample_size_policy": sample_size_policy(),
        "rule_constants": _base_spec()["rule_constants"],
        "v5": {
            "dataset": str(V5_ROOT.relative_to(ROOT)),
            "tree_sha256": EXPECTED_V5_TREE_SHA256,
            "config_sha256": EXPECTED_V5_CONFIG_SHA256,
            "verification_sha256": EXPECTED_V5_VERIFICATION_SHA256,
        },
        "attempt_lineage": {
            "current_attempt": 3,
            "prior_attempts": [1, 2],
            "prior_failures": [
                {
                    "attempt": 1,
                    "path": ATTEMPT1_FAILURE.relative_to(ROOT).as_posix(),
                    "sha256": sha256(ATTEMPT1_FAILURE),
                },
                {
                    "attempt": 2,
                    "path": ATTEMPT2_FAILURE.relative_to(ROOT).as_posix(),
                    "sha256": sha256(ATTEMPT2_FAILURE),
                },
            ],
            "prior_results_published": False,
            "prior_ledger_records_preserved": True,
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_r578_v5",
        "input_hashes": source_hashes,
        "parameters": design,
        "sample": {
            **design["historical_anchor_windows"],
            "anchor_observation_date": str(ANCHOR_OBSERVATION_DATE),
            "formal_forward_oos_start": str(FORMAL_FORWARD_OOS_START),
            "minimum_operational_sessions": 250,
            "confirmatory_sessions": [1900, 4400],
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "infrastructure_only": True,
            "ledger_hash_chain_valid": True,
            "historical_anchor_matches_r578_r602": True,
            "first_observation_fields_complete": True,
            "stop_conditions_frozen": True,
            "first_observation_data_gap_is_fail_closed": True,
        },
        "falsification_checks": [
            "runner, R578, R577A, v5 and source hashes remain frozen",
            "ledger chain rejects any record or sidecar mutation",
            "historical anchor values match published R578/R602 within rounding tolerance",
            "pre-freeze 2026-12-02 record cannot count as independent forward OOS",
            "any missing 300-member PIT snapshot produces data_gap",
            "any 18-macro null or >45-day stale field produces data_gap",
            "000300.SH benchmark is checked per trading session without proxy",
            "paper orders, paper targets, active_version and production remain disabled",
        ],
        "output_policy": design["output_policy"],
        "created_at": _now(),
    }
    ResearchPreregistration.model_validate(payload)
    _write_immutable(SPEC, spec_payload)
    _write_immutable(PREREG, payload)
    return PREREG


def _verified_spec_sha256() -> str:
    verify_sidecar(SPEC)
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    declared = str(spec.get("spec_sha256") or "")
    if not declared or _spec_content_hash(spec) != declared:
        raise RuntimeError("R608 spec self-hash mismatch")
    return declared


def _load_preregistration() -> tuple[dict[str, Any], str]:
    prereg_hash = verify_sidecar(PREREG)
    payload = json.loads(PREREG.read_text(encoding="utf-8"))
    model = ResearchPreregistration.model_validate(payload)
    if model.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R608 runner hash no longer matches preregistration")
    current_hashes = _verify_frozen_sources()
    for name, expected in current_hashes.items():
        if payload.get("input_hashes", {}).get(name) != expected:
            raise RuntimeError(f"R608 preregistration input hash mismatch: {name}")
    spec_hash = _verified_spec_sha256()
    if payload.get("parameters", {}).get("spec_sha256") != spec_hash:
        raise RuntimeError("R608 preregistration does not bind frozen spec")
    if payload.get("parameters", {}).get("stop_rules") != frozen_stop_rules():
        raise RuntimeError("R608 stop rules changed")
    return payload, prereg_hash


def verify_preregistration() -> dict[str, Any]:
    payload, prereg_hash = _load_preregistration()
    spec_hash = _verified_spec_sha256()
    return {
        "research_id": payload["research_id"],
        "research_type": payload["research_type"],
        "preregistration_sha256": prereg_hash,
        "spec_sha256": spec_hash,
        "runner_sha256": payload["runner_sha256"],
        "formal_forward_oos_start": payload["sample"]["formal_forward_oos_start"],
    }


def _shadow_paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    return {
        "ledger": root / SHADOW_LEDGER_RELATIVE,
        "head": root / SHADOW_HEAD_RELATIVE,
        "manifest": root / SHADOW_MANIFEST_RELATIVE,
        "daily": root / SHADOW_DAILY_RELATIVE,
        "lock": root / SHADOW_LOCK_RELATIVE,
    }


def _record_hash(record: Mapping[str, Any]) -> str:
    return _sha256_bytes(
        _canonical_bytes({key: value for key, value in record.items() if key != "record_sha256"})
    )


def _payload_hash(record: Mapping[str, Any]) -> str:
    excluded = {
        "sequence",
        "revision",
        "prev_record_sha256",
        "record_sha256",
        "payload_sha256",
        "created_at",
        "run_at",
        "generated_at",
    }
    return _sha256_bytes(
        _canonical_bytes({key: value for key, value in record.items() if key not in excluded})
    )


def _record_path_for_preregistration(root: Path, record: Mapping[str, Any]) -> Path:
    revision = int(record.get("revision") or 1)
    stem = str(record["date"])
    filename = f"{stem}.json" if revision == 1 else f"{stem}.r{revision}.json"
    if record.get("preregistration_sha256") == ATTEMPT1_PREREG_SHA256:
        return Path(root) / ATTEMPT1_DAILY_RELATIVE / filename
    return Path(root) / SHADOW_DAILY_RELATIVE / filename


def _record_path(paths: Mapping[str, Path], record: Mapping[str, Any]) -> Path:
    root = paths["ledger"].parents[3]
    return _record_path_for_preregistration(root, record)


def _read_ledger(ledger: Path) -> list[dict[str, Any]]:
    if not ledger.exists():
        return []
    raw = ledger.read_text(encoding="utf-8")
    if raw and not raw.endswith("\n"):
        raise ValueError("shadow ledger has non-terminated final record")
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line:
            raise ValueError(f"shadow ledger blank line at line {line_number}")
        record = json.loads(line)
        if not isinstance(record, dict):
            raise ValueError(f"shadow ledger line {line_number} is not an object")
        records.append(record)
    return records


def _head_payload(records: Sequence[Mapping[str, Any]], ledger_sha256: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "record_count": len(records),
        "last_record_hash": str(records[-1]["record_sha256"]) if records else "sha256:" + ("0" * 64),
        "ledger_sha256": ledger_sha256,
        "updated_at": _now(),
    }


def verify_shadow_ledger(root: Path) -> dict[str, Any]:
    paths = _shadow_paths(root)
    ledger = paths["ledger"]
    head_path = paths["head"]
    if not ledger.exists():
        if head_path.exists():
            raise ValueError("shadow head exists without ledger")
        return {
            "valid": True,
            "record_count": 0,
            "last_record_hash": "sha256:" + ("0" * 64),
            "ledger_sha256": None,
        }
    ledger_sha = verify_sidecar(ledger)
    records = _read_ledger(ledger)
    previous = "sha256:" + ("0" * 64)
    seen: dict[str, int] = {}
    for index, record in enumerate(records, start=1):
        if int(record.get("sequence") or 0) != index:
            raise ValueError(f"shadow sequence mismatch at line {index}")
        if record.get("prev_record_sha256") != previous:
            raise ValueError(f"shadow prev hash mismatch at line {index}")
        if record.get("record_sha256") != _record_hash(record):
            raise ValueError(f"record hash mismatch at line {index}")
        previous = str(record["record_sha256"])
        record_path = _record_path(paths, record)
        if not record_path.is_file():
            raise ValueError(f"shadow daily record missing: {record_path}")
        verify_sidecar(record_path)
        expected = (_canonical_text(record) + "\n").encode("utf-8")
        if record_path.read_bytes() != expected:
            raise ValueError(f"shadow daily record differs from ledger: {record_path}")
        observation_date = str(record["date"])
        revision = int(record.get("revision") or 1)
        if revision <= seen.get(observation_date, 0):
            raise ValueError(f"shadow revision is not increasing for {observation_date}")
        seen[observation_date] = revision
    if not head_path.is_file():
        raise ValueError("shadow head missing")
    head_sha = verify_sidecar(head_path)
    head = json.loads(head_path.read_text(encoding="utf-8"))
    expected_head = _head_payload(records, ledger_sha)
    if head.get("record_count") != expected_head["record_count"]:
        raise ValueError("shadow head count mismatch")
    if head.get("last_record_hash") != expected_head["last_record_hash"]:
        raise ValueError("shadow head hash mismatch")
    if head.get("ledger_sha256") != ledger_sha:
        raise ValueError("shadow head ledger hash mismatch")
    return {
        "valid": True,
        "record_count": len(records),
        "last_record_hash": previous,
        "head_sha256": head_sha,
        "ledger_sha256": ledger_sha,
        "latest_record": records[-1] if records else None,
    }


def _refresh_head(paths: Mapping[str, Path], records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    ledger_sha = sha256(paths["ledger"])
    head = _head_payload(records, ledger_sha)
    _atomic_replace(paths["head"], (_canonical_text(head) + "\n").encode("utf-8"))
    _write_sidecar(paths["head"])
    return head


def append_shadow_observation(root: Path, record: Mapping[str, Any]) -> dict[str, Any]:
    paths = _shadow_paths(root)
    paths["lock"].parent.mkdir(parents=True, exist_ok=True)
    if not record.get("date"):
        raise ValueError("shadow observation requires date")
    with FileLock(paths["lock"]):
        if paths["ledger"].exists():
            verify_shadow_ledger(root)
        records = _read_ledger(paths["ledger"])
        observation_date = str(record["date"])
        same_date = [row for row in records if str(row.get("date")) == observation_date]
        if same_date:
            latest = same_date[-1]
            if _payload_hash(latest) == _payload_hash(record):
                if not paths["head"].exists():
                    _refresh_head(paths, records)
                return {
                    "created": False,
                    "record": latest,
                    "head": json.loads(paths["head"].read_text(encoding="utf-8")),
                }
        sequence = len(records) + 1
        revision = (max((int(row.get("revision") or 1) for row in same_date), default=0) + 1)
        previous = str(records[-1]["record_sha256"]) if records else "sha256:" + ("0" * 64)
        stored = dict(record)
        stored["sequence"] = sequence
        stored["revision"] = revision
        stored["prev_record_sha256"] = previous
        stored["payload_sha256"] = _payload_hash(record)
        stored["record_sha256"] = _record_hash({**stored, "record_sha256": None})
        record_path = _record_path(paths, stored)
        raw = (_canonical_text(stored) + "\n").encode("utf-8")
        if record_path.exists() or record_path.with_name(record_path.name + ".sha256").exists():
            raise FileExistsError(f"shadow daily record already exists: {record_path}")
        _atomic_create(record_path, raw)
        _write_sidecar(record_path)
        paths["ledger"].parent.mkdir(parents=True, exist_ok=True)
        with paths["ledger"].open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(raw.decode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        _write_sidecar(paths["ledger"])
        records.append(stored)
        head = _refresh_head(paths, records)
        return {"created": True, "record": stored, "head": head}


def _industry_cap_selection(
    frame: pl.DataFrame,
    industries: Mapping[str, str],
    *,
    max_positions: int,
    industry_cap: int,
    entry_score: float,
    top_rank: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    work = (
        frame.select("symbol", "score")
        .drop_nulls("symbol")
        .with_columns(pl.col("score").fill_nan(None))
        .sort(["score", "symbol"], descending=[True, False], nulls_last=True)
    )
    chosen: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    for row in work.iter_rows(named=True):
        symbol = str(row["symbol"])
        score = row["score"]
        rank = len(chosen) + len(blocked) + 1
        industry = str(industries.get(symbol) or "")
        base = {
            "symbol": symbol,
            "score": round(float(score), 8) if score is not None else None,
            "rank": rank,
            "industry": industry or None,
        }
        reason: str | None = None
        if score is None:
            reason = "score_missing"
        elif rank > top_rank:
            reason = "rank_outside_top20"
        elif float(score) < entry_score:
            reason = "score_below_entry"
        elif len(chosen) >= max_positions:
            reason = "max_positions"
        elif not industry:
            reason = "industry_missing"
        elif counts[industry] >= industry_cap:
            reason = "industry_cap"
        if reason:
            blocked.append({**base, "reason": reason})
            continue
        counts[industry] += 1
        chosen.append({**base, "industry_count": counts[industry]})
    return chosen, blocked


def select_industry_capped_targets(
    frame: pl.DataFrame,
    industries: Mapping[str, str],
    *,
    max_positions: int = MAX_POSITIONS,
    industry_cap: int = INDUSTRY_CAP,
    entry_score: float = ENTRY_SCORE,
    top_rank: int = TOP_RANK,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    return _industry_cap_selection(
        frame,
        industries,
        max_positions=max_positions,
        industry_cap=industry_cap,
        entry_score=entry_score,
        top_rank=top_rank,
    )


def audit_macro_fields(
    frame: pl.DataFrame,
    *,
    observation_date: date,
    fields: Sequence[str],
    max_age_days: int = MACRO_MAX_AGE_DAYS,
) -> dict[str, Any]:
    if "date" not in frame.columns:
        raise ValueError("macro frame requires date")
    work = frame.with_columns(pl.col("date").cast(pl.Date))
    output: dict[str, Any] = {}
    missing: list[str] = []
    stale: list[str] = []
    observed: list[str] = []
    for field in fields:
        if field not in work.columns:
            output[field] = {
                "current_value": None,
                "last_valid_date": None,
                "last_change_date": None,
                "age_days": None,
                "days_since_change": None,
                "current_missing": True,
                "stale": True,
            }
            missing.append(field)
            stale.append(field)
            continue
        current = work.filter(pl.col("date") == observation_date)[field].drop_nulls()
        current_value = float(current[0]) if current.len() else None
        history = (
            work.filter((pl.col("date") <= observation_date) & pl.col(field).is_not_null())
            .select("date", field)
            .sort("date")
        )
        values = [float(value) for value in history[field].to_list()]
        dates = [value if isinstance(value, date) else date.fromisoformat(str(value)[:10]) for value in history["date"].to_list()]
        last_valid = dates[-1] if dates else None
        last_change = None
        for index, value in enumerate(values):
            if index == 0 or abs(value - values[index - 1]) > 1e-12:
                last_change = dates[index]
        age_days = (observation_date - last_valid).days if last_valid else None
        days_since_change = (observation_date - last_change).days if last_change else None
        is_stale = last_valid is None or age_days is None or age_days > max_age_days
        output[field] = {
            "current_value": round(current_value, 10) if current_value is not None else None,
            "last_valid_date": str(last_valid) if last_valid else None,
            "last_change_date": str(last_change) if last_change else None,
            "age_days": age_days,
            "days_since_change": days_since_change,
            "current_missing": current_value is None,
            "stale": bool(is_stale),
        }
        if current_value is None:
            missing.append(field)
        else:
            observed.append(field)
        if is_stale:
            stale.append(field)
    return {
        "pass": not missing and not stale,
        "fields": output,
        "missing_fields": sorted(set(missing)),
        "stale_fields": sorted(set(stale)),
        "observed_fields": observed,
        "nonnull_field_ratio": round(len(observed) / max(len(fields), 1), 8),
        "max_age_days": max_age_days,
    }


def evaluate_daily_integrity(checks: Mapping[str, bool]) -> dict[str, Any]:
    failed = [name for name in HARD_DAILY_CHECKS if not bool(checks.get(name))]
    return {
        "status": "ok" if not failed else "data_gap",
        "failed_checks": failed,
        "checks": dict(checks),
    }


def forward_oos_eligible(observation_date: date, prereg_cutoff_date: date) -> bool:
    return observation_date > prereg_cutoff_date


def _daily_sessions(root: Path, start: date, end: date) -> list[date]:
    values = []
    for path in sorted((Path(root) / KLINE.relative_to(ROOT)).glob("date=*/part.parquet")):
        value = date.fromisoformat(path.parent.name.removeprefix("date="))
        if start <= value <= end:
            values.append(value)
    return values


def _latest_daily_date(root: Path) -> date:
    paths = sorted((Path(root) / KLINE.relative_to(ROOT)).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(KLINE)
    return date.fromisoformat(paths[-1].parent.name.removeprefix("date="))


def _benchmark_series(root: Path, start: date, end: date) -> dict[date, float]:
    root = Path(root)
    paths = [
        path
        for path in sorted((root / INDEX_KLINE.relative_to(ROOT)).glob("date=*/part.parquet"))
        if start <= date.fromisoformat(path.parent.name.removeprefix("date=")) <= end
    ]
    if not paths:
        return {}
    frame = (
        pl.scan_parquet([str(path) for path in paths], extra_columns="ignore")
        .filter(pl.col("symbol") == SYMBOL)
        .select("date", "close")
        .drop_nulls()
        .collect()
        .sort("date")
    )
    return {
        row["date"] if isinstance(row["date"], date) else date.fromisoformat(str(row["date"])[:10]): float(row["close"])
        for row in frame.iter_rows(named=True)
    }


def _benchmark_coverage(
    root: Path, sessions: Sequence[date], series: Mapping[date, float]
) -> dict[str, Any]:
    root = Path(root)
    missing = []
    for session in sessions:
        partition = root / INDEX_KLINE.relative_to(ROOT) / f"date={session.isoformat()}" / "part.parquet"
        if not partition.is_file() or session not in series:
            missing.append(str(session))
    return {
        "symbol": SYMBOL,
        "checked_sessions": len(sessions),
        "missing_sessions": missing,
        "complete": not missing,
        "first_checked": str(sessions[0]) if sessions else None,
        "last_checked": str(sessions[-1]) if sessions else None,
    }


def _load_v5_metadata() -> dict[str, Any]:
    r602 = _load_script_module("research_r602_v5_macro_repair_portfolio")
    return r602._v5_metadata()


def build_v5_extended_panel(root: Path = ROOT) -> dict[str, Any]:
    r591 = _load_script_module("research_r591_r578_extended_recent_portfolio_retest")
    r602 = _load_script_module("research_r602_v5_macro_repair_portfolio")
    membership, membership_evidence = r591._load_extended_membership()
    with r591._PatchedR578Data(membership):
        panels, candidate, _membership, macro_frame, frame, coverage = r602._build_panels(
            Path(root), "v5"
        )
    if "v5_null_as_zero" not in panels:
        raise RuntimeError("R608 v5 null-as-zero panel missing")
    return {
        "panels": panels,
        "candidate": candidate,
        "macro": macro_frame,
        "frame_evidence": frame,
        "coverage": coverage,
        "membership_evidence": membership_evidence,
        "membership": membership,
    }


def _anchor_expected() -> dict[str, Any]:
    r578 = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    r602 = json.loads(R602_RESULT.read_text(encoding="utf-8"))
    return {
        "r578": r578["metrics"]["variants"]["conditional_equal"],
        "r602": r602["metrics"]["variant_windows"]["v5_null_as_zero"],
    }


def _anchor_comparison(
    observed: Mapping[str, Mapping[str, Any]], expected: Mapping[str, Any]
) -> dict[str, Any]:
    tolerance = 5e-5
    rows = []
    for window in ("train", "validation", "recent"):
        for cost in COSTS:
            actual = observed[window][cost]
            actual_stats = actual["stats"]
            sources: list[tuple[str, dict[str, Any]]] = []
            if window in expected["r602"] and cost in expected["r602"][window]:
                sources.append(("r602", expected["r602"][window][cost]))
            if (
                cost in expected["r578"].get(window, {})
                and isinstance(expected["r578"][window].get(cost), dict)
            ):
                sources.append(("r578", expected["r578"][window][cost]))
            if (
                window == "validation"
                and cost == "2x"
                and isinstance(expected["r578"].get("validation"), dict)
            ):
                sources.append(("r578", expected["r578"]["validation"]))
            for source_name, source in sources:
                source_stats = source.get("stats", source)
                expected_trades = int(source.get("trade_count") or source_stats.get("n_trades") or 0)
                fields = {}
                for field in ("annual_return", "total_return", "max_drawdown", "sharpe"):
                    present = actual_stats.get(field)
                    expected_value = source_stats.get(field)
                    diff = (
                        abs(float(present) - float(expected_value))
                        if present is not None and expected_value is not None
                        else None
                    )
                    fields[field] = {
                        "observed": present,
                        "expected": expected_value,
                        "abs_diff": round(diff, 10) if diff is not None else None,
                        "match": diff is not None and diff <= tolerance,
                    }
                trade_match = int(actual.get("trade_count") or 0) == expected_trades
                rows.append(
                    {
                        "window": window,
                        "cost": cost,
                        "source": source_name,
                        "fields": fields,
                        "trade_count": {
                            "observed": int(actual.get("trade_count") or 0),
                            "expected": expected_trades,
                            "match": trade_match,
                        },
                        "match": all(value["match"] for value in fields.values()) and trade_match,
                    }
                )
    comparisons = {
        "tolerance": tolerance,
        "row_count": len(rows),
        "rows": rows,
        "all_match": all(row["match"] for row in rows),
        "matched_r578_windows": sorted(
            {row["window"] for row in rows if row["source"] == "r578" and row["match"]}
        ),
        "matched_r602_windows": sorted(
            {row["window"] for row in rows if row["source"] == "r602" and row["match"]}
        ),
    }
    return comparisons


def _run_summary(run: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "stats": run["stats"],
        "trade_count": int(run["trade_count"]),
        "formal_evidence": run["formal_evidence"],
        "curve_points": len(run["curve"]),
    }


def _run_window_set(
    runtime: Mapping[str, Any],
    service: Any,
    panel: pl.DataFrame,
    window: str,
    start: date,
    end: date,
) -> dict[str, Any]:
    r578 = _load_script_module("research_r578_macro_gated_portfolio")
    prepared = r578._prepare(runtime, service, panel, start, end)
    runs = {}
    for cost in COSTS:
        print(f"R608 anchor replay: {window} {cost} {start}..{end}", file=sys.stderr, flush=True)
        runs[cost] = r578._run_window(
            runtime,
            service,
            prepared,
            score_field="score",
            sizing="equal",
            start=start,
            end=end,
            cost_label=cost,
            label=f"r608_{window}_{cost}_{start}_{end}",
        )
    return {"prepared": prepared, "runs": runs}


def _run_historical_anchors(
    runtime: Mapping[str, Any], service: Any, panel: pl.DataFrame
) -> tuple[dict[str, Any], dict[str, Any]]:
    definitions = {
        "train": (R578_START, R578_TRAIN_END),
        "validation": (R578_VALIDATION_START, R578_VALIDATION_END),
        "recent": (R578_RECENT_START, R578_ORIGINAL_END),
    }
    full_runs: dict[str, Any] = {}
    summaries: dict[str, Any] = {}
    for window, (start, end) in definitions.items():
        result = _run_window_set(runtime, service, panel, window, start, end)
        full_runs[window] = result
        summaries[window] = {cost: _run_summary(run) for cost, run in result["runs"].items()}
    comparisons = _anchor_comparison(summaries, _anchor_expected())
    if not comparisons["all_match"]:
        raise RuntimeError("R608 historical anchors do not match published R578/R602")
    evidence = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "generated_at": _now(),
        "comparisons": comparisons,
        "runs": summaries,
        "reason": "historical anchor replay; not independent OOS",
    }
    return full_runs, evidence


def _load_current_members_snapshot(root: Path, observation_date: date) -> dict[str, Any]:
    root = Path(root)
    path = root / CURRENT_MEMBERS.relative_to(ROOT)
    if not path.is_file():
        raise FileNotFoundError(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    members = payload.get("members") or []
    count = int(payload.get("count") or len(members))
    if count != len(members):
        raise ValueError("current_members count does not match members length")
    members_hash = _sha256_bytes(_canonical_bytes(members))
    fetched_at = datetime.fromisoformat(str(payload.get("fetched_at")).replace("Z", "+00:00"))
    now = datetime.now().astimezone()
    age_hours = (now - fetched_at.astimezone()).total_seconds() / 3600.0
    as_of = str(payload.get("as_of"))
    source = str(payload.get("source"))
    snapshot = {
        "schema_version": "r608.membership.v1",
        "observation_date": str(observation_date),
        "as_of": as_of,
        "fetched_at": str(payload.get("fetched_at")),
        "source": source,
        "count": count,
        "members_sha256": members_hash,
        "source_file": str(path.relative_to(root)),
        "source_file_sha256": sha256(path),
        "age_hours": round(age_hours, 4),
        "ttl_hours": 6,
        "is_pit": as_of == str(observation_date) and age_hours <= 6,
        "members": members,
    }
    snapshot_path = (
        root
        / SHADOW_DIR.relative_to(ROOT)
        / "snapshots"
        / "membership"
        / f"{observation_date.isoformat()}.json"
    )
    snapshot_sha = _write_immutable_or_same(snapshot_path, snapshot)
    return {
        "observation_date": str(observation_date),
        "as_of": as_of,
        "fetched_at": str(payload.get("fetched_at")),
        "source": source,
        "count": count,
        "members_sha256": members_hash,
        "snapshot_path": snapshot_path.relative_to(root).as_posix(),
        "snapshot_sha256": snapshot_sha,
        "is_pit": snapshot["is_pit"],
        "age_hours": snapshot["age_hours"],
        "ttl_hours": 6,
        "members": members,
    }


def _macro_snapshot(
    root: Path,
    frame: pl.DataFrame,
    observation_date: date,
    v5_metadata: Mapping[str, Any],
) -> dict[str, Any]:
    audit = audit_macro_fields(
        frame,
        observation_date=observation_date,
        fields=MACRO_FIELDS,
        max_age_days=MACRO_MAX_AGE_DAYS,
    )
    partition = (
        Path(root) / V5_TIMESERIES.relative_to(ROOT) / f"date={observation_date.isoformat()}" / "part.parquet"
    )
    partition_sha = sha256(partition) if partition.is_file() else None
    fields = {}
    observed_at = _now()
    for field in MACRO_FIELDS:
        item = dict(audit["fields"][field])
        item.update(
            {
                "observed_at": observed_at,
                "source_sha256": partition_sha or v5_metadata["tree_sha256"],
                "availability_basis": "partition_derived_reconstruction_proxy_not_strict_pit",
                "known_v5_stale": field in KNOWN_V5_STALE_FIELDS,
            }
        )
        fields[field] = item
    snapshot = {
        "schema_version": "r608.macro.v1",
        "observation_date": str(observation_date),
        "dataset_id": "alt_hs300_v5_2026_12_06",
        "data_asof": v5_metadata.get("last_date"),
        "tree_sha256": v5_metadata["tree_sha256"],
        "verification_sha256": v5_metadata["verification_sha256"],
        "observation_partition_sha256": partition_sha,
        "fields": fields,
        "missing_fields": audit["missing_fields"],
        "stale_fields": audit["stale_fields"],
        "nonnull_field_ratio": audit["nonnull_field_ratio"],
        "max_age_days": MACRO_MAX_AGE_DAYS,
        "pass": audit["pass"],
        "known_limitations": [
            "Provider collection/publication timestamps are not recorded; availability is inferred from dataset partitions.",
            "AH premium remained blocked after 2026-10-16 and must fail closed.",
        ],
    }
    snapshot_path = (
        Path(root)
        / SHADOW_DIR.relative_to(ROOT)
        / "snapshots"
        / "macro"
        / f"{observation_date.isoformat()}.json"
    )
    snapshot_sha = _write_immutable_or_same(snapshot_path, snapshot)
    snapshot["snapshot_path"] = snapshot_path.relative_to(root).as_posix()
    snapshot["snapshot_sha256"] = snapshot_sha
    return snapshot


def _score_snapshot(
    root: Path, panel: pl.DataFrame, observation_date: date
) -> tuple[pl.DataFrame, dict[str, Any]]:
    scores = (
        panel.filter(pl.col("date") == observation_date)
        .select("symbol", "score", "core_score", "active_factor_count")
        .with_columns(
            pl.col("score").fill_nan(None),
            pl.col("core_score").fill_nan(None),
        )
        .sort(["score", "symbol"], descending=[True, False], nulls_last=True)
        .with_row_index("rank")
        .with_columns((pl.col("rank") + 1).cast(pl.Int64))
        .drop("rank")
    )
    scores = scores.with_columns(
        pl.int_range(1, pl.len() + 1, dtype=pl.Int64).alias("rank")
    )
    path = (
        Path(root)
        / SHADOW_DIR.relative_to(ROOT)
        / "scores"
        / f"{observation_date.isoformat()}.parquet"
    )
    digest = _write_parquet_immutable_or_same(path, scores)
    return scores, {
        "path": path.relative_to(root).as_posix(),
        "sha256": digest,
        "rows": int(scores.height),
        "score_non_null": int(scores["score"].drop_nulls().len()),
        "active_factor_mean": (
            round(float(scores["active_factor_count"].drop_nulls().mean()), 6)
            if scores["active_factor_count"].drop_nulls().len()
            else None
        ),
    }


def _execution_constraints(
    prepared: Any, observation_date: date, symbols: Sequence[str]
) -> dict[str, Any]:
    market = prepared.market_data
    rows = [
        index
        for index, label in enumerate(market.timestamp_labels)
        if str(label)[:10] == observation_date.isoformat()
    ]
    if not rows:
        raise ValueError(f"prepared matrix has no row for {observation_date}")
    row = rows[-1]
    columns = {str(symbol): index for index, symbol in enumerate(market.symbols)}
    output = {}
    for symbol in symbols:
        column = columns.get(str(symbol))
        if column is None:
            output[str(symbol)] = {
                "in_matrix": False,
                "tradable": False,
                "suspended": True,
                "limit_up_locked": None,
                "limit_down_locked": None,
                "buy_blocked": True,
                "sell_blocked": True,
                "reason": "symbol_not_in_matrix",
            }
            continue
        tradable = bool(market.tradable[row, column])
        up = bool(market.limit_up_locked[row, column])
        down = bool(market.limit_down_locked[row, column])
        output[str(symbol)] = {
            "in_matrix": True,
            "tradable": tradable,
            "suspended": not tradable,
            "limit_up_locked": up,
            "limit_down_locked": down,
            "buy_blocked": (not tradable) or up,
            "sell_blocked": (not tradable) or down,
            "reason": (
                "suspended"
                if not tradable
                else "limit_up_locked"
                if up
                else "limit_down_locked"
                if down
                else None
            ),
        }
    return output


def _curve_value(curve: Sequence[Mapping[str, Any]], day: date) -> Mapping[str, Any]:
    matches = [row for row in curve if str(row.get("date"))[:10] == day.isoformat()]
    if not matches:
        raise ValueError(f"equity curve missing {day}")
    return matches[-1]


def _portfolio_observation(
    run: Mapping[str, Any], baseline_day: date, observation_date: date, benchmark_return: float
) -> tuple[dict[str, Any], dict[str, Any]]:
    previous = _curve_value(run["curve"], baseline_day)
    current = _curve_value(run["curve"], observation_date)
    previous_value = float(previous["value"])
    current_value = float(current["value"])
    if previous_value <= 0:
        raise ValueError("non-positive baseline equity")
    daily_return = current_value / previous_value - 1.0
    daily_excess = daily_return - benchmark_return
    portfolio = {
        "accounting_basis": "historical_anchor_replay",
        "nav": round(1.0 + daily_return, 10),
        "daily_return": round(daily_return, 10),
        "cash": current.get("cash"),
        "positions": current.get("positions"),
        "exposure": current.get("exposure"),
        "curve_date": str(current.get("date")),
        "baseline_date": str(previous.get("date")),
        "evidence": run["formal_evidence"],
    }
    metrics = {
        "daily_return": round(daily_return, 10),
        "daily_excess": round(daily_excess, 10),
        "cumulative_excess": round(daily_excess, 10),
        "rolling_60d_excess": None,
        "rolling_60d_status": "insufficient_shadow_history",
    }
    return portfolio, metrics


def _manifest_payload(
    prereg_hash: str,
    spec_hash: str,
    ledger: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    *,
    stop_state: str,
) -> dict[str, Any]:
    data_gaps = sum(str(record.get("status")) == "data_gap" for record in records)
    eligible = sum(bool(record.get("counts_toward_forward_oos")) for record in records)
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": prereg_hash,
        "spec_sha256": spec_hash,
        "head": ledger["last_record_hash"],
        "ledger_sha256": ledger["ledger_sha256"],
        "ledger_record_count": ledger["record_count"],
        "latest_observation_date": str(records[-1]["date"]) if records else None,
        "latest_record_sha256": str(records[-1]["record_sha256"]) if records else None,
        "effective_forward_oos_observations": eligible,
        "data_gap_observations": data_gaps,
        "stop_state": stop_state,
        "formal_forward_oos_start": str(FORMAL_FORWARD_OOS_START),
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "updated_at": _now(),
    }


def _write_manifest(payload: Mapping[str, Any]) -> Path:
    path = Path(SHADOW_MANIFEST_RELATIVE)
    _atomic_replace(ROOT / path, (_canonical_text(payload) + "\n").encode("utf-8"))
    _write_sidecar(ROOT / path)
    return ROOT / path


def _observation_field_gate(record: Mapping[str, Any]) -> dict[str, Any]:
    required = {
        "date": record.get("date"),
        "membership.sha256": (record.get("membership") or {}).get("members_sha256"),
        "macro.fields": (record.get("macro") or {}).get("fields"),
        "selection.targets": (record.get("selection") or {}).get("targets"),
        "execution_constraints": record.get("execution_constraints"),
        "portfolio.2x.nav": ((record.get("portfolios") or {}).get("2x") or {}).get("nav"),
        "portfolio.3x.nav": ((record.get("portfolios") or {}).get("3x") or {}).get("nav"),
        "benchmark.daily_return": (record.get("benchmark") or {}).get("daily_return"),
        "metrics.2x.daily_excess": ((record.get("metrics") or {}).get("2x") or {}).get("daily_excess"),
        "metrics.3x.daily_excess": ((record.get("metrics") or {}).get("3x") or {}).get("daily_excess"),
        "metrics.2x.cumulative_excess": ((record.get("metrics") or {}).get("2x") or {}).get("cumulative_excess"),
        "metrics.3x.cumulative_excess": ((record.get("metrics") or {}).get("3x") or {}).get("cumulative_excess"),
        "metrics.2x.rolling_60d_excess": "rolling_60d_excess" in ((record.get("metrics") or {}).get("2x") or {}),
        "metrics.3x.rolling_60d_excess": "rolling_60d_excess" in ((record.get("metrics") or {}).get("3x") or {}),
        "data_integrity.checks": (record.get("data_integrity") or {}).get("checks"),
        "stop.rules": (record.get("stop") or {}).get("rules"),
    }
    missing = [name for name, value in required.items() if value is None or value == {}]
    return {"pass": not missing, "missing": missing, "required": required}


def _industry_snapshot_hash(runtime: Mapping[str, Any]) -> str:
    return _sha256_bytes(_canonical_bytes(dict(sorted(runtime["industries"].items()))))


def _paper_fingerprint() -> dict[str, Any]:
    root = DATA / "paper"
    if not root.exists():
        return {"exists": False, "entries": []}
    entries = []
    for path in sorted(root.rglob("*")):
        if path.is_file():
            stat = path.stat()
            entries.append([path.relative_to(root).as_posix(), stat.st_size, stat.st_mtime_ns])
    return {"exists": True, "entries": entries}


def _build_first_observation(
    *,
    root: Path = ROOT,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    observation_date: date,
    runtime: Mapping[str, Any],
    service: Any,
    extended: Mapping[str, Any],
    v5_metadata: Mapping[str, Any],
    anchor_evidence: Mapping[str, Any],
    paper_before: Mapping[str, Any],
) -> dict[str, Any]:
    root = Path(root)
    print("R608 first observation: loading snapshots", file=sys.stderr, flush=True)
    membership = _load_current_members_snapshot(root, observation_date)
    macro = _macro_snapshot(root, extended["macro"], observation_date, v5_metadata)
    panel = extended["panels"]["v5_null_as_zero"]
    scores, score_meta = _score_snapshot(root, panel, observation_date)
    selection, blocked = select_industry_capped_targets(scores, runtime["industries"])
    symbols = [row["symbol"] for row in selection]
    print("R608 first observation: replaying recent window through 2026-12-02", file=sys.stderr, flush=True)
    recent = _run_window_set(
        runtime,
        service,
        panel,
        "extended_recent",
        R578_RECENT_START,
        observation_date,
    )
    constraints = _execution_constraints(recent["prepared"], observation_date, symbols)

    recent_sessions = _daily_sessions(root, R578_RECENT_START, observation_date)
    if not recent_sessions or recent_sessions[-1] != observation_date:
        raise RuntimeError("R608 observation date is not the latest daily panel session")
    baseline_day = recent_sessions[-2] if len(recent_sessions) >= 2 else None
    if baseline_day is None:
        raise RuntimeError("R608 requires a previous trading session")
    anchor_sessions = _daily_sessions(root, R578_START, observation_date)
    benchmark_series = _benchmark_series(root, R578_START, observation_date)
    benchmark_coverage = _benchmark_coverage(root, anchor_sessions, benchmark_series)
    if baseline_day not in benchmark_series or observation_date not in benchmark_series:
        raise RuntimeError("R608 benchmark baseline/current close missing")
    benchmark_return = benchmark_series[observation_date] / benchmark_series[baseline_day] - 1.0

    portfolios = {}
    metrics = {}
    for cost, run in recent["runs"].items():
        portfolios[cost], metrics[cost] = _portfolio_observation(
            run, baseline_day, observation_date, benchmark_return
        )

    observation_rows = panel.filter(pl.col("date") == observation_date)
    score_non_null = int(observation_rows["score"].fill_nan(None).drop_nulls().len())
    coverage_ratio = score_non_null / max(int(observation_rows.height), 1)
    partition = root / INDEX_KLINE.relative_to(ROOT) / f"date={observation_date.isoformat()}" / "part.parquet"
    checks = {
        "daily_panel_date_matches": _latest_daily_date(root) == observation_date,
        "benchmark_partition_exists": partition.is_file(),
        "benchmark_symbol_exists": observation_date in benchmark_series,
        "membership_count_300": int(membership["count"]) == 300,
        "membership_is_pit": bool(membership["is_pit"]),
        "macro_all_fresh": bool(macro["pass"]),
        "factor_coverage_at_least_90pct": coverage_ratio >= MIN_FACTOR_COVERAGE and int(observation_rows.height) >= MIN_CROSS_SECTION,
        "v5_tree_hash_matches": v5_metadata.get("tree_sha256") == EXPECTED_V5_TREE_SHA256,
    }
    integrity = evaluate_daily_integrity(checks)
    integrity["factor_coverage_ratio"] = round(coverage_ratio, 8)
    integrity["factor_rows"] = int(observation_rows.height)
    integrity["benchmark_coverage_anchor_window"] = benchmark_coverage
    integrity["reasons"] = []
    if not checks["membership_is_pit"]:
        integrity["reasons"].append(
            f"membership as_of={membership['as_of']} does not provide a PIT snapshot for {observation_date}"
        )
    if not checks["macro_all_fresh"]:
        integrity["reasons"].append(
            "macro fail-closed: "
            f"missing={macro['missing_fields']}, stale={macro['stale_fields']}"
        )
    if not checks["factor_coverage_at_least_90pct"]:
        integrity["reasons"].append(
            f"factor coverage {coverage_ratio:.4f} below {MIN_FACTOR_COVERAGE:.2f}"
        )
    if not checks["benchmark_partition_exists"] or not checks["benchmark_symbol_exists"]:
        integrity["reasons"].append("official 000300.SH benchmark missing on observation date")

    paper_after = _paper_fingerprint()
    side_effects_clear = paper_before == paper_after
    if not side_effects_clear:
        raise RuntimeError("R608 detected a data/paper side effect")

    rules = frozen_stop_rules()
    stop = {
        "rules": rules,
        "rules_sha256": _sha256_bytes(_canonical_bytes(rules)),
        "state": "observing_data_gap" if integrity["status"] == "data_gap" else "observing",
        "triggered": False,
        "trigger": None,
        "consecutive_data_gap_sessions": 1 if integrity["status"] == "data_gap" else 0,
        "effective_forward_oos_sessions": 0,
        "reason": "no shadow stop condition can be evaluated from one historical anchor record",
    }
    record = {
        "schema_version": "r608.shadow.v1",
        "research_id": RESEARCH_ID,
        "date": observation_date.isoformat(),
        "signal_date": observation_date.isoformat(),
        "fill_date": None,
        "fill_date_status": "next_session_not_yet_available",
        "observation_basis": "historical_anchor_backfill",
        "counts_toward_forward_oos": forward_oos_eligible(
            observation_date,
            date.fromisoformat(str(prereg["parameters"]["observation_policy"]["pre_registration_cutoff_date"])),
        ),
        "status": integrity["status"],
        "preregistration_sha256": prereg_hash,
        "spec_sha256": spec_hash,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "membership": {
            key: membership[key]
            for key in (
                "observation_date",
                "as_of",
                "fetched_at",
                "source",
                "count",
                "members_sha256",
                "snapshot_path",
                "snapshot_sha256",
                "is_pit",
                "age_hours",
                "ttl_hours",
            )
        },
        "macro": {
            "dataset_id": macro["dataset_id"],
            "data_asof": macro["data_asof"],
            "tree_sha256": macro["tree_sha256"],
            "snapshot_path": macro["snapshot_path"],
            "snapshot_sha256": macro["snapshot_sha256"],
            "fields": macro["fields"],
            "missing_fields": macro["missing_fields"],
            "stale_fields": macro["stale_fields"],
            "nonnull_field_ratio": macro["nonnull_field_ratio"],
            "pass": macro["pass"],
        },
        "scores": score_meta,
        "selection": {
            "target_count": len(selection),
            "targets": selection,
            "blocked": blocked,
            "industry_snapshot_sha256": _industry_snapshot_hash(runtime),
            "industry_policy": "frozen_current_mapping_non_pit_proxy",
        },
        "execution_constraints": {
            "signal_date": observation_date.isoformat(),
            "matching": "open_t+1",
            "shadow_fills": [],
            "target_constraints": constraints,
        },
        "portfolios": portfolios,
        "benchmark": {
            "symbol": SYMBOL,
            "date": observation_date.isoformat(),
            "close": round(benchmark_series[observation_date], 6),
            "baseline_date": baseline_day.isoformat(),
            "baseline_close": round(benchmark_series[baseline_day], 6),
            "daily_return": round(benchmark_return, 10),
            "source": "kline_index_daily",
            "partition_path": partition.relative_to(root).as_posix(),
            "partition_sha256": sha256(partition),
            "anchor_window_coverage": benchmark_coverage,
        },
        "metrics": metrics,
        "data_integrity": integrity,
        "stop": stop,
        "historical_anchor_parity": {
            "all_match": anchor_evidence["comparisons"]["all_match"],
            "row_count": anchor_evidence["comparisons"]["row_count"],
            "matched_r578_windows": anchor_evidence["comparisons"]["matched_r578_windows"],
            "matched_r602_windows": anchor_evidence["comparisons"]["matched_r602_windows"],
        },
        "side_effects": {
            "paper_path_unchanged": side_effects_clear,
            "orders_generated": False,
            "paper_target_generated": False,
            "active_version": None,
            "production_enabled": False,
        },
        "known_limits": [
            "This 2026-12-02 record predates the preregistration freeze and never counts as independent forward OOS.",
            "The current-members cache is as_of 2026-12-04, not a 2026-12-02 PIT snapshot; the record fails closed.",
            "AH premium fields are stale/missing; macro fail-closed is intentional and not repaired by carry-forward.",
            "Industry mapping is a frozen current proxy, not a PIT industry vintage.",
            "Rolling 60-day excess is null because the independent shadow window has not started.",
            "No orders, paper target, active version or production configuration are produced.",
        ],
        "created_at": _now(),
    }
    return record, recent


def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Non-return research infrastructure record; no GBM return claim.",
        },
        {
            "status": "not_applicable",
            "reason": "R578 rules, 73 pairs, v5 data and cost axes are frozen; no parameter search.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R608 standard validation receipt failed: {checked['errors']}")
    return receipt


def _result_markdown(payload: Mapping[str, Any]) -> str:
    checks = payload["gate_results"]["checks"]
    anchors = payload["metrics"]["historical_anchor_parity"]
    observation = payload["metrics"]["first_observation"]
    lines = [
        "# R608 冻结 R578 前向 OOS 影子观察基础设施",
        "",
        "## 结论",
        "",
        "- 合同结论：`watch_only`。本轮只建立影子观察基础设施和首日历史锚点，不是 OOS 收益确认。",
        "- 未生成订单、纸面目标、active version 或生产配置。",
        "",
        "## 冻结哈希",
        "",
        f"- R578 result：`{R578_RESULT}` / `{EXPECTED_R578_RESULT_SHA256}`",
        f"- R578 preregistration：`{R578_PREREG}` / `{EXPECTED_R578_PREREG_SHA256}`",
        f"- R578 runner：`{R578_RUNNER}` / `{EXPECTED_R578_RUNNER_SHA256}`",
        f"- R577A 73-pair canonical：`{CONFIRMED_PAIR_HASH}`",
        f"- v5 tree：`{EXPECTED_V5_TREE_SHA256}`",
        f"- R608 spec：`{payload['metrics']['freeze']['spec_sha256']}`",
        f"- R608 preregistration：`{payload['preregistration_sha256']}`",
        "",
        "## 历史锚点一致性",
        "",
        f"- R578/R602 对比行：{anchors['row_count']}，全部匹配：{'是' if anchors['all_match'] else '否'}。",
        f"- 匹配 R578 窗口：{', '.join(anchors['matched_r578_windows']) or '无'}。",
        f"- 匹配 R602 窗口：{', '.join(anchors['matched_r602_windows']) or '无'}。",
        "",
        "## 首日影子记录",
        "",
        f"- 日期：`{observation['date']}`；状态：`{observation['status']}`；计入独立 OOS：`{observation['counts_toward_forward_oos']}`。",
        f"- record hash：`{observation['record_sha256']}`。",
        f"- PIT 成分：as_of `{observation['membership_as_of']}`，count={observation['membership_count']}，is_pit={observation['membership_is_pit']}。",
        f"- 宏观缺失字段：{', '.join(observation['macro_missing_fields']) or '无'}。",
        f"- 宏观陈旧字段：{', '.join(observation['macro_stale_fields']) or '无'}。",
        f"- 选中目标数：{observation['target_count']}；行业上限：{INDUSTRY_CAP}。",
        f"- 2x 日收益/超额：{observation['2x']['daily_return']:.8f} / {observation['2x']['daily_excess']:+.8f}。",
        f"- 3x 日收益/超额：{observation['3x']['daily_return']:.8f} / {observation['3x']['daily_excess']:+.8f}。",
        f"- 账本 records/head：{payload['metrics']['ledger']['record_count']} / `{payload['metrics']['ledger']['last_record_hash']}`。",
        "",
        "## 基础设施门禁",
        "",
    ]
    for name, passed in checks.items():
        lines.append(f"- {name}: {'通过' if passed else '失败'}")
    lines.extend(
        [
            "",
            "## 已冻结停止条件",
            "",
            "- 2x 累计超额 ≤ -30%；3x ≤ -35%。",
            "- 滚动 60 日超额：2x ≤ -20%、3x ≤ -25%，连续 10 个有效交易日。",
            "- 连续 4 个不重叠 60 日块累计超额为负。",
            "- 连续 5 个交易日 data_gap → suspended；连续 20 日无法恢复 → terminated_data_invalid。",
            "- 官方 000300.SH 连续超过 1 个交易日缺失 → terminated_benchmark_invalid。",
            "- N_final 到期后 NW(20) 单侧 t ≤ 1.645 或年化超额 ≤ 0 → forward_oos_failed。",
            "- 250 日仅为运行下限；确认窗按实际 σ 重估，限制在 1,900–4,400 个有效交易日。",
            "",
            "## 不能推出的结论",
            "",
            "- 不能把 2026-12-02 历史锚点视为冻结后的独立前向 OOS。",
            "- 不能因历史锚点复现 R578/R602 而宣称未来超额有效。",
            "- 不能忽略当前 PIT 缺失和 AH premium fail-closed 数据缺口。",
            "- 不能根据本轮生成订单、纸面目标或生产启用。",
            "",
        ]
    )
    return "\n".join(lines)


def run_study(observation_date: date | None = None) -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    spec_hash = _verified_spec_sha256()
    observation_date = observation_date or ANCHOR_OBSERVATION_DATE
    if observation_date != ANCHOR_OBSERVATION_DATE:
        raise RuntimeError(
            "First R608 execution is pinned to the 2026-12-02 historical anchor; "
            "independent OOS begins on 2026-12-07"
        )
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R608 result already published; use preflight for verification")
    paper_before = _paper_fingerprint()
    print("R608: verifying v5 metadata", file=sys.stderr, flush=True)
    v5_metadata = _load_v5_metadata()
    print("R608: building extended v5 panel", file=sys.stderr, flush=True)
    extended = build_v5_extended_panel(ROOT)
    r542 = _load_script_module("research_r542_recent_failure_attribution")
    runtime = r542.load_runtime(ROOT)
    service = runtime["p5"].portfolio._service()

    anchors, anchor_evidence = _run_historical_anchors(
        runtime, service, extended["panels"]["v5_null_as_zero"]
    )
    observation, recent = _build_first_observation(
        root=ROOT,
        prereg=prereg,
        prereg_hash=prereg_hash,
        spec_hash=spec_hash,
        observation_date=observation_date,
        runtime=runtime,
        service=service,
        extended=extended,
        v5_metadata=v5_metadata,
        anchor_evidence=anchor_evidence,
        paper_before=paper_before,
    )
    appended = append_shadow_observation(ROOT, observation)
    record = appended["record"]
    ledger = verify_shadow_ledger(ROOT)
    field_gate = _observation_field_gate(record)
    if not field_gate["pass"]:
        raise RuntimeError(f"R608 first observation fields incomplete: {field_gate['missing']}")
    manifest = _manifest_payload(
        prereg_hash,
        spec_hash,
        ledger,
        [row for row in _read_ledger(SHADOW_DIR.parent / "r608_shadow_observations.jsonl")],
        stop_state=str(record["stop"]["state"]),
    )
    manifest_path = _write_manifest(manifest)

    anchor_attachment = {
        **anchor_evidence,
        "first_observation": {
            "date": record["date"],
            "record_sha256": record["record_sha256"],
            "status": record["status"],
            "counts_toward_forward_oos": record["counts_toward_forward_oos"],
            "anchor_runs": {cost: _run_summary(run) for cost, run in recent["runs"].items()},
        },
    }
    checks = {
        "preregistration_and_spec_frozen": verify_preregistration()["preregistration_sha256"] == prereg_hash,
        "source_hashes_match": _verify_frozen_sources() == dict(prereg["input_hashes"]),
        "ledger_hash_chain_valid": ledger["valid"] and ledger["record_count"] >= 1,
        "historical_anchor_matches_r578_r602": anchor_evidence["comparisons"]["all_match"],
        "first_observation_fields_complete": field_gate["pass"],
        "stop_conditions_frozen": record["stop"]["rules"] == frozen_stop_rules(),
        "no_paper_side_effects": record["side_effects"]["paper_path_unchanged"],
        "standard_validation_explicit_not_applicable": True,
        "no_execution_outputs": (
            prereg["output_policy"]["active_version"] is None
            and prereg["output_policy"]["orders_generated"] is False
            and prereg["output_policy"]["paper_target_generated"] is False
            and prereg["output_policy"]["production_enabled"] is False
        ),
    }
    gate_pass = all(checks.values())
    conclusion = "watch_only" if gate_pass else "rejected"
    receipt = _standard_validation_receipt()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": prereg_hash,
        "generated_at": _now(),
        "conclusion": conclusion,
        "gate_results": {
            "pass": gate_pass,
            "checks": checks,
            "infrastructure_only": True,
            "first_observation_status": record["status"],
            "first_observation_counts_toward_forward_oos": record["counts_toward_forward_oos"],
            "data_gap_is_fail_closed": record["status"] == "data_gap",
        },
        "metrics": {
            "standard_validation": receipt,
            "freeze": {
                "preregistration_sha256": prereg_hash,
                "spec_sha256": spec_hash,
                "r578_result_sha256": EXPECTED_R578_RESULT_SHA256,
                "r578_preregistration_sha256": EXPECTED_R578_PREREG_SHA256,
                "r578_runner_sha256": EXPECTED_R578_RUNNER_SHA256,
                "r577a_result_sha256": EXPECTED_R577A_RESULT_SHA256,
                "r577a_preregistration_sha256": EXPECTED_R577A_PREREG_SHA256,
                "r577a_runner_sha256": EXPECTED_R577A_RUNNER_SHA256,
                "confirmed_pairs_sha256": CONFIRMED_PAIR_HASH,
                "v5_tree_sha256": EXPECTED_V5_TREE_SHA256,
            },
            "ledger": {
                "path": SHADOW_LEDGER_RELATIVE,
                "head_path": SHADOW_HEAD_RELATIVE,
                "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
                "head_sha256": ledger["head_sha256"],
                "append_only": True,
            },
            "historical_anchor_parity": anchor_evidence["comparisons"],
            "first_observation": {
                "date": record["date"],
                "status": record["status"],
                "counts_toward_forward_oos": record["counts_toward_forward_oos"],
                "record_sha256": record["record_sha256"],
                "record_path": _record_path(_shadow_paths(ROOT), record).relative_to(ROOT).as_posix(),
                "membership_as_of": record["membership"]["as_of"],
                "membership_count": record["membership"]["count"],
                "membership_is_pit": record["membership"]["is_pit"],
                "macro_missing_fields": record["macro"]["missing_fields"],
                "macro_stale_fields": record["macro"]["stale_fields"],
                "target_count": record["selection"]["target_count"],
                "2x": record["metrics"]["2x"],
                "3x": record["metrics"]["3x"],
            },
            "stop_conditions": {
                "frozen": True,
                "rules_sha256": record["stop"]["rules_sha256"],
                "state": record["stop"]["state"],
                "minimum_operational_sessions": 250,
                "confirmatory_sessions": [1900, 4400],
            },
            "no_execution_outputs": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        },
        "source_result_hashes": [
            EXPECTED_R578_RESULT_SHA256,
            EXPECTED_R577A_RESULT_SHA256,
            sha256(R602_RESULT),
            EXPECTED_V5_TREE_SHA256,
            sha256(ATTEMPT1_FAILURE),
            sha256(ATTEMPT2_FAILURE),
        ],
        "formal_evidence": None,
        "known_limits": [
            "R608 is non_return_research infrastructure, not an OOS return confirmation.",
            "The first 2026-12-02 record predates the preregistration freeze and counts_toward_forward_oos=false.",
            "The first record is data_gap because current_members as_of=2026-12-04 is not a 2026-12-02 PIT snapshot.",
            "AH premium fields remain stale/missing; no carry-forward, null-as-zero or synthetic repair is allowed.",
            "v5 macro availability is inferred from dataset partitions, not provider publication timestamps.",
            "Industry classification freezes a current mapping as a non-PIT proxy.",
            "Recent history was repeatedly observed and is not independent OOS.",
            "Attempt 1 failed before result publication on missing envelope identity fields.",
            "Attempt 2 failed before result publication on historical ledger path resolution.",
            "Both failed attempts are preserved; v3 binds both failure events and appends a new revision.",
            "No orders, paper target, active version, production config or parameter rescue are produced.",
        ],
        "negative_knowledge": [
            "Attempt 1 did not satisfy the research result envelope contract and could not publish a result.",
            "Attempt 2 could not verify the preserved attempt-1 daily record before appending the v2 revision.",
            "The 2026-12-02 observation cannot be promoted to independent forward OOS.",
            "The v5 AH premium gap remains a blocking data-integrity failure.",
            "A passing historical-parity gate does not imply future excess.",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    envelope = ResearchResultEnvelope.model_validate(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=_result_markdown(payload),
        operation="r608_forward_oos_shadow_published",
        attachments=[
            (
                "r608_forward_oos_shadow_anchor_evidence.json",
                (_canonical_text(anchor_attachment) + "\n").encode("utf-8"),
            )
        ],
    )
    manifest["research_ledger_record_id"] = published.ledger_record_id
    manifest["result_sha256"] = published.result_sha256
    manifest["markdown_sha256"] = published.markdown_sha256
    _write_manifest(manifest)
    return {
        **payload,
        "published": {
            "result_path": published.result_path.relative_to(ROOT).as_posix(),
            "markdown_path": published.markdown_path.relative_to(ROOT).as_posix(),
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
        "manifest": manifest,
        "recent_prepared_signature": str(recent["prepared"].signature),
        "anchor_windows": sorted(anchors),
    }


def preflight() -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    spec_hash = _verified_spec_sha256()
    ledger = verify_shadow_ledger(ROOT)
    if ledger["record_count"] < 1:
        raise RuntimeError("R608 shadow ledger has no observation")
    records = _read_ledger(SHADOW_DIR.parent / "r608_shadow_observations.jsonl")
    field_gate = _observation_field_gate(records[-1])
    if not field_gate["pass"]:
        raise RuntimeError(f"R608 observation fields incomplete: {field_gate['missing']}")
    result_hash = verify_sidecar(RESULT)
    markdown_hash = verify_sidecar(MARKDOWN)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    prereg_model = ResearchPreregistration.model_validate(prereg)
    errors = validate_result_for_preregistration(
        prereg_model, result, preregistration_sha256=prereg_hash
    )
    if errors:
        raise RuntimeError(f"R608 result/preregistration mismatch: {errors}")
    manifest_path = ROOT / SHADOW_MANIFEST_RELATIVE
    verify_sidecar(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checks = {
        "preregistration_valid": True,
        "spec_valid": True,
        "ledger_chain_valid": ledger["valid"],
        "observation_fields_complete": field_gate["pass"],
        "result_sidecar_valid": result_hash == sha256(RESULT),
        "markdown_sidecar_valid": markdown_hash == sha256(MARKDOWN),
        "result_binds_preregistration": not errors,
        "manifest_head_matches_ledger": manifest["head"] == ledger["last_record_hash"],
        "stop_conditions_frozen": records[-1]["stop"]["rules"] == frozen_stop_rules(),
        "output_policy_disabled": (
            result.output_policy.active_version is None
            and result.output_policy.orders_generated is False
            and result.output_policy.paper_target_generated is False
            and result.output_policy.production_enabled is False
        ),
        "runner_hash_matches": prereg["runner_sha256"] == sha256(Path(__file__).resolve()),
        "source_hashes_match": prereg["input_hashes"] == _source_hashes(),
    }
    if not all(checks.values()):
        raise RuntimeError(f"R608 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {
        "valid": True,
        "checks": checks,
        "preregistration_sha256": prereg_hash,
        "spec_sha256": spec_hash,
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "ledger": ledger,
        "first_observation": {
            "date": records[-1]["date"],
            "status": records[-1]["status"],
            "record_sha256": records[-1]["record_sha256"],
            "counts_toward_forward_oos": records[-1]["counts_toward_forward_oos"],
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("freeze", help="freeze R608 preregistration and spec")
    run_parser = subparsers.add_parser("run", help="run historical anchors and first shadow record")
    run_parser.add_argument("--observation-date", default=str(ANCHOR_OBSERVATION_DATE))
    subparsers.add_parser("preflight", help="verify frozen research, ledger and published artifacts")
    args = parser.parse_args(argv)
    if args.command == "freeze":
        output = {"preregistration": freeze_preregistration().relative_to(ROOT).as_posix()}
        output.update(verify_preregistration())
    elif args.command == "run":
        output = run_study(date.fromisoformat(args.observation_date))
    else:
        output = preflight()
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
