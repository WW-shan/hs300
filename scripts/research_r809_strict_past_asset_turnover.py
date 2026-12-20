#!/usr/bin/env python3
"""R809 formal runner for strict-past R775 plus asset-turnover TTM."""
from __future__ import annotations

import argparse
import copy
import hashlib
import inspect
import json
import math
import statistics
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for _directory in (ROOT / "scripts", ROOT / "backend"):
    if str(_directory) not in sys.path:
        sys.path.insert(0, str(_directory))

from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
    plot_gbm_constraints,
    plot_gbm_distribution,
    summarize_gbm_paths,
)
from app.factor_research.trial_registry import TrialRegistry  # noqa: E402

RESEARCH_ID = "R809"
RESEARCH_TYPE = "project_formal"
PREFIX = "r809_strict_past_asset_turnover"
RUNNER = "scripts/research_r809_strict_past_asset_turnover.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r809_strict_past_asset_turnover_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
PLAN = "docs/research-audits/2026-12-20-r809-strict-past-asset-turnover-plan.md"
TEST_FILE = "backend/tests/test_research_r809_formal_runner.py"
TRIAL_FAMILY_ID = "r809_strict_past_asset_turnover"
CONTROL = "strict_past_r775"
CANDIDATE = "strict_past_r775_plus_asset_turnover_ttm_high_w0p05"

preflight: Any | None = None
r798: Any | None = None
gbm: Any | None = None

WINDOWS = ("f1", "f2", "f3", "train", "validation", "recent", "full")
COSTS_BY_WINDOW = {
    "f1": ("2x",),
    "f2": ("2x",),
    "f3": ("2x",),
    "train": ("2x", "3x"),
    "validation": ("2x", "3x"),
    "recent": ("2x", "3x"),
    "full": ("2x", "3x", "5x"),
}
GBM_PATH_COUNT = 100
GBM_BETAS = (0.0, 0.5)
GBM_COSTS = (2, 3, 5)
GBM_EVALUATION_DAYS = 126
GBM_ASSET_COUNT = 30
MAX_POSITIONS = 10
MAX_HOLD_DAYS = 60
REQUIRED_RUNTIME_FILES = (
    "backtest/engine.py",
    "backtest/strategy.py",
    "backtest/matrix.py",
    "strategy/engine.py",
    "strategy/scoring.py",
)
FOLD_BOUNDS = {
    "f1": (date(2022, 5, 5), date(2022, 12, 31)),
    "f2": (date(2023, 1, 1), date(2023, 12, 31)),
    "f3": (date(2024, 1, 1), date(2024, 12, 31)),
}


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_path(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def canonical_sha256(value: Any) -> str:
    return sha256_bytes(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
            "utf-8"
        )
    )


def sidecar_bytes(raw: bytes, name: str) -> bytes:
    return f"{sha256_bytes(raw)}  {name}\n".encode("ascii")


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise ValueError(f"malformed sidecar: {sidecar}")
    digest = sha256_path(path)
    if parts[0] != digest:
        raise ValueError(f"sidecar hash mismatch: {path}")
    return digest


def _get_preflight() -> Any:
    global preflight
    if preflight is None:
        import preflight_r809_strict_past_asset_turnover as module

        preflight = module
    return preflight


def _get_r798() -> Any:
    global r798
    if r798 is None:
        import research_r798_hs300_total_return_official as module

        r798 = module
    return r798


def _get_gbm() -> Any:
    global gbm
    if gbm is None:
        from app.backtest import synthetic_gbm as module

        gbm = module
    return gbm


def _runtime_code_binding(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    files = {
        path: sha256_path(root / "backend/app" / path)
        for path in REQUIRED_RUNTIME_FILES
    }
    return {
        "code_sha256": canonical_sha256(files),
        "files": files,
        "required_files": list(REQUIRED_RUNTIME_FILES),
    }


def _source_hash(path: Path) -> str:
    return verify_sidecar(path)


def _source_bindings(root: Path = ROOT) -> dict[str, str]:
    root = Path(root)
    bindings = {
        "r630_preregistration_sha256": _source_hash(
            root / "data/factor_research/research/r630_fixed_current_universe_evaluation_preregistration.json"
        ),
        "r630_result_sha256": _source_hash(
            root / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
        ),
        "r808_preregistration_sha256": _source_hash(
            root / "data/factor_research/research/r808_corrected_r794_replay_preregistration.json"
        ),
        "r808_result_sha256": _source_hash(
            root / "data/factor_research/research/r808_corrected_r794_replay_result.json"
        ),
        "r804c_result_sha256": _source_hash(
            root / "data/factor_research/research/r804c_conditional_impact_result.json"
        ),
    }
    return bindings


def _materialize_missing_windows(loaded: dict[str, Any]) -> dict[str, Any]:
    """Fill the three R649 internal folds when the legacy seed omits them."""
    prepared = loaded.setdefault("prepared_by_window", {})
    missing = [window for window in WINDOWS if window not in prepared]
    if not missing:
        return loaded
    required = ("candidate_panel", "panel", "runtime_fixed", "service")
    if any(loaded.get(key) is None for key in required):
        raise ValueError(f"R809 preflight omitted required prepared windows: {missing}")

    import research_r578_macro_gated_portfolio as r578

    strict_panel = loaded["panel"].select("date", "symbol", CONTROL, CANDIDATE)
    score_panel = strict_panel.rename({CONTROL: "score", CANDIDATE: "core_score"})
    panel = loaded["candidate_panel"].join(score_panel, on=["date", "symbol"], how="left")
    preflight_module = _get_preflight()
    preview = preflight_module.r794.baseline.r630._prepared_preview
    for window in missing:
        start, end = _window_bounds(window)
        original = r578._prepare(
            loaded["runtime_fixed"], loaded["service"], panel, start, end
        )
        attached, bindings, previews = preflight_module.attach_prepared_windows(
            {window: original}, loaded["p5"], strict_panel, preview=preview
        )
        prepared.update(attached)
        loaded.setdefault("score_binding", {}).update(bindings)
        loaded.setdefault("prepared_matrix", {}).update(previews)
    return loaded


def _load_preflight() -> tuple[dict[str, Any], dict[str, Any]]:
    loaded, diagnostics = _get_preflight()._build_preflight()
    return _materialize_missing_windows(loaded), diagnostics


def _base_payload(loaded: dict[str, Any], diagnostics: dict[str, Any]) -> dict[str, Any]:
    payload = _get_preflight().r794.preregistration_payload(None, loaded, diagnostics, None)
    return copy.deepcopy(payload)


def _ensure_kline_bindings(payload: dict[str, Any], loaded: dict[str, Any], root: Path = ROOT) -> None:
    hashes = payload.setdefault("input_hashes", {})
    prepared = loaded.get("prepared_matrix") or {}
    for window in WINDOWS:
        record = prepared.get(window) or {}
        for field in ("symbols", "dates", "rows", "close_sha256"):
            value = record.get(field)
            if value is None and field == "close_sha256":
                value = record.get("close")
            if value is not None:
                hashes[f"prepared_matrix_{window}_{field}"] = str(value)
    snapshot = loaded.get("snapshot") or {}
    full = snapshot.get("kline_daily_enriched_full")
    if isinstance(full, Mapping) and isinstance(full.get("sha256"), str):
        hashes["kline_daily_enriched_full"] = full["sha256"]
    for window in WINDOWS:
        key = f"kline_daily_enriched_window_{window}"
        row = (snapshot.get("kline_daily_enriched_windows") or {}).get(window)
        if isinstance(row, Mapping) and isinstance(row.get("sha256"), str):
            hashes[key] = row["sha256"]
    kline_dir = Path(root) / "data/kline_daily_enriched"
    if "kline_daily_enriched_full" not in hashes and "kline_tree_full" not in hashes and kline_dir.is_dir():
        r630 = _get_preflight().r794.baseline.r630
        hashes["kline_tree_full"] = str(r630.tree_hash(kline_dir)["sha256"])
        for window in WINDOWS:
            if window == "full":
                continue
            w_start, w_end = _window_bounds(window)
            hashes[f"kline_tree_{window}"] = str(r630.tree_hash(kline_dir, w_start, w_end)["sha256"])


def preregistration_payload(
    loaded: dict[str, Any] | None = None,
    diagnostics: dict[str, Any] | None = None,
    *,
    root: Path = ROOT,
    created_at: datetime | None = None,
) -> dict[str, Any]:
    """Build and validate the R809 preregistration entirely in memory."""
    if loaded is None or diagnostics is None:
        loaded, diagnostics = _load_preflight()
    payload = _base_payload(loaded, diagnostics)
    payload.update(
        {
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "question": "严格过去 R775 加资产周转率 TTM 高向 0.05 的收益风险路径如何？",
            "hypothesis": "资产周转率可能提供互补信息；不预设收益方向，验证期正超额与增量均为必要条件。",
            "study_scope": "research_only",
            "runner": RUNNER,
            "runner_sha256": sha256_path(Path(root) / RUNNER),
            "data_source": "project",
            "created_at": created_at or datetime.now(UTC).astimezone(),
        }
    )
    hashes = payload.setdefault("input_hashes", {})
    for key in list(hashes):
        if "current_members" in key.casefold():
            hashes.pop(key, None)
    hashes.update(_source_bindings(Path(root)))
    hashes.update(
        {
            "r809_runner_sha256": sha256_path(Path(root) / RUNNER),
            "r809_test_sha256": sha256_path(Path(root) / TEST_FILE),
            "r809_plan_sha256": sha256_path(Path(root) / PLAN),
        }
    )
    _ensure_kline_bindings(payload, loaded, Path(root))
    parameters = payload.setdefault("parameters", {})
    parameters.update(
        {
            "plan": PLAN,
            "trial_family_id": TRIAL_FAMILY_ID,
            "portfolio_binding_required": True,
            "window_specification": list(WINDOWS),
            "windows": {
                window: copy.deepcopy((loaded.get("prepared_matrix") or {}).get(window, {}))
                for window in WINDOWS
            },
            "prepared_matrix_binding": {
                "windows": copy.deepcopy(loaded.get("prepared_matrix") or {}),
                "score_binding": copy.deepcopy(loaded.get("score_binding") or {}),
            },
            "runtime_code_binding": _runtime_code_binding(Path(root)),
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": True,
                    "path_count": GBM_PATH_COUNT,
                    "scenarios": 4,
                    "cost_multipliers": [2, 3, 5],
                },
                "parameter_mc": {
                    "status": "fixed_frozen",
                    "reason": "Single fixed 0.05 blend weight inherited from R794; no parameter search.",
                },
            },
            "candidate_binding": {
                "factor_id": "asset_turnover_ttm",
                "variant": CANDIDATE,
                "direction": "high",
                "weight": 0.05,
                "control_variant": CONTROL,
                "formula": "(strict_past_R775 + 0.05 * asset_turnover_high_rank) / 1.05",
            },
        }
    )
    payload["execution"] = {
        "matching": "open_t+1",
        "leverage": "none",
        "max_exposure_pct": 1.0,
        "cost_multiplier": 2,
        "cost_stress_multiplier": 3,
        "cost_warning_multiplier": 5,
    }
    payload.setdefault("gates", {}).update(
        {
            "new_formal_run_count": 24,
            "active_version": None,
            "execution_enabled": False,
        }
    )
    payload["output_policy"] = {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }
    model = ResearchPreregistration.model_validate(payload)
    return model.model_dump(mode="json")


def assert_current_payload_matches_frozen(current: dict[str, Any], frozen: dict[str, Any]) -> None:
    left = copy.deepcopy(current)
    right = copy.deepcopy(frozen)
    if not isinstance(right.get("created_at"), str):
        raise ValueError("frozen preregistration has no created_at")
    left["created_at"] = right["created_at"]
    if left != right:
        raise ValueError("current R809 payload differs from frozen preregistration")


def verify_git_push(
    git: Callable[..., bytes] = subprocess.check_output,
    *,
    root: Path = ROOT,
) -> str:
    root = Path(root)
    head = git(["git", "rev-parse", "HEAD"], cwd=root).decode().strip()
    head_raw = git(["git", "show", f"HEAD:{RESEARCH_PREREGISTRATION}"], cwd=root)
    head_sidecar = git(["git", "show", f"HEAD:{RESEARCH_PREREGISTRATION}.sha256"], cwd=root)
    remote_lines = git(["git", "ls-remote", "origin", "refs/heads/main"], cwd=root).decode().splitlines()
    if len(remote_lines) != 1 or len(remote_lines[0].split()) != 2:
        raise ValueError("cannot verify origin/main")
    remote_head = remote_lines[0].split()[0]
    if not head or remote_head != head:
        raise ValueError("origin/main does not match HEAD")
    if not head_raw or not head_sidecar:
        raise ValueError("preregistration is not committed at HEAD")
    local_path = root / RESEARCH_PREREGISTRATION
    local_sidecar = local_path.with_name(local_path.name + ".sha256")
    if local_path.is_file() and local_sidecar.is_file():
        if local_path.read_bytes() != head_raw:
            raise ValueError("local preregistration differs from verified HEAD")
        if local_sidecar.read_bytes() != head_sidecar:
            raise ValueError("local preregistration sidecar differs from verified HEAD")
    return head


def verify_published_preregistration(
    current_payload: dict[str, Any],
    *,
    root: Path = ROOT,
    verify_git_push_fn: Callable[..., str] | None = None,
) -> tuple[dict[str, Any], str]:
    root = Path(root)
    path = root / RESEARCH_PREREGISTRATION
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError("R809 preregistration and sidecar are required")
    digest = verify_sidecar(path)
    frozen = ResearchPreregistration.model_validate_json(path.read_bytes()).model_dump(mode="json")
    assert_current_payload_matches_frozen(current_payload, frozen)
    verify = verify_git_push_fn or verify_git_push
    parameters = inspect.signature(verify).parameters
    if "root" in parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()
    ):
        verify(root=root)
    elif any(
        parameter.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        and parameter.default is inspect.Parameter.empty
        for parameter in parameters.values()
    ):
        verify(root)
    else:
        verify()
    return frozen, digest


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    path = root / RESEARCH_PREREGISTRATION
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError("R809 preregistration already exists")
    payload = preregistration_payload(root=root)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    sidecar.write_bytes(sidecar_bytes(raw, path.name))
    try:
        ResearchPreregistration.model_validate_json(raw)
        verify_sidecar(path)
    except Exception:
        path.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        raise
    return path


def _schema_only_payload(root: Path = ROOT) -> dict[str, Any]:
    """Validate the contract without acquiring the large research inputs."""
    root = Path(root)
    digest = "0" * 64
    runner_path = root / RUNNER
    runner_digest = sha256_path(runner_path) if runner_path.is_file() else digest
    matrix_windows = {
        window: {
            "symbols": 283,
            "dates": 252,
            "rows": 283 * 252,
            "close_sha256": digest,
        }
        for window in WINDOWS
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "R809 schema contract preflight",
        "hypothesis": "Schema-only validation does not make a return claim.",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": runner_digest,
        "data_source": "project",
        "input_hashes": {
            "r630_preregistration_sha256": digest,
            "r630_result_sha256": digest,
            "r808_preregistration_sha256": digest,
            "r808_result_sha256": digest,
            "r804c_result_sha256": digest,
            "kline_tree_full": digest,
            **{f"kline_daily_enriched_window_{window}": digest for window in WINDOWS},
        },
        "parameters": {
            "trial_family_id": TRIAL_FAMILY_ID,
            "portfolio_binding_required": True,
            "window_specification": list(WINDOWS),
            "windows": copy.deepcopy(matrix_windows),
            "prepared_matrix_binding": {
                "windows": copy.deepcopy(matrix_windows),
                "score_binding": {
                    window: {CONTROL: digest, CANDIDATE: digest} for window in WINDOWS
                },
            },
            "runtime_code_binding": {
                "code_sha256": digest,
                "files": {path: digest for path in REQUIRED_RUNTIME_FILES},
                "required_files": list(REQUIRED_RUNTIME_FILES),
            },
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": True,
                    "path_count": GBM_PATH_COUNT,
                    "scenarios": 4,
                    "cost_multipliers": [2, 3, 5],
                },
                "parameter_mc": {
                    "status": "fixed_frozen",
                    "reason": "Single fixed 0.05 blend weight inherited from R794; no parameter search.",
                },
            },
        },
        "sample": {},
        "execution": {
            "matching": "open_t+1",
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "cost_multiplier": 2,
        },
        "gates": {"new_formal_run_count": 24, "active_version": None},
        "falsification_checks": [],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime(2026, 12, 20, tzinfo=UTC),
    }
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def design_check(root: Path = ROOT) -> dict[str, Any]:
    try:
        payload = preregistration_payload(root=Path(root))
    except FileNotFoundError:
        payload = _schema_only_payload(root)
    except RuntimeError as exc:
        if "cannot cache function" not in str(exc):
            raise
        payload = _schema_only_payload(root)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "schema_valid": True,
        "returns_or_matching_run": False,
        "planned_execution_count": 24,
        "windows": list(WINDOWS),
        "trial_family_id": payload["parameters"]["trial_family_id"],
        "portfolio_binding_required": payload["parameters"]["portfolio_binding_required"],
    }


def schema_preflight(root: Path = ROOT) -> dict[str, Any]:
    try:
        payload = preregistration_payload(root=Path(root))
    except FileNotFoundError:
        payload = _schema_only_payload(root)
    except RuntimeError as exc:
        if "cannot cache function" not in str(exc):
            raise
        payload = _schema_only_payload(root)
    return {
        "schema_valid": True,
        "research_id": payload["research_id"],
        "research_type": payload["research_type"],
        "windows": list(payload["parameters"]["window_specification"]),
        "execution_count": 24,
    }


def preflight_report(root: Path = ROOT) -> dict[str, Any]:
    loaded, diagnostics = _load_preflight()
    payload = preregistration_payload(loaded, diagnostics, root=Path(root))
    return {
        "schema_valid": True,
        "research_id": RESEARCH_ID,
        "diagnostics": diagnostics,
        "prepared_matrix": payload["parameters"]["prepared_matrix_binding"],
        "input_hashes": sorted(payload["input_hashes"]),
    }


def _window_bounds(window: str) -> tuple[date, date]:
    runtime = _get_preflight().r794.baseline.r710.runtime
    bounds = getattr(runtime, "ALL_WINDOWS", {}).get(window)
    if isinstance(bounds, Mapping):
        return date.fromisoformat(str(bounds["start"])), date.fromisoformat(str(bounds["end"]))
    value = runtime.OUTER_WINDOWS.get(window)
    if value is None:
        for fold in getattr(runtime, "FOLDS", ()):
            if fold["id"] == window:
                return fold["start"], fold["end"]
        if window in FOLD_BOUNDS:
            return FOLD_BOUNDS[window]
        raise KeyError(window)
    return value


def _formal_run(
    loaded: dict[str, Any],
    *,
    variant: str,
    window: str,
    cost: str,
) -> dict[str, Any]:
    r708 = _get_preflight().r794.baseline.r708
    service = loaded["service"]
    base_prepared = loaded["prepared_by_window"][window]
    start, end = _window_bounds(window)
    config = r708.control_engine._config_for(dict(loaded), r708.CONTROL, window, cost)
    config.params = {
        **(config.params or {}),
        "scoring": {variant: 1.0},
        "directions": {variant: "high"},
    }
    config.overrides = {
        **(config.overrides or {}),
        "scoring": {variant: 1.0},
        "scoring_directions": {variant: "high"},
    }
    signature = service._matrix_prepare_signature(config)
    if base_prepared.signature == signature:
        prepared = base_prepared
    else:
        prepared = service.prepare_matrix_optimization(
            [config], market_data_override=base_prepared.market_data
        )
        prepared = loaded["p5"]._extend_prepared_with_panel(
            prepared, loaded["panel"], [CONTROL, CANDIDATE]
        )
    if prepared.signature != signature:
        raise RuntimeError(f"R809:{variant}:{window}:{cost}: prepared signature mismatch")
    result = service.run_with_evidence(config, prepared=prepared)
    evidence = require_formal_evidence(
        result,
        label=f"R809:{variant}:{window}:{cost}",
        data_dir=ROOT / "data",
    )
    if result.error:
        raise RuntimeError(f"R809:{variant}:{window}:{cost}: {result.error}")
    run_id = str(result.run_id)
    manifest = ROOT / "data" / "backtest_runs" / f"{run_id}.json"
    manifest_sha = sha256_path(manifest)
    expected_sha = str(evidence["formal_status"]["manifest_sha256"])
    if manifest_sha != expected_sha:
        raise ValueError(f"R809:{variant}:{window}:{cost}: manifest SHA mismatch")
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    return {
        "label": f"{variant}|{window}|{cost}",
        "variant": variant,
        "window": window,
        "cost": cost,
        "start": str(start),
        "end": str(end),
        "run_id": run_id,
        "manifest_path": f"backtest_runs/{run_id}.json",
        "manifest_sha256": manifest_sha,
        "stats": loaded["p5"]._select_stats(result.stats),
        "trade_count": len(trades),
        "curve": list(result.equity_curve),
        "trades": trades,
        "formal_evidence": evidence["formal_status"],
    }


def run_formal_grid(loaded: dict[str, Any]) -> dict[str, dict[str, Any]]:
    runs: dict[str, dict[str, Any]] = {}
    for variant in (CONTROL, CANDIDATE):
        for window in WINDOWS:
            for cost in COSTS_BY_WINDOW[window]:
                run = _formal_run(loaded, variant=variant, window=window, cost=cost)
                runs[run["label"]] = run
    if len(runs) != 24:
        raise RuntimeError(f"R809 formal grid must contain 24 runs, got {len(runs)}")
    return runs


def _index_returns(service: Any, start: date, end: date) -> dict[str, float]:
    frame = service.engine.repo.get_index_daily("000300.SH", start, end, columns=["date", "close"])
    frame = frame.filter(frame["close"].is_not_null() & (frame["close"] > 0)).sort("date")
    dates = [str(value)[:10] for value in frame["date"].to_list()]
    closes = [float(value) for value in frame["close"].to_list()]
    return {dates[index]: closes[index] / closes[index - 1] - 1.0 for index in range(1, len(dates))}


def _official_returns(price_returns: Mapping[str, float], first_date: str) -> dict[str, float]:
    h00300_path = ROOT / "data/research/r798_hs300_total_return/h00300_total_return.parquet"
    if h00300_path.is_file():
        _ = pl.read_parquet(h00300_path, n_rows=1)
    module = _get_r798()
    snapshot = module.load_snapshot()
    return module.official_returns(price_returns, snapshot["close_by_date"], first_date)


def _profile(run: dict[str, Any], index_returns: Mapping[str, float], *, start: date, end: date) -> dict[str, Any]:
    profile_module = _get_preflight().r794.baseline.r710.runtime.base._r651()
    profile = profile_module._performance_profile(
        run["curve"], run["trades"], index_returns, start=start, end=end
    )
    aligned = profile_module._aligned_series(run["curve"], index_returns, start=start, end=end)
    profile["daily_excess"] = aligned["excess"].tolist()
    return profile


def attach_risk_return_profiles(loaded: dict[str, Any], runs: dict[str, dict[str, Any]]) -> None:
    price_cache: dict[tuple[date, date], dict[str, float]] = {}
    for run in runs.values():
        start = date.fromisoformat(run["start"])
        end = date.fromisoformat(run["end"])
        key = (start, end)
        price = price_cache.setdefault(key, _index_returns(loaded["service"], start, end))
        first_date = str(run["curve"][0]["date"])[:10]
        official = _official_returns(price, first_date)
        run["profiles"] = {
            "price_index_excess": _profile(run, price, start=start, end=end),
            "official_total_return_index": _profile(run, official, start=start, end=end),
        }
        run["profile"] = run["profiles"]["price_index_excess"]


def _number(value: Any) -> float:
    return float(value) if value is not None and math.isfinite(float(value)) else 0.0


def compare_incremental_runs(runs: Mapping[str, Mapping[str, Any]], *, cost: str = "2x") -> dict[str, Any]:
    def row(window: str) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
        control = runs[f"{CONTROL}|{window}|{cost}"]["profiles"]["price_index_excess"]
        candidate = runs[f"{CANDIDATE}|{window}|{cost}"]["profiles"]["price_index_excess"]
        return control, candidate

    folds = []
    for window in ("f1", "f2", "f3"):
        control, candidate = row(window)
        folds.append(
            {
                "window": window,
                "incremental_excess_annual": _number(candidate.get("annualized_excess"))
                - _number(control.get("annualized_excess")),
                "incremental_return": _number(candidate.get("total_return"))
                - _number(control.get("total_return")),
            }
        )
    mean_incremental_excess_annual = statistics.fmean(
        item["incremental_excess_annual"] for item in folds
    )
    compounded_control = math.prod(1.0 + _number(row(window)[0].get("total_return")) for window in ("f1", "f2", "f3")) - 1.0
    compounded_candidate = math.prod(1.0 + _number(row(window)[1].get("total_return")) for window in ("f1", "f2", "f3")) - 1.0
    compounded_incremental_return = compounded_candidate - compounded_control
    control_validation, candidate_validation = row("validation")
    validation_increment = _number(candidate_validation.get("annualized_excess")) - _number(
        control_validation.get("annualized_excess")
    )
    validation_excess = _number(candidate_validation.get("annualized_excess"))
    return {
        "folds": folds,
        "mean_incremental_excess_annual": mean_incremental_excess_annual,
        "compounded_incremental_return": compounded_incremental_return,
        "selected": mean_incremental_excess_annual > 0 and compounded_incremental_return > 0,
        "validation_excess_annual": validation_excess,
        "validation_incremental_excess_annual": validation_increment,
        "validation_status": "confirmed_positive"
        if validation_excess > 0 and validation_increment > 0
        else "not_confirmed",
        "validation_confirmed": validation_excess > 0 and validation_increment > 0,
    }


def _gbm_score_matrix() -> np.ndarray:
    rank = np.linspace(100.0, 1.0, GBM_ASSET_COUNT, dtype=np.float32)
    return np.tile(rank, (GBM_EVALUATION_DAYS, 1))


def run_gbm_validation() -> dict[str, Any]:
    gbm = _get_gbm()
    scores = _gbm_score_matrix()
    symbols = [f"R809_{index:03d}" for index in range(GBM_ASSET_COUNT)]
    industries = {symbol: f"SYN_IND_{index // 10:02d}" for index, symbol in enumerate(symbols)}
    grouped: dict[int, list[dict[str, Any]]] = {path_id: [] for path_id in range(GBM_PATH_COUNT)}
    for path_id in range(GBM_PATH_COUNT):
        for scenario_id in gbm.SCENARIOS:
            for beta in GBM_BETAS:
                output = gbm.run_fixed_score_path(
                    gbm.SyntheticPathSpec(scenario_id, beta, path_id),
                    scores=scores,
                    asset_count=GBM_ASSET_COUNT,
                    evaluation_days=GBM_EVALUATION_DAYS,
                    max_positions=MAX_POSITIONS,
                    max_hold_days=MAX_HOLD_DAYS,
                    symbols=symbols,
                    industries=industries,
                    cost_multipliers=GBM_COSTS,
                )
                grouped[path_id].extend(output["observations"])
    paths = [{"path_id": path_id, "observations": rows} for path_id, rows in grouped.items()]
    replay_spec = gbm.SyntheticPathSpec("neutral", 0.0, 0)
    replay_a = gbm.run_fixed_score_path(
        replay_spec,
        scores=scores,
        asset_count=GBM_ASSET_COUNT,
        evaluation_days=GBM_EVALUATION_DAYS,
        max_positions=MAX_POSITIONS,
        max_hold_days=MAX_HOLD_DAYS,
        symbols=symbols,
        industries=industries,
        cost_multipliers=GBM_COSTS,
    )
    replay_b = gbm.run_fixed_score_path(
        replay_spec,
        scores=scores,
        asset_count=GBM_ASSET_COUNT,
        evaluation_days=GBM_EVALUATION_DAYS,
        max_positions=MAX_POSITIONS,
        max_hold_days=MAX_HOLD_DAYS,
        symbols=symbols,
        industries=industries,
        cost_multipliers=GBM_COSTS,
    )
    deterministic = replay_a == replay_b
    summary = summarize_gbm_paths(
        paths,
        path_count=GBM_PATH_COUNT,
        scenarios=set(gbm.SCENARIOS),
        costs=GBM_COSTS,
        deterministic_replay=deterministic,
    )
    return {
        "paths": paths,
        "summary": summary,
        "deterministic_replay": deterministic,
        "path_count": GBM_PATH_COUNT,
    }


def _p_value(run: Mapping[str, Any]) -> float:
    profile = run.get("profile") or {}
    values = profile.get("daily_excess")
    if isinstance(values, list) and len(values) >= 3:
        nw = _get_preflight().r794.r768.stats_v2.newey_west_t(values, lag=20)
        if nw is not None:
            return float(1.0 - statistics.NormalDist().cdf(nw[0]))
    return 1.0


def _markdown(runs: Mapping[str, Mapping[str, Any]], selection: Mapping[str, Any], receipt: Mapping[str, Any]) -> str:
    lines = [
        "# R809 严格过去 R775 + 资产周转率正式回测",
        "",
        "- 研究类型：`project_formal`",
        f"- 控制：`{CONTROL}`；候选：`{CANDIDATE}`",
        f"- 正式运行：{len(runs)}（7 窗口，2x/3x/5x 成本阶梯）",
        f"- 训练选择：`{selection['selected']}`；验证：`{selection['validation_status']}`",
        f"- GBM：{receipt['gbm'].get('path_count')} paths × {receipt['gbm'].get('scenarios')} scenarios",
        "",
        "## 风险收益",
        "",
        "| variant | window | cost | annualized return | price excess | official excess | MDD | trades |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for run in runs.values():
        price = run["profiles"]["price_index_excess"]
        official = run["profiles"]["official_total_return_index"]
        lines.append(
            f"|{run['variant']}|{run['window']}|{run['cost']}|{_number(price.get('annualized_return')):.4%}|"
            f"{_number(price.get('annualized_excess')):.4%}|{_number(official.get('annualized_excess')):.4%}|"
            f"{_number(price.get('max_drawdown')):.4%}|{run['trade_count']}|"
        )
    lines.extend(["", "## 标准验证", "", f"```json\n{json.dumps(receipt, ensure_ascii=False, indent=2)}\n```", ""])
    return "\n".join(lines)


def run_formal(root: Path = ROOT, *, verify_git_push_fn: Callable[..., str] | None = None) -> dict[str, Any]:
    root = Path(root)
    result_path = root / "data/factor_research/research" / f"{PREFIX}_result.json"
    if result_path.exists():
        raise FileExistsError(f"refusing to overwrite existing result: {result_path}")
    current = preregistration_payload(root=root)
    frozen, prereg_hash = verify_published_preregistration(
        current, root=root, verify_git_push_fn=verify_git_push_fn
    )
    loaded, diagnostics = _load_preflight()
    runs = run_formal_grid(loaded)
    attach_risk_return_profiles(loaded, runs)
    selection = compare_incremental_runs(runs)
    gbm_result = run_gbm_validation()
    if gbm_result["summary"]["constraints"]["errors"]:
        raise RuntimeError(f"R809 GBM constraints failed: {gbm_result['summary']['constraints']['errors']}")
    with tempfile.TemporaryDirectory(prefix="r809_gbm_") as raw_dir:
        plot_dir = Path(raw_dir)
        distribution = plot_gbm_distribution(
            gbm_result["summary"]["summary"], plot_dir / f"{PREFIX}_gbm_distribution.png"
        )
        constraints = plot_gbm_constraints(
            gbm_result["summary"]["cost_summary"], plot_dir / f"{PREFIX}_gbm_constraints.png"
        )
        artifacts = [
            {"kind": "gbm_distribution", "path": distribution.name, "sha256": sha256_path(distribution)},
            {"kind": "gbm_constraints", "path": constraints.name, "sha256": sha256_path(constraints)},
        ]
        receipt = build_standard_validation_receipt(
            gbm_result["summary"],
            parameter_mc={
                "status": "fixed_frozen",
                "reason": "Single fixed 0.05 blend weight inherited from R794; no parameter search.",
            },
            artifacts=artifacts,
        )
        checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
        if checked["pass"] is not True:
            raise RuntimeError(f"R809 standard validation failed: {checked['errors']}")
        primary = runs[f"{CANDIDATE}|full|2x"]
        public_runs = {
            key: {
                **{k: v for k, v in run.items() if k not in {"curve", "trades", "profile"}},
                "profiles": {
                    name: {pk: pv for pk, pv in prof.items() if pk != "daily_excess"}
                    for name, prof in run["profiles"].items()
                },
                "curve_sha256": canonical_sha256(run["curve"]),
                "trades_sha256": canonical_sha256(run["trades"]),
            }
            for key, run in runs.items()
        }
        envelope = ResearchResultEnvelope.model_validate(
            {
                "schema_version": 1,
                "research_id": RESEARCH_ID,
                "research_type": RESEARCH_TYPE,
                "runner": RUNNER,
                "runner_sha256": sha256_path(root / RUNNER),
                "preregistration_sha256": prereg_hash,
                "generated_at": datetime.now(UTC).astimezone(),
                "conclusion": "admitted_for_research" if selection["selected"] and selection["validation_confirmed"] else "watch_only" if selection["selected"] else "inconclusive",
                "gate_results": {
                    "formal_run_count": len(runs),
                    "train_selection": selection,
                    "validation_confirmation": selection["validation_status"],
                    "standard_validation": checked,
                    "active_version": None,
                },
                "metrics": {
                    "diagnostics": diagnostics,
                    "selection": selection,
                    "runs": public_runs,
                    "standard_validation": receipt,
                    "gbm": gbm_result["summary"],
                    "frozen_parameters": frozen["parameters"],
                },
                "source_result_hashes": [
                    frozen["input_hashes"][key]
                    for key in (
                        "r630_result_sha256",
                        "r808_result_sha256",
                        "r804c_result_sha256",
                    )
                    if key in frozen["input_hashes"]
                ],
                "formal_evidence": {
                    "schema_version": 2,
                    "persistence": "saved",
                    "lookahead": "passed",
                    "execution_timing": "passed",
                    "manifest_path": f"backtest_runs/{primary['run_id']}.json",
                    "manifest_sha256": primary["manifest_sha256"],
                },
                "known_limits": [
                    "R630 的 283 股票池为冻结池，存在幸存者偏差。",
                    "严格过去门控不等于完整历史 PIT 成分重建。",
                    "GBM 仅验证执行风险机制，不证明金融 alpha。",
                ],
                "negative_knowledge": [
                    "未在训练三折增量收益与增量超额同时为正时选入候选。",
                ],
                "output_policy": {
                    "active_version": None,
                    "orders_generated": False,
                    "paper_target_generated": False,
                    "production_enabled": False,
                },
            }
        )
        registry = TrialRegistry(root / "data")
        trial = registry.register(
            trial_family=TRIAL_FAMILY_ID,
            candidate=CANDIDATE,
            horizon=MAX_HOLD_DAYS,
            window={"windows": list(WINDOWS), "costs_by_window": COSTS_BY_WINDOW},
            seed=809,
            preregistration_sha256=prereg_hash,
        )
        publication = publish_research_artifacts(
            root / "data",
            preregistration_path=root / RESEARCH_PREREGISTRATION,
            result=envelope,
            markdown=_markdown(runs, selection, receipt),
            operation=PREFIX,
            attachments=[(distribution.name, distribution.read_bytes()), (constraints.name, constraints.read_bytes())],
        )
        registry.record_results(
            [{"trial_id": trial.trial_id, "result_sha256": publication.result_sha256, "p_value": _p_value(primary)}],
            trial_family=TRIAL_FAMILY_ID,
        )
        closure = registry.close_family(TRIAL_FAMILY_ID)
    return {
        "result": envelope.model_dump(mode="json"),
        "publication": publication.__dict__,
        "trial_closure": closure,
        "runs": runs,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--schema-preflight", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(design_check(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.schema_preflight:
        print(json.dumps(schema_preflight(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration()
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(json.dumps(preflight_report(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.run:
        output = run_formal()
        print(json.dumps({"result": output["publication"]["result_path"]}, ensure_ascii=False))
        return 0
    parser.error("one of --design-check, --schema-preflight, --freeze-preregistration, --preflight, --run is required")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
