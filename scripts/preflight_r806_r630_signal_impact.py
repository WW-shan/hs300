#!/usr/bin/env python3
"""Read-only R806 signal-impact diagnostic for the shared market-cap fix.

This supplements (and does not rewrite) R802 evidence. It compares the old
"missing shares => no cap filter" signal path with the current fail-closed
raw-close market-cap filter over R802's seven dynamic-member windows.
No matcher, simulator, return, IC, account, order, or publication path is used.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any
from unittest.mock import patch

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
R630_PREREG = "data/factor_research/research/r630_fixed_current_universe_evaluation_preregistration.json"
R630_RESULT = "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
R802_RESULT = "data/factor_research/research/r802_dynamic_membership_result.json"
R613_EVENTS = "data/research/r613_share_history/share_events.parquet"
R613_QA = "data/research/r613_share_history/qa_report.json"
WINDOWS = ("f1", "f2", "f3", "train", "validation", "recent", "full")
FIELDS = ("static13_cq", "static13_cq_r769_r768_equal_blend")
SHARE_COLUMNS = ("symbol", "change_date", "notice_date", "listing_date", "total_shares", "float_shares")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def text_list_sha256(items: list[str]) -> str:
    digest = hashlib.sha256()
    for item in items:
        digest.update(str(item).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    digest = sha256(path)
    if len(parts) != 2 or parts[1] != path.name or parts[0] != digest:
        raise ValueError(f"invalid artifact sidecar: {sidecar}")
    return digest


def validate_r630_snapshot(prereg: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Validate the immutable 300/283 R630 snapshot reconstructed from its result."""
    if prereg.get("research_id") != "R630" or result.get("research_id") != "R630":
        raise ValueError("R630 artifact identity mismatch")
    if result.get("preregistration_sha256") is None:
        raise ValueError("R630 result lacks preregistration binding")
    universe = result.get("metrics", {}).get("universe", {})
    coverage = universe.get("coverage_table")
    selected = universe.get("selected_symbols")
    excluded = universe.get("excluded")
    if not isinstance(coverage, list) or not isinstance(selected, list) or not isinstance(excluded, list):
        raise ValueError("R630 frozen coverage/member tables are incomplete")
    if len(coverage) != 300 or len({row.get("symbol") for row in coverage}) != 300:
        raise ValueError("R630 coverage table must contain 300 unique members")
    symbols = sorted(str(row["symbol"]) for row in coverage)
    if not isinstance(selected, list) or selected != sorted(set(selected)) or len(selected) != 283:
        raise ValueError("R630 selected-member axis must contain sorted unique 283 symbols")
    selected_from_table = sorted(str(row["symbol"]) for row in coverage if row.get("selected") is True)
    excluded_from_table = [row for row in coverage if row.get("selected") is not True]
    if selected != selected_from_table or excluded != excluded_from_table:
        raise ValueError("R630 member tables do not reconcile")
    hashes = prereg.get("input_hashes", {})
    expected = {
        "fixed_pool_symbols": text_list_sha256(selected),
        "fixed_pool_coverage_table": canonical_sha256(coverage),
        "fixed_pool_exclusion_table": canonical_sha256(excluded),
    }
    for key, value in expected.items():
        if hashes.get(key) != value:
            raise ValueError(f"R630 frozen input hash mismatch: {key}")
    if hashes.get("fixed_pool_symbols") != universe.get("selected_symbols_sha256"):
        raise ValueError("R630 selected-symbol digest mismatch")
    if hashes.get("fixed_pool_coverage_table") != universe.get("coverage_table_sha256"):
        raise ValueError("R630 coverage-table digest mismatch")
    if hashes.get("fixed_pool_exclusion_table") != universe.get("exclusion_table_sha256"):
        raise ValueError("R630 exclusion-table digest mismatch")
    return {
        "current_member_count": len(symbols),
        "selected_member_count": len(selected),
        "coverage_symbols_sha256": text_list_sha256(symbols),
        "selected_symbols_sha256": expected["fixed_pool_symbols"],
        "coverage_table_sha256": expected["fixed_pool_coverage_table"],
        "exclusion_table_sha256": expected["fixed_pool_exclusion_table"],
        "reconstruction_source": "R630 frozen result.metrics.universe tables; not current-members endpoint",
    }


def verify_r630_dependency(root: Path) -> dict[str, Any]:
    prereg_path, result_path = root / R630_PREREG, root / R630_RESULT
    prereg_sha = verify_sidecar(prereg_path)
    result_sha = verify_sidecar(result_path)
    prereg, result = json.loads(prereg_path.read_bytes()), json.loads(result_path.read_bytes())
    if result.get("preregistration_sha256") != prereg_sha:
        raise ValueError("R630 result does not bind to frozen preregistration")
    return {
        "preregistration_sha256": prereg_sha,
        "result_sha256": result_sha,
        "snapshot": validate_r630_snapshot(prereg, result),
    }


def allow_runtime_binding_drift(verify: Any, path: Path, expected: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Call frozen verifier after permitting only runtime_code_binding differences."""
    from app.factor_research.research_contract import ResearchPreregistration

    frozen = ResearchPreregistration.model_validate_json(path.read_bytes()).model_dump(mode="json")
    candidate = copy.deepcopy(expected)
    # The project verifier intentionally treats creation time as frozen metadata.
    candidate["created_at"] = frozen.get("created_at")
    candidate_parameters = candidate.get("parameters", {})
    frozen_parameters = frozen.get("parameters", {})
    if "runtime_code_binding" not in candidate_parameters or "runtime_code_binding" not in frozen_parameters:
        raise ValueError("missing runtime_code_binding subtree")
    current_binding = copy.deepcopy(candidate_parameters["runtime_code_binding"])
    frozen_binding = copy.deepcopy(frozen_parameters["runtime_code_binding"])
    assert_runtime_only_difference(candidate, frozen)
    candidate_parameters["runtime_code_binding"] = frozen_binding
    candidate_real = candidate_parameters.get("real_preflight", {})
    frozen_real = frozen_parameters.get("real_preflight", {})
    if isinstance(candidate_real, dict) and isinstance(frozen_real, dict):
        candidate_hashes = candidate_real.get("source_sha256", {})
        frozen_hashes = frozen_real.get("source_sha256", {})
        for name in ("backend/app/backtest/matrix.py", "backend/app/backtest/strategy.py", "backend/app/strategy/engine.py"):
            if name in frozen_hashes:
                candidate_hashes[name] = frozen_hashes[name]
    digest = verify(path, candidate)
    return digest, {"frozen": frozen_binding, "current": current_binding}


def assert_runtime_only_difference(expected: dict[str, Any], frozen: dict[str, Any]) -> None:
    candidate = copy.deepcopy(expected)
    reference = copy.deepcopy(frozen)
    candidate_parameters = candidate.get("parameters", {})
    reference_parameters = reference.get("parameters", {})
    if "runtime_code_binding" not in candidate_parameters or "runtime_code_binding" not in reference_parameters:
        raise ValueError("missing runtime_code_binding subtree")
    candidate_parameters.pop("runtime_code_binding")
    reference_parameters.pop("runtime_code_binding")
    # The corrected shared filter/field dependency changes only these source
    # fingerprints.  Keep every other frozen input and plan byte-for-byte bound.
    for payload in (candidate, reference):
        payload.pop("created_at", None)
        real = payload.get("parameters", {}).get("real_preflight", {})
        hashes = real.get("source_sha256", {}) if isinstance(real, dict) else {}
        for name in ("backend/app/backtest/matrix.py", "backend/app/backtest/strategy.py", "backend/app/strategy/engine.py"):
            hashes.pop(name, None)
    if candidate != reference:
        def _first_diff(a, b, prefix=""):
            if isinstance(a, dict) and isinstance(b, dict):
                for key in sorted(set(a) | set(b)):
                    if key not in a or key not in b:
                        return prefix + "/" + key
                    found = _first_diff(a[key], b[key], prefix + "/" + key)
                    if found:
                        return found
            elif a != b:
                return prefix
            return None
        raise ValueError("non-runtime frozen R802/R804C binding drift at " + str(_first_diff(candidate, reference)))



def legacy_filter(basic_filter: dict[str, Any]) -> dict[str, Any]:
    """Recreate the historical missing-share behavior, changing cap bounds only."""
    result = dict(basic_filter)
    result["market_cap_min"] = None
    result["market_cap_max"] = None
    return result


def matrix_with_total_shares(market: Any, total_shares: np.ndarray) -> Any:
    values = np.array(total_shares, dtype=np.float64, copy=True)
    if values.shape != market.shape:
        raise ValueError("total-shares matrix shape mismatch")
    values.flags.writeable = False
    fields = dict(market.fields)
    fields["total_shares"] = values
    return replace(market, fields=MappingProxyType(fields))


def compare_signals(legacy: Any, revised: Any) -> dict[str, Any]:
    entry_diff = int(np.count_nonzero(legacy.entry != revised.entry))
    exit_diff = int(np.count_nonzero(legacy.exit != revised.exit))
    score_equal = bool(np.array_equal(legacy.score, revised.score, equal_nan=True))
    entry_code_equal = bool(
        np.array_equal(legacy.entry_signal_code, revised.entry_signal_code)
        and tuple(legacy.entry_signal_ids) == tuple(revised.entry_signal_ids)
    )
    exit_code_equal = bool(
        np.array_equal(legacy.exit_signal_code, revised.exit_signal_code)
        and tuple(legacy.exit_signal_ids) == tuple(revised.exit_signal_ids)
    )
    return {
        "identical": (
            entry_diff == 0
            and exit_diff == 0
            and score_equal
            and entry_code_equal
            and exit_code_equal
        ),
        "entry_diff_cells": entry_diff,
        "exit_diff_cells": exit_diff,
        "score_equal": score_equal,
        "entry_signal_code_equal": entry_code_equal,
        "exit_signal_code_equal": exit_code_equal,
        "legacy_entries": int(legacy.entry.sum()),
        "revised_entries": int(revised.entry.sum()),
        "legacy_exits": int(legacy.exit.sum()),
        "revised_exits": int(revised.exit.sum()),
        "legacy_entry_sha256": array_sha256(legacy.entry),
        "revised_entry_sha256": array_sha256(revised.entry),
        "legacy_exit_sha256": array_sha256(legacy.exit),
        "revised_exit_sha256": array_sha256(revised.exit),
        "legacy_score_sha256": array_sha256(legacy.score),
        "revised_score_sha256": array_sha256(revised.score),
    }


def array_sha256(values: np.ndarray) -> str:
    array = np.ascontiguousarray(values)
    digest = hashlib.sha256(str(array.dtype).encode() + str(array.shape).encode())
    digest.update(array.tobytes())
    return digest.hexdigest()


def total_share_pit(events: pl.DataFrame) -> pl.DataFrame:
    missing = set(SHARE_COLUMNS) - set(events.columns)
    if missing:
        raise ValueError(f"R613-D columns missing: {sorted(missing)}")
    valid = events.select(
        pl.col("symbol").cast(pl.String),
        pl.col("change_date").cast(pl.Date),
        pl.col("notice_date").cast(pl.Date),
        pl.col("listing_date").cast(pl.Date),
        pl.col("total_shares").cast(pl.Float64),
    ).filter(
        pl.col("symbol").is_not_null() & pl.col("change_date").is_not_null()
        & pl.col("notice_date").is_not_null()
        & pl.col("total_shares").is_finite().fill_null(False)
        & (pl.col("total_shares") > 0)
    ).with_columns(
        pl.max_horizontal(
            "change_date", "notice_date", pl.col("listing_date").fill_null(pl.col("change_date"))
        ).alias("pit_date")
    )
    if valid.is_empty():
        return valid
    conflicts = valid.group_by(["symbol", "pit_date", "change_date", "notice_date"]).agg(
        pl.col("total_shares").n_unique().alias("n")
    ).filter(pl.col("n") > 1)
    if conflicts.height:
        raise ValueError("conflicting total_shares for identical PIT keys")
    return (
        valid.sort(["symbol", "pit_date", "change_date", "notice_date"])
        .unique(subset=["symbol", "pit_date"], keep="last", maintain_order=True)
        .with_columns(pl.col("change_date").cum_max().over("symbol").alias("_latest"))
        .filter(pl.col("change_date") == pl.col("_latest"))
        .drop("_latest")
        .sort(["symbol", "pit_date"])
    )


def attach_total_shares(membership: pl.DataFrame, events: pl.DataFrame) -> pl.DataFrame:
    pit = total_share_pit(events)
    left = membership.select(pl.col("symbol").cast(pl.String), pl.col("date").cast(pl.Date)).sort(["symbol", "date"])
    if pit.is_empty():
        return left.with_columns(pl.lit(None, dtype=pl.Float64).alias("total_shares"))
    return left.join_asof(
        pit.select("symbol", "pit_date", "total_shares").sort(["symbol", "pit_date"]),
        left_on="date", right_on="pit_date", by="symbol", strategy="backward",
        allow_exact_matches=False, check_sortedness=False,
    ).drop("pit_date").sort(["date", "symbol"])


def member_share_matrix(market: Any, share_panel: pl.DataFrame) -> np.ndarray:
    dates = [date.fromisoformat(label[:10]) for label in market.timestamp_labels]
    grid = pl.DataFrame({"date": dates}).join(
        pl.DataFrame({"symbol": list(market.symbols)}), how="cross"
    )
    aligned = grid.join(share_panel.select("date", "symbol", "total_shares"), on=["date", "symbol"], how="left", maintain_order="left")
    return aligned["total_shares"].to_numpy().astype(np.float64).reshape(market.shape)


def output_path(path: Path | None) -> Path | None:
    if path is None:
        return None
    resolved = path.resolve()
    if resolved.parent != Path("/tmp").resolve() or path.exists() or path.is_symlink():
        raise ValueError("output must be a new direct /tmp file")
    return resolved


def build_report(root: Path = ROOT) -> dict[str, Any]:
    """Generate the read-only paired signal report; run only after explicit review."""
    root = root.resolve()
    if root != ROOT:
        raise ValueError("expected current repository")
    r630 = verify_r630_dependency(root)
    for folder in (root / "scripts", root / "backend"):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    import research_r802_dynamic_membership as members
    import research_r804c_conditional_impact as fixed
    from preflight_r805_member_prefix import scoped_matrix_cache

    from app.backtest.evidence import runtime_version
    from app.backtest.matrix import build_basic_filter_mask
    from app.backtest.strategy import StrategyBacktestService

    events_path, qa_path = root / R613_EVENTS, root / R613_QA
    qa = json.loads(qa_path.read_bytes())
    if qa.get("status") != "passed":
        raise ValueError("R613-D QA is not passed")
    events_sha = sha256(events_path)
    expected_events_sha = qa.get("inputs", {}).get("share_events", {}).get("sha256")
    if not isinstance(expected_events_sha, str) or expected_events_sha != events_sha:
        raise ValueError("R613-D data hash mismatch")
    events = pl.read_parquet(events_path).select(list(SHARE_COLUMNS))

    original_verify = fixed.design._verify_frozen
    runtime_drift: dict[str, Any] = {}
    def verify_with_runtime_allowance(path: Path, expected: dict[str, Any]) -> str:
        digest, binding = allow_runtime_binding_drift(original_verify, path, expected)
        runtime_drift.update(binding)
        return digest

    # Redirect every matrix cache mutation into R805's disposable temp cache.
    original_check_market = members.check_market
    def check_market_for_corrected_filter(service, cfg, original, market, mask):
        try:
            return original_check_market(service, cfg, original, market, mask)
        except ValueError as exc:
            if str(exc) != "original basic filter drift":
                raise
            # This is the expected correction axis: the shared cap mask now
            # requests raw_close and fail-closes missing shares. Keep all other
            # market-field checks strict by replaying them with cap bounds off.
            strategy = service.strategy_engine.get(cfg.strategy_id)
            basic = service._effective_basic_filter(strategy, cfg.overrides)
            relaxed = legacy_filter(basic)
            with patch.object(StrategyBacktestService, "_effective_basic_filter", return_value=relaxed):
                details = original_check_market(service, cfg, original, market, mask)
            details["basic_filter_drift"] = True
            return details
    with (
        patch.object(fixed.design, "_verify_frozen", new=verify_with_runtime_allowance),
        patch.object(members, "check_market", new=check_market_for_corrected_filter),
        scoped_matrix_cache(),
    ):
            prepared = members.prepare()
            r802_prereg_sha = verify_sidecar(members.PREREG)
            r802_result_sha = verify_sidecar(root / R802_RESULT)
            r802_result = json.loads((root / R802_RESULT).read_bytes())
            if (
                r802_result.get("research_id") != "R802"
                or r802_result.get("preregistration_sha256") != r802_prereg_sha
            ):
                raise ValueError("R802 result does not bind to its frozen preregistration")
            _, service, inputs, matrices, masks, configs, rows = prepared
            if set(matrices) != set(WINDOWS) or set(masks) != set(WINDOWS):
                raise ValueError("R802 does not contain all seven frozen windows")
            if inputs.membership.height != 327_900 or inputs.membership["symbol"].n_unique() != 422:
                raise ValueError("R802 dynamic membership axis changed")
            share_panel = attach_total_shares(inputs.membership.select("symbol", "date"), events)
            runtime = members.c.axis._runtime(root)
            window_reports: dict[str, Any] = {}
            for window in WINDOWS:
                market = matrices[window].market_data
                mask = masks[window]
                cap_fields = np.asarray(market.fields.get("total_shares", np.full(market.shape, np.nan)))
                if np.isfinite(cap_fields).any():
                    raise ValueError("R802 legacy matrix unexpectedly contains finite shares")
                shares = member_share_matrix(market, share_panel)
                corrected_market = matrix_with_total_shares(market, shares)
                strategy_reports = {}
                filter_counts = {}
                for field in FIELDS:
                    row = next(r for r in rows if r["window"] == window and r["variant"] == field and r["cost"] == "2x")
                    cfg = configs[row["run_id"]]
                    strategy = service.strategy_engine.get(cfg.strategy_id)
                    basic = service._effective_basic_filter(strategy, cfg.overrides)
                    if float(basic.get("market_cap_min") or 0.0) != 1e9:
                        raise ValueError(f"unexpected cap floor for {window}/{field}")
                    no_cap = legacy_filter(basic)
                    base_mask = np.asarray(build_basic_filter_mask(market, no_cap), dtype=bool)
                    fixed_mask = np.asarray(build_basic_filter_mask(corrected_market, basic), dtype=bool)
                    filter_counts[field] = {
                        "member_days": int(mask.sum()),
                        "legacy_eligible_member_days": int((base_mask & mask).sum()),
                        "revised_eligible_member_days": int((fixed_mask & mask).sum()),
                        "legacy_filter_sha256": array_sha256(base_mask & mask),
                        "revised_filter_sha256": array_sha256(fixed_mask & mask),
                    }
                    with (
                        members.member_strategy(strategy, market, inputs.membership, mask),
                        patch.object(StrategyBacktestService, "_effective_basic_filter", return_value=no_cap),
                    ):
                        old_signals = members.c.axis.signal_matrix(
                            market, field, cfg.params, runtime, strategy=strategy, overrides=cfg.overrides
                        )
                    with members.member_strategy(strategy, corrected_market, inputs.membership, mask):
                        corrected_signals = members.c.axis.signal_matrix(
                            corrected_market, field, cfg.params, runtime, strategy=strategy, overrides=cfg.overrides
                        )
                    strategy_reports[field] = compare_signals(old_signals, corrected_signals)
                window_reports[window] = {
                    "dates": len(market.timestamp_labels),
                    "symbols": len(market.symbols),
                    "member_days": int(mask.sum()),
                    "filters": filter_counts,
                    "signals": strategy_reports,
                }

    if set(window_reports) != set(WINDOWS):
        raise ValueError("incomplete seven-window report")
    return {
        "research_id": "R806",
        "scope": "R802 dynamic-member legacy-versus-corrected market-cap signal impact",
        "status": "read_only_diagnostic",
        "r630_dependency": r630,
        "r802_preregistration_sha256": r802_prereg_sha,
        "r802_result_sha256": r802_result_sha,
        "runtime_code_binding": runtime_version(),
        "frozen_runtime_binding_comparison": runtime_drift,
        "r613_share_events_sha256": events_sha,
        "windows": window_reports,
        "boundaries": {
            "matcher_called": False, "simulator_called": False, "returns_computed": False,
            "ic_computed": False, "research_ledger_written": False,
            "pit_publication_written": False, "account_or_orders_touched": False,
            "output_scope": "stdout or one new direct /tmp JSON only",
            "matrix_cache_scope": "temporary cache redirection via scoped_matrix_cache",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="optional new direct /tmp JSON only")
    args = parser.parse_args(argv)
    output = output_path(args.output)
    report = build_report()
    encoded = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if output is None:
        print(encoded, end="")
    else:
        with output.open("x", encoding="utf-8") as stream:
            stream.write(encoded)
        print(json.dumps({"output": str(output), "status": report["status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
