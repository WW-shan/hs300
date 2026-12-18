#!/usr/bin/env python3
"""No-return R714/R775 full-axis scores and five-as-of engine signal preflight.

Only reads local historical inputs through 2026-11-05. This is neither an
independent PIT test nor completion of paper migration. Optional JSON is
created exclusively under /tmp; no account, matcher, publisher or provider runs.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

START = date(2022, 5, 5)
END = date(2026, 11, 5)
KEYS = ["symbol", "date"]
CONTROL = "static13_cq"
CANDIDATE = "static13_cq_r769_r768_equal_blend"
PREFIXES = (date(2022, 12, 30), date(2023, 12, 29), date(2024, 12, 31),
            date(2025, 10, 13), END)
PREREGS = ("r714_financial_correction_replay", "r775_r769_r768_blend")
LEG_PREREGS = ("r768_k6_r711_risk_complement", "r769_k7_r711_risk_complement")
FORMULAS = {"uf_cash_quality": "ocf_ni - accrual",
            "uf_ep_roe_pb": "roe_latest / (100 * pb_latest)"}


def _runtime(root: Path) -> dict[str, Any]:
    for directory in (root / "backend", root / "scripts"):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    names = {
        "coverage": "preflight_r802_dynamic_membership",
        "r578": "research_r578_macro_gated_portfolio",
        "r576": "research_r576_macro_conditional_ic",
        "r635": "research_r635_core_extension_portfolio",
        "r652a": "research_r652a_factor_reuse_residual_grid",
        "r657": "research_r657a_k6_cash_quality",
        "r664": "research_r664_factor_reuse",
        "r707": "research_r707_macro_timing",
        "r711": "research_r711_holder_retention",
        "r768": "research_r768_k6_r711_risk_complement",
        "r769": "research_r769_k7_r711_risk_complement",
        "r775": "research_r775_r769_r768_blend",
        "matrix": "app.backtest.matrix", "engine": "app.strategy.engine",
        "backtest": "app.backtest.strategy", "scoring": "app.strategy.scoring",
        "strategy": "app.strategy.research.factor_rank_research",
        "financial": "app.backtest.fundamentals", "dsl": "app.factors.dsl",
    }
    return {key: importlib.import_module(value) for key, value in names.items()}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def array_digest(values: np.ndarray) -> str:
    # Frozen R630 array_digest contract, including dtype, shape and NaN bytes.
    digest = hashlib.sha256(str(values.dtype).encode() + str(values.shape).encode())
    digest.update(np.ascontiguousarray(values).tobytes())
    return digest.hexdigest()


def _labels_digest(values: list[str]) -> str:
    return hashlib.sha256(b"".join(value.encode() + b"\0" for value in values)).hexdigest()


def _tree_binding(root: Path, paths: list[Path]) -> dict:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(bytes.fromhex(_sha(path)))
    return {"files": len(paths), "sha256": digest.hexdigest(),
            "algorithm": "sha256(relative_path+NUL+sha256(file)_bytes), sorted paths"}


def _difference(left: np.ndarray, right: np.ndarray) -> dict:
    if left.shape != right.shape:
        return {"same_shape": False, "left_shape": list(left.shape),
                "right_shape": list(right.shape), "equivalent": False}
    finite = np.isfinite(left) & np.isfinite(right)
    masks = int(np.count_nonzero(np.isfinite(left) != np.isfinite(right)))
    nulls = int(np.count_nonzero(np.isnan(left) != np.isnan(right)))
    infinities = int(np.count_nonzero(np.isinf(left)) + np.count_nonzero(np.isinf(right)))
    delta = np.abs(left[finite].astype(float) - right[finite].astype(float))
    maximum = float(delta.max()) if delta.size else 0.0
    return {"same_shape": True, "finite_mask_differences": masks,
            "nan_mask_differences": nulls, "infinite_values": infinities,
            "max_abs_difference": maximum,
            "exact": bool(np.array_equal(left, right, equal_nan=True)),
            "equivalent": masks == nulls == infinities == 0 and maximum <= 1e-9}


def materialize_scores(raw: pl.DataFrame, gate: pl.DataFrame,
                       runtime: dict) -> pl.DataFrame:
    """Orchestrate original pure leaves; never call historical panel loaders."""
    if any("forward_return" in name for name in raw.columns):
        raise ValueError("forward-return labels are forbidden")
    r635, r657 = runtime["r635"], runtime["r657"]
    factors = sorted(runtime["r578"].FACTOR_DIRECTIONS)
    ranks = [f"_r635_core_rank_{factor}" for factor in factors]
    frame = raw.sort(["date", "symbol"]).with_columns(*[
        r635._directional_percentile_expr(factor, direction).cast(pl.Float64).alias(
            f"_r635_core_rank_{factor}")
        for factor, direction in runtime["r578"].FACTOR_DIRECTIONS.items()])
    frame = frame.with_columns(
        (pl.mean_horizontal([pl.col(name) for name in ranks]) * 100).alias("core_score"),
        r635._directional_percentile_expr("uf_ep_roe_pb", "high").cast(pl.Float64)
        .alias("_r657_rank_ep_raw"),
        r635._directional_percentile_expr("uf_cash_quality", "high").cast(pl.Float64)
        .alias("_r657_rank_cash_quality_raw"),
    ).join(gate, on="date", how="left", validate="m:1", maintain_order="left")
    if frame["_n_active"].null_count():
        raise ValueError("macro gate date gap")
    terms = [pl.when(pl.col("_fallback") | (pl.col(f"_active_{factor}") == 1))
             .then(pl.col(rank)) for factor, rank in zip(factors, ranks, strict=True)]
    frame = frame.with_columns(
        pl.sum_horizontal([term.fill_null(0.0) for term in terms]).alias("_core_numerator"),
        pl.sum_horizontal([term.is_not_null().cast(pl.Float64) for term in terms])
        .alias("_core_denominator"))
    frame, _ = r657.materialize_cash_quality_scores(frame)
    # R708/R714 static fallback turns EP off but retains CQ residuals.
    static = frame.with_columns(
        pl.sum_horizontal([pl.col(rank) for rank in ranks]).alias("_core_numerator"),
        pl.sum_horizontal([pl.col(rank).is_not_null().cast(pl.Float64) for rank in ranks])
        .alias("_core_denominator"), pl.lit(True).alias("_fallback"),
        pl.lit(0).alias("_n_active"))
    numerator, denominator = runtime["r664"]._base_terms_expr()
    static = static.with_columns(runtime["r664"]._composite_score_expr(
        numerator=numerator, denominator=denominator).alias(CONTROL))
    frame = frame.join(static.select(*KEYS, CONTROL), on=KEYS, validate="1:1",
                       maintain_order="left")
    frame, _ = runtime["r768"].combine_k6_r711(frame)
    frame, _ = runtime["r769"].combine_k7_r711(frame)
    frame, _ = runtime["r775"].blend_scores(frame)
    return frame.sort(["date", "symbol"])


def _raw_inputs(prices: pl.DataFrame, factors: pl.DataFrame, snapshot: pl.DataFrame,
                holders: pl.DataFrame, root: Path, runtime: dict) -> pl.DataFrame:
    panel = runtime["financial"].attach_fundamental_factors(
        prices, snapshot, ["roe_latest", "pb_latest", "ocf_ni", "accrual"])
    for name, expected in FORMULAS.items():
        path = root / f"data/user_data/custom_factors/{name}.json"
        formula = json.loads(path.read_text())["formula"]
        if formula != expected:
            raise ValueError(f"frozen formula changed: {name}")
        compiled = runtime["dsl"].compile_formula_cached(formula)
        if not compiled.ok or compiled.frame_transform is None:
            raise ValueError(f"cannot compile frozen formula: {name}")
        transformed = compiled.frame_transform(panel)
        panel = panel.with_columns(transformed[runtime["dsl"].FACTOR_COLUMN].alias(name))
    # R768/R769 request all original panel dates, including prepared warmup.
    # R714's own candidate raw signal helper has a different START-scoped axis.
    days = panel["date"].unique().sort().to_list()
    holder, _ = runtime["r711"]._holder_panel(days, sorted(panel["symbol"].unique()), holders)
    return panel.join(factors, on=KEYS, how="left", validate="1:1").join(
        holder, on=KEYS, how="left", validate="1:1").sort(["date", "symbol"])


def signal_matrix(market: Any, field: str, params: dict, runtime: dict,
                  *, strategy: Any, overrides: dict) -> Any:
    service, scoring = runtime["backtest"].StrategyBacktestService, runtime["scoring"]
    params = service._normalize_params(
        {**params, "scoring": {field: 1.0}, "directions": {field: "high"}}, strategy)
    return runtime["matrix"].MatrixStrategyPipeline().run(
        strategy.matrix_strategy, market, params,
        runtime["matrix"].MatrixPipelineConfig(
            basic_filter=service._effective_basic_filter(strategy, overrides),
            scoring=scoring.effective_scoring(strategy.meta.get("scoring"), overrides),
            scoring_directions=scoring.effective_scoring_directions(overrides),
            order_by=strategy.meta.get("order_by"),
            descending=bool(strategy.meta.get("descending", True)),
            neutralize=scoring.effective_neutralize(strategy.meta, overrides),
            industry_by_symbol=params["industry_by_symbol"],
            max_industry_positions=params["max_industry_positions"]))


def _signal_market_fields(runtime: dict, strategy: Any, params: dict,
                          overrides: dict, score_fields: set[str]) -> set[str]:
    # Use the same fields as StrategyEngine.run, including its basic filter.
    required = runtime["engine"].StrategyEngine._matrix_field_columns(
        strategy, overrides, params)
    return set(required) | set(score_fields)


def frozen_bindings(prices: pl.DataFrame, scores: pl.DataFrame, symbols: list[str],
                    frozen: dict, runtime: dict,
                    fields: tuple[str, ...] = (CONTROL, CANDIDATE)) -> dict:
    report = {}
    for window, expected in frozen["windows"].items():
        panel = prices.filter(pl.col("date").is_between(
            date.fromisoformat(expected["start"]), date.fromisoformat(expected["end"])))
        panel = panel.join(scores.select(*KEYS, *fields), on=KEYS, how="left",
                           validate="1:1")
        market = runtime["matrix"].build_market_data_matrix(
            panel, field_columns=set(fields))
        actual = {"symbols": len(market.symbols), "dates": market.shape[0],
                  "rows": int(np.prod(market.shape)),
                  "start": market.timestamp_labels[0][:10],
                  "end": market.timestamp_labels[-1][:10],
                  "symbols_sha256": _labels_digest(list(market.symbols)),
                  "dates_sha256": _labels_digest(list(market.timestamp_labels)),
                  "close_sha256": array_digest(market.close)}
        score_hashes = {field: array_digest(market.fields[field])
                        for field in fields}
        report[window] = {"market": actual, "market_matches_frozen": actual == expected,
                          "fixed_axis_matches": list(market.symbols) == symbols,
                          "score_sha256": score_hashes,
                          "scores_match_frozen": {field: digest == frozen["score_binding"][window][field]
                                                  for field, digest in score_hashes.items()}}
    return report


def build_report(root: Path) -> dict:
    root = root.resolve()
    runtime = _runtime(root)
    data, cap = root / "data", runtime["coverage"]
    from app.data_quality.kline_partitions import NON_TRADING_DAY_PARTITIONS

    fixed_path = data / "factor_research/research/r630_fixed_current_universe_evaluation_result.json"
    symbols = json.loads(fixed_path.read_text())["metrics"]["universe"]["selected_symbols"]
    if len(symbols) != 283 or sorted(set(symbols)) != symbols:
        raise ValueError("expected original sorted 283-symbol axis")
    price_paths = sorted(path for path in (data / "kline_daily_enriched").glob("date=*/part.parquet")
                         if date(2019, 1, 1) <= date.fromisoformat(path.parent.name[5:]) <= END)
    prices = cap._scan(price_paths,
                       (*cap.PRICE_FIELDS, *cap.DEPENDENCIES), symbols).filter(
        (pl.col("date") >= date(2019, 1, 1)) &
        ~pl.col("date").is_in([item.date for item in NON_TRADING_DAY_PARTITIONS]))
    prices = prices.with_columns(pl.coalesce("raw_close", "close").alias("raw_close"))
    factors = runtime["r578"]._load_factor_frame(root).filter(
        pl.col("symbol").is_in(symbols) & (pl.col("date") <= END))
    snapshot = runtime["financial"].load_fundamental_snapshot(data)
    if snapshot is None:
        raise ValueError("missing local financial snapshot")
    holders = cap._holder_source(data / "research/r87_sina_holder_full", symbols)
    if holders.is_empty():
        raise ValueError("missing original R711 holder source")
    macro = runtime["r578"]._load_macro_frame(root).filter(pl.col("date") <= END)
    pairs = runtime["r578"].load_confirmed_pairs(root)
    states = macro.select("date")
    thresholds = {}
    for field in sorted({pair["macro_id"] for pair in pairs}):
        state = runtime["r576"].state_frame(macro, field, start=START,
                                                train_end=date(2024, 12, 31))
        thresholds[field] = state["_threshold"][0]
        states = states.join(state.select("date", pl.col("_high").alias(f"_state_{field}")),
                             on="date", how="left", validate="1:1")
    gate = runtime["r707"].build_gate_frame(states, pairs, sorted(runtime["r578"].FACTOR_DIRECTIONS))
    raw = _raw_inputs(prices, factors, snapshot, holders, root, runtime)
    scored = materialize_scores(raw, gate, runtime)
    preregs = {name: json.loads((data / f"factor_research/research/{name}_preregistration.json")
                               .read_text()) for name in (*PREREGS, *LEG_PREREGS)}
    binding = preregs[PREREGS[1]]["parameters"]["prepared_matrix_binding"]
    bindings = frozen_bindings(prices, scored, symbols, binding, runtime)
    legs = {key: frozen_bindings(prices, scored, symbols,
                preregs[name]["parameters"]["prepared_matrix_binding"], runtime,
                (runtime[key].CANDIDATE,))
            for key, name in zip(("r768", "r769"), LEG_PREREGS, strict=True)}
    control_matches = all(
        bindings[w]["score_sha256"][CONTROL] == preregs[PREREGS[0]]["parameters"]
        ["prepared_matrix_binding"]["score_binding"][w][CONTROL] for w in bindings)
    manifest_path = data / "backtest_runs/1bbb7fad1b.json"
    manifest = json.loads(manifest_path.read_text())
    params, overrides = manifest["config"]["params"], manifest["config"]["overrides"]
    expected_params = {"entry_score": 70.0, "exit_score": 40.0, "top_rank": 20,
                       "max_industry_positions": 3}
    if any(params.get(key) != value for key, value in expected_params.items()):
        raise ValueError("frozen signal configuration drift")
    engine = runtime["engine"].StrategyEngine([root / "backend/app/strategy/research"])
    strategy = engine.get("factor_rank_research")
    evaluation = prices.filter(pl.col("date").is_between(START, END)).join(
        scored.select(*KEYS, CONTROL, CANDIDATE), on=KEYS, validate="1:1")
    market = runtime["matrix"].build_market_data_matrix(
        evaluation, field_columns=_signal_market_fields(
            runtime, strategy, params, overrides, {CONTROL, CANDIDATE}))
    batch = {field: signal_matrix(market, field, params, runtime,
                                  strategy=strategy, overrides=overrides)
             for field in (CONTROL, CANDIDATE)}
    stages = [*runtime["r578"].FACTOR_DIRECTIONS, "uf_ep_roe_pb", "uf_cash_quality",
              "raw", "core_score", "_r657_rank_ep_raw", "_r657_rank_cash_quality_raw",
              "_r657_rank_cash_quality_residual", *runtime["r657"].SCORE_FIELDS.values(),
              runtime["r768"].CANDIDATE, runtime["r769"].CANDIDATE, CONTROL, CANDIDATE]
    prefixes = []
    for day in PREFIXES:
        pprices = prices.filter(pl.col("date") <= day)
        praw = _raw_inputs(pprices, factors.filter(pl.col("date") <= day), snapshot,
                           holders.filter(pl.col("announce_date") < day), root, runtime)
        prefix = materialize_scores(praw, gate.filter(pl.col("date") <= day), runtime)
        expected = scored.filter(pl.col("date") <= day)
        same_axis = prefix.select(KEYS).equals(expected.select(KEYS))
        diffs = {name: _difference(expected[name].to_numpy(), prefix[name].to_numpy())
                 for name in stages}
        history = pprices.filter(pl.col("date") >= START).join(
            prefix.select(*KEYS, CONTROL, CANDIDATE), on=KEYS, validate="1:1")
        time_id = [label[:10] for label in market.timestamp_labels].index(str(day))
        signals = {}
        for field, full in batch.items():
            prm = {**params, "scoring": {field: 1.0}, "directions": {field: "high"}}
            context = runtime["engine"].StrategyDataContext(
                asset_type="stock", timeframe="1d", as_of=day, history=history,
                current=history.filter(pl.col("date") == day))
            result = engine.run("factor_rank_research", context, params=prm, overrides=overrides)
            entry = {market.symbols[i] for i in np.flatnonzero(full.entry[time_id])}
            exit_ = {market.symbols[i] for i in np.flatnonzero(full.exit[time_id])}
            scores_equal = all(result.scores.get(symbol) == float(full.score[time_id, i])
                               for i, symbol in enumerate(market.symbols) if symbol in entry)
            engine_entries = {hit["symbol"] for hit in result.entry_signal_hits}
            engine_exits = {hit["symbol"] for hit in result.exit_signal_hits}
            ordered = sorted(np.flatnonzero(full.entry[time_id]),
                             key=lambda i: -float(full.score[time_id, i]))
            candidate_order = [market.symbols[i] for i in ordered]
            signal_ids_equal = all(
                hit["signals"] == [full.entry_signal_ids[int(full.entry_signal_code[time_id,
                    market.symbols.index(hit["symbol"])])]] for hit in result.entry_signal_hits
            ) and all(
                hit["signals"] == [full.exit_signal_ids[int(full.exit_signal_code[time_id,
                    market.symbols.index(hit["symbol"])])]] for hit in result.exit_signal_hits)
            signals[field] = {"entry_equal": entry == engine_entries,
                              "exit_equal": exit_ == engine_exits,
                              "ranked_candidates_equal": candidate_order == [row["symbol"] for row in result.rows],
                              "selected_scores_exact": scores_equal,
                              "signal_ids_equal": signal_ids_equal,
                              "batch_ranked_candidates": candidate_order,
                              "engine_ranked_candidates": [row["symbol"] for row in result.rows],
                              "entry_only_batch": sorted(entry - engine_entries),
                              "entry_only_engine": sorted(engine_entries - entry),
                              "entry_count": len(entry), "exit_count": len(exit_)}
        prefixes.append({"as_of": str(day), "same_full_prefix_axis": same_axis,
                         "stage_differences": diffs, "signals": signals})
    passed = control_matches and all(row["market_matches_frozen"] and row["fixed_axis_matches"]
        and all(row["scores_match_frozen"].values()) for row in bindings.values()) and all(
            all(all(item["scores_match_frozen"].values()) for item in leg.values())
            for leg in legs.values()) and all(
            row["same_full_prefix_axis"] and all(v["equivalent"] for v in row["stage_differences"].values())
            and all(all(value for key, value in checks.items() if key.endswith(("equal", "exact")))
                    for checks in row["signals"].values()) for row in prefixes)
    source_paths = [fixed_path, manifest_path,
        *[data / f"factor_research/research/{name}_preregistration.json"
          for name in (*PREREGS, *LEG_PREREGS)],
        *[root / f"data/user_data/custom_factors/{name}.json" for name in FORMULAS],
        *[data / f"financials/{name}/part.parquet"
          for name in ("metrics", "income", "balance_sheet", "cash_flow")]]
    ext_paths = sorted((data / cap.EXT_PATH.removeprefix("data/")).glob("date=*/part.parquet"))
    holder_paths = sorted(data / f"research/r87_sina_holder_full/{symbol}.parquet" for symbol in symbols)
    pair_paths = [runtime["r578"].R577A_RESULT]
    return {"research_type": "statistical_screen", "scope": "original283_full_axis_no_returns",
            "comparison_scope": "full-axis score reconstruction and five-as-of StrategyEngine signal equivalence",
            "cutoff": str(END), "passed": passed, "code_equivalence_pass": passed,
            "historical_pit_pass": False, "paper_migration_complete": False,
            "macro_availability": {"r714_control": "macro_disabled_static13",
                "r775_candidate": "original_full_training_median_reconstruction",
                "calibration_start": str(START), "calibration_end": "2024-12-31",
                "prefix_scope": "same-input code equivalence; early training is not strict PIT",
                "source_path": "R768/R769 -> R715._base_frame -> R654._build_injection_panel"
                    " -> R576.state_frame; R707.trailing_t1_states was not the frozen definition"},
            "raw_rows": raw.height, "signal_dates": market.shape[0],
            "r714_control_matches_frozen": control_matches, "frozen_bindings": bindings,
            "leg_frozen_bindings": legs,
            "signal_comparison_coverage": {"batch_signal_dates": market.shape[0],
                "actual_engine_as_of_dates": len(PREFIXES), "all_dates_engine_checked": False,
                "raw_and_scored_prefixes_rebuilt": True,
                "macro_thresholds_recalibrated_for_prefix": False},
            "effective_basic_filter": runtime["backtest"].StrategyBacktestService
                ._effective_basic_filter(strategy, overrides),
            "original_config_basic_filter_override": overrides.get("basic_filter"),
            "prefix_checks": prefixes, "macro_training_thresholds": thresholds,
            "limitations": ["Macro thresholds are the original fixed full-training medians;"
                " training prefixes reuse that calibration and do not establish strict historical PIT.",
                "Financial, holder, industry and ext snapshots retain their published reconstruction limitations.",
                "No membership-day intersection restriction; no IC, returns, matcher, accounts or orders.",
                "Offline StrategyEngine comparison does not test paper binding, target conversion or execution."],
            "input_sha256": {str(path.relative_to(root)): _sha(path)
                             for path in [*source_paths, *pair_paths]},
            "input_tree_bindings": {"prices": _tree_binding(root, price_paths),
                "core_and_macro_ext": _tree_binding(root, ext_paths),
                "original283_holders": _tree_binding(root, holder_paths)},
            "source_sha256": {str(Path(m.__file__).resolve().relative_to(root)): _sha(Path(m.__file__))
                              for m in runtime.values()} | {
                str(Path(__file__).resolve().relative_to(root)): _sha(Path(__file__))}}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.output and (args.output.parent.resolve() != Path("/tmp").resolve()
                        or args.output.exists() or args.output.is_symlink()):
        raise ValueError("output must be a new direct /tmp file")
    report = build_report(Path(__file__).resolve().parents[1])
    encoded = json.dumps(report, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(encoded)
    print(json.dumps({key: report[key] for key in ("scope", "passed", "code_equivalence_pass",
                                                 "historical_pit_pass", "paper_migration_complete")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
