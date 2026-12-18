#!/usr/bin/env python3
"""Read-only R714 control shadow signals at R802's fixed historical cut points.

Reuses R802's score reconstruction and StrategyEngine comparisons. It reports
ordered candidates and signal reasons for both membership conventions; it does
not model fills, portfolio state, returns, or information coefficients.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
R802_SCRIPT = ROOT / "scripts/preflight_r802_signal_equivalence.py"
CONTROL = "static13_cq"


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load_r802():
    scripts = str(ROOT / "scripts")
    backend = str(ROOT / "backend")
    for directory in (scripts, backend):
        if directory not in sys.path:
            sys.path.insert(0, directory)
    spec = importlib.util.spec_from_file_location("preflight_r802_signal_equivalence", R802_SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load existing R802 signal preflight")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def observation_from_result(result: Any, *, next_open_session: str | None) -> dict[str, Any]:
    """Serialize real StrategyResult output without adding portfolio assumptions."""
    for group in (result.entry_signal_hits, result.exit_signal_hits, result.rows):
        if len({r["symbol"] for r in group}) != len(group):
            raise ValueError("duplicate symbol in strategy result")
    entries = {hit["symbol"]: hit.get("signals", []) for hit in result.entry_signal_hits}
    candidates = []
    for rank, row in enumerate(result.rows, start=1):
        symbol = str(row["symbol"])
        score = row.get("score")
        if result.strategy_id == "factor_rank_research" and (
            score is None
            or not math.isfinite(score)
            or (candidates and score > candidates[-1]["score"])
        ):
            raise ValueError("invalid control score or rank")
        candidates.append(
            {
                "rank": rank,
                "symbol": symbol,
                "score": float(score) if score is not None else None,
                "entry_reasons": entries.get(symbol, []),
            }
        )
    exits = [
        {"symbol": str(hit["symbol"]), "reasons": list(hit.get("signals", []))}
        for hit in result.exit_signal_hits
    ]
    intents = [
        {
            "symbol": row["symbol"],
            "side": "buy",
            "order_type": "next_open",
            "target_session": next_open_session,
            "reasons": row["entry_reasons"],
            "quantity": None,
            "account_bound": False,
            "conditional": True,
            "preconditions_unchecked": ["not_already_held", "cash", "position_slots"],
        }
        for row in candidates
        if row["entry_reasons"]
    ]
    intents.extend(
        {
            "symbol": item["symbol"],
            "side": "sell",
            "order_type": "next_open",
            "target_session": next_open_session,
            "reasons": item["reasons"],
            "quantity": None,
            "account_bound": False,
            "conditional": True,
            "preconditions_unchecked": ["position_exists", "T_plus_1_sellable_quantity"],
        }
        for item in exits
    )
    return {
        "as_of": result.as_of.isoformat(),
        "strategy_id": result.strategy_id,
        "ordered_candidates": candidates,
        "exit_reasons": exits,
        "next_open_intents": intents,
        "not_orderable": True,
        "source": {"buy": "ranked rows with entry hits", "sell": "all exit hits"},
        "execution_unchecked": ["quote", "suspension", "price_limits", "lot_size", "fees"],
        "intent_status": "conditional_signal_only_pending_no_portfolio_state",
    }


def capture_r802_control_runs(root: Path = ROOT) -> tuple[dict, list[dict]]:
    """Run the frozen R802 preflight while capturing its genuine R714 engine results."""
    r802 = _load_r802()
    runtime = r802._runtime(root.resolve())
    engine_module = runtime["engine"]
    original_runtime = r802._runtime
    original_signal_matrix = r802.signal_matrix
    captured: list[dict] = []
    market_dates: list[str] = []

    def capture_signal_matrix(market, field, *args, **kwargs):
        result = original_signal_matrix(market, field, *args, **kwargs)
        if field == CONTROL:
            market_dates[:] = [label[:10] for label in market.timestamp_labels]
        return result

    class ControlEngine(engine_module.StrategyEngine):
        def run(self, strategy_id, context, *args, **kwargs):
            result = super().run(strategy_id, context, *args, **kwargs)
            scoring = (kwargs.get("params") or {}).get("scoring", {})
            if strategy_id == "factor_rank_research" and CONTROL in scoring:
                as_of = context.as_of.isoformat()
                next_session = next((day for day in market_dates if day > as_of), None)
                captured.append(observation_from_result(result, next_open_session=next_session))
            return result

    # Only replace the engine in this private preflight instance, never the application class.
    runtime["engine"] = SimpleNamespace(
        StrategyEngine=ControlEngine,
        StrategyDataContext=engine_module.StrategyDataContext,
        __file__=engine_module.__file__,
    )
    r802._runtime = lambda _: runtime
    r802.signal_matrix = capture_signal_matrix
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from preflight_r805_member_prefix import scoped_matrix_cache

    try:
        with scoped_matrix_cache(root.resolve() / "data/.backtest_matrix_cache"):
            base = r802.build_report(root.resolve())
    finally:
        r802._runtime = original_runtime
        r802.signal_matrix = original_signal_matrix

    expected_dates = [day.isoformat() for day in r802.PREFIXES]
    captured.sort(key=lambda row: row["as_of"])
    if [row["as_of"] for row in captured] != expected_dates:
        raise ValueError("R802 control engine did not return every fixed as-of observation")
    return base, captured


def check_batch(result, batch, symbols, i):
    """Check all hits, including removals without a quote or a candidate row."""
    import numpy as np

    for side in ("entry", "exit"):
        codes = getattr(batch, side + "_signal_code", None)
        ids = getattr(batch, side + "_signal_ids", None)
        expected = {
            symbols[j]: [ids[int(codes[i, j])]] for j in np.flatnonzero(getattr(batch, side)[i])
        }
        hits = getattr(result, side + "_signal_hits")
        if (
            len(hits) != len(expected)
            or {hit["symbol"]: hit["signals"] for hit in hits} != expected
        ):
            raise ValueError(f"{side} signal drift at {result.as_of}")
    ranked = sorted(np.flatnonzero(batch.entry[i]), key=lambda j: -float(batch.score[i, j]))
    if [(r["symbol"], r["score"]) for r in result.rows] != [
        (symbols[j], float(batch.score[i, j])) for j in ranked
    ]:
        raise ValueError(f"candidate order or score drift at {result.as_of}")


def dynamic_observations():
    """Recheck the frozen dynamic full-window matrix every day. Retain samples at cut points and removals."""
    from datetime import date

    import numpy as np
    import polars as pl
    import research_r802_dynamic_membership as members

    from preflight_r805_member_prefix import prepare_scoped

    axis = members.c.axis
    with prepare_scoped(members) as (prepared, digest):
        _, service, inputs, matrices, masks, configs, rows = prepared
        cfg = next(
            configs[r["run_id"]]
            for r in rows
            if r["window"] == "full" and r["cost"] == "2x" and r["variant"] == CONTROL
        )
        market, mask = matrices["full"].market_data, masks["full"]
        dates = [day[:10] for day in market.timestamp_labels]
        indices = {dates.index(str(d)) for d in axis.PREFIXES}
        indices.update(np.flatnonzero((mask[:-1] & ~mask[1:]).any(axis=1)) + 1)
        runtime = axis._runtime(ROOT)
        engine = service.strategy_engine
        strategy = engine.get(cfg.strategy_id)
        observations = []
        with members.member_strategy(strategy, market, inputs.membership, mask):
            batch = axis.signal_matrix(
                market, CONTROL, cfg.params, runtime, strategy=strategy, overrides=cfg.overrides
            )
            for i in range(len(dates)):
                day = date.fromisoformat(dates[i])
                ctx = runtime["engine"].StrategyDataContext(
                    asset_type="stock",
                    timeframe="1d",
                    as_of=day,
                    current=inputs.prices.filter(pl.col("date") == day).select("date", "symbol"),
                    market=runtime["matrix"].slice_market_data_matrix(market, 0, int(i) + 1),
                )
                result = engine.run(
                    cfg.strategy_id, ctx, params=cfg.params, overrides=cfg.overrides
                )
                check_batch(result, batch, market.symbols, i)
                if i not in indices:
                    continue
                row = observation_from_result(
                    result, next_open_session=dates[i + 1] if i + 1 < len(dates) else None
                )
                removed = mask[i - 1] & ~mask[i] if i else np.zeros_like(mask[i])
                row["removals"] = int(removed.sum())
                row["removals_without_close"] = int(
                    (removed & ~np.isfinite(market.close[i])).sum()
                )
                observations.append(row)
    return {
        "preregistration_sha256": digest,
        "engine_days_checked": len(dates),
        "observations": observations,
        "reproducible_summary_sha256": _canonical_sha256(observations),
    }


def build_report(root: Path = ROOT) -> dict[str, Any]:
    root = root.resolve()
    if root != ROOT:
        raise ValueError("fixed and dynamic inputs must use the same repository")
    r802_report, observations = capture_r802_control_runs(root)
    if (
        r802_report["passed"] is not True
        or r802_report["code_equivalence_pass"] is not True
        or r802_report["r714_control_matches_frozen"] is not True
        or r802_report["historical_pit_pass"] is not False
        or r802_report["paper_migration_complete"] is not False
        or r802_report["cutoff"] != "2026-11-05"
        or len(observations) != 5
    ):
        raise ValueError("R802 source did not pass under the expected scope")
    dynamic = dynamic_observations()
    stable = {
        "dynamic_member_signals": dynamic,
        "research_id": "R805",
        "scope": "R714_control_fixed_and_dynamic_shadow_signals",
        "status": "read_only_shadow_preflight",
        "control_score": CONTROL,
        "cutoff": r802_report["cutoff"],
        "fixed_as_of_dates": [row["as_of"] for row in observations],
        "observations": observations,
        "source_preflight": {
            "R802_passed": r802_report["passed"],
            "R802_code_equivalence_pass": r802_report["code_equivalence_pass"],
            "historical_PIT_pass": r802_report["historical_pit_pass"],
            "paper_migration_complete": r802_report["paper_migration_complete"],
            "input_sha256": r802_report["input_sha256"],
            "source_sha256": r802_report["source_sha256"],
            "input_tree_bindings": r802_report["input_tree_bindings"],
            "r805_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
        "reproducible_summary_sha256": _canonical_sha256(observations),
        "forward_or_portfolio_returns_computed": False,
        "ic_computed": False,
        "matcher_or_fill_simulation_run": False,
        "account_connected": False,
        "binding_created": False,
        "orders_created": False,
        "scheduled": False,
        "limitations": [
            "Candidate order and exit reasons are StrategyEngine outputs from R802's frozen R714 control; next-open intents contain no quantity or portfolio state.",
            "R802's historical membership, financial, holder, and macro timing limitations remain; historical PIT is not established.",
            "The final cutoff has no subsequent price row in the fixed R802 input window, so its next-open target session is unresolved.",
        ],
    }
    return stable


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="optional new direct /tmp JSON only")
    args = parser.parse_args(argv)
    output = args.output.resolve() if args.output else None
    if output is not None and (
        output.parent != Path("/tmp").resolve() or output.exists() or args.output.is_symlink()
    ):
        raise ValueError("output must be a new direct /tmp file")
    report = build_report()
    encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if output is not None:
        with output.open("x", encoding="utf-8") as handle:
            handle.write(encoded)
    print(
        json.dumps(
            {
                "scope": report["scope"],
                "dynamic_sha256": report["dynamic_member_signals"]["reproducible_summary_sha256"],
                "fixed_as_of_dates": report["fixed_as_of_dates"],
                "reproducible_summary_sha256": report["reproducible_summary_sha256"],
                "returns_computed": report["forward_or_portfolio_returns_computed"],
                "ic_computed": report["ic_computed"],
                "orders_created": report["orders_created"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
