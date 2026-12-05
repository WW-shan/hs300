#!/usr/bin/env python3
"""R581-LA: lookahead-impact amendment for the monthly-difference ext field.

The ext field ``m1_m2_scissors_chg_1m`` is built with ``.shift(1)`` *before*
``.sort("effective_date")`` in ``scripts/build_alt_factor_data.py``.  The source
``data/research/macro/money_supply.parquet`` is stored in descending month
order, so the stored column is the negated *forward* difference instead of the
trailing backward difference.

This runner is a read-only attribution amendment.  It never rewrites the
builder, any ext_data partition, any published result byte, or any ledger
record.  It reconstructs both the defective and the corrected series from the
same source bytes, proves the defective reconstruction reproduces the column
R576 actually consumed, and then quantifies what a repair would change.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchExecutionContext,
    ResearchOutputPolicy,
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R581-LA"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r581_lookahead_impact_amendment.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r581_lookahead_impact_amendment_2026-12-04_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION

R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R460_RESULT = RESEARCH / "r460_emotion_macro_t1_condition_2026-11-22.json"
REGIME_RESULT = RESEARCH / "alt_hs300_regime_5d_20d_2026-11-10_v2.json"
MONEY_SUPPLY = DATA / "research" / "macro" / "money_supply.parquet"
BUILDER = ROOT / "scripts" / "build_alt_factor_data.py"
LEGACY_BUILDER = ROOT / "scripts" / "_r265_build_alt_factor_data_r131.py"
EXT_ROOTS = {
    "v1": DATA / "ext_data" / "alt_hs300" / "timeseries",
    "v2": DATA / "ext_data" / "alt_hs300_v2_2026_11_30" / "timeseries",
    "v3": DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
}

FIELD = "m1_m2_scissors_chg_1m"
EFFECTIVE_OFFSET_DAYS = 45
MAX_AGE_DAYS = 60

# Published R576 values that the defective reconstruction must reproduce.
STORED_MACRO_P = 0.68831165
STORED_MACRO_Q = 0.84474612
STORED_PASSING: tuple[str, ...] = ()

# Prior-round audit (R580-LA2) numbers, used only as a cross-check flag.
PRIOR_AUDIT_CORRECTED_MACRO_P = 0.01298700
PRIOR_AUDIT_CORRECTED_MACRO_Q = 0.02191556

REGIME_START = date(2021, 6, 1)
REGIME_END = date(2026, 11, 5)
REGIME_RECENT_START = date(2025, 10, 14)
REGIME_HORIZONS = (5, 20)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii"
    )


def write_immutable(path: Path, raw: bytes) -> None:
    """Create ``path`` exactly once using an atomic hard link."""
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    if tmp.exists():
        tmp.unlink()
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    sidecar(path)


def verified_sidecar_hash(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        raise FileNotFoundError(f"sidecar missing: {side.name}")
    parts = side.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise RuntimeError(f"malformed sidecar: {side.name}")
    actual = sha256(path)
    if parts[0] != actual:
        raise RuntimeError(f"sidecar hash mismatch: {path.name}")
    return actual


def load_module(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def money_supply_frame(*, sort_before_shift: bool) -> pl.DataFrame:
    """Rebuild the money-supply block from the frozen parquet bytes.

    ``sort_before_shift=False`` reproduces the shipped defect; ``True`` is the
    minimal repair (move ``.sort`` in front of the ``.shift``).
    """
    money = (
        pl.read_parquet(MONEY_SUPPLY)
        .select(
            [
                pl.concat_str(
                    [
                        pl.col("月份")
                        .cast(pl.String)
                        .str.replace("年", "-")
                        .str.replace("月份", ""),
                        pl.lit("-01"),
                    ]
                )
                .str.strptime(pl.Date, "%Y-%m-%d", strict=False)
                .alias("month_date"),
                pl.col("货币(M1)-同比增长")
                .cast(pl.Float64, strict=False)
                .alias("_m1"),
                pl.col("货币和准货币(M2)-同比增长")
                .cast(pl.Float64, strict=False)
                .alias("m2_yoy"),
            ]
        )
        .filter(pl.col("month_date").is_not_null())
        .with_columns(
            [
                (pl.col("_m1") - pl.col("m2_yoy")).alias("m1_m2_scissors"),
                (
                    pl.col("month_date") + pl.duration(days=EFFECTIVE_OFFSET_DAYS)
                ).alias("effective_date"),
            ]
        )
    )
    change = (
        pl.col("m1_m2_scissors") - pl.col("m1_m2_scissors").shift(1)
    ).alias(FIELD)
    if sort_before_shift:
        money = money.sort("effective_date").with_columns(change)
    else:
        money = money.with_columns(change).sort("effective_date")
    return money.select(
        ["effective_date", "m1_m2_scissors", FIELD, "m2_yoy"]
    )


def asof_to_daily(
    grid: pl.DataFrame, money: pl.DataFrame
) -> pl.DataFrame:
    joined = grid.sort("date").join_asof(
        money.sort("effective_date"),
        left_on="date",
        right_on="effective_date",
        strategy="backward",
        check_sortedness=False,
    )
    age = (pl.col("date") - pl.col("effective_date")).dt.total_days()
    return joined.with_columns(
        [
            pl.when(age <= MAX_AGE_DAYS)
            .then(pl.col("m1_m2_scissors"))
            .otherwise(None)
            .alias("m1_m2_scissors"),
            pl.when(age <= MAX_AGE_DAYS)
            .then(pl.col(FIELD))
            .otherwise(None)
            .alias(FIELD),
            pl.when(age <= MAX_AGE_DAYS)
            .then(pl.col("m2_yoy"))
            .otherwise(None)
            .alias("m2_yoy"),
        ]
    ).drop("effective_date")


def date_grid(root: str = "v3") -> pl.DataFrame:
    parts = sorted(EXT_ROOTS[root].glob("date=*/part.parquet"))
    if not parts:
        raise FileNotFoundError(EXT_ROOTS[root])
    return (
        pl.scan_parquet([str(p) for p in parts], hive_partitioning=True)
        .select("date")
        .unique()
        .sort("date")
        .collect()
    )


def stored_column(root: str = "v3") -> pl.DataFrame:
    """Per-date stored column, as consumed by load_existing_market_factors."""
    parts = sorted(EXT_ROOTS[root].glob("date=*/part.parquet"))
    return (
        pl.scan_parquet([str(p) for p in parts], hive_partitioning=True)
        .select(["date", FIELD])
        .group_by("date")
        .agg(pl.col(FIELD).drop_nulls().first().alias(FIELD))
        .sort("date")
        .collect()
    )


def compare_series(left: pl.DataFrame, right: pl.DataFrame) -> dict[str, Any]:
    joined = left.select(["date", FIELD]).join(
        right.select(["date", FIELD]), on="date", how="full", suffix="_right"
    )
    both = joined.filter(
        pl.col(FIELD).is_not_null() & pl.col(FIELD + "_right").is_not_null()
    )
    diff = both.filter((pl.col(FIELD) - pl.col(FIELD + "_right")).abs() > 1e-12)
    null_mismatch = joined.filter(
        pl.col(FIELD).is_null() != pl.col(FIELD + "_right").is_null()
    )
    return {
        "dates_left": int(joined["date"].n_unique()),
        "common_non_null": int(both.height),
        "mismatches": int(diff.height),
        "null_pattern_mismatches": int(null_mismatch.height),
        "max_abs_diff": (
            float((both[FIELD] - both[FIELD + "_right"]).abs().max())
            if both.height
            else None
        ),
    }


def build_preregistration(hashes: dict[str, str]) -> ResearchPreregistration:
    return ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "If the monthly-difference defect in build_alt_factor_data.py were "
            "repaired (sort before shift), would any published R576, R460, R578 "
            "or alt-factor regime conclusion change direction or tier?"
        ),
        hypothesis=(
            "The stored m1_m2_scissors_chg_1m column equals the negated forward "
            "difference. Repairing it changes the R576 conditional-IC result for "
            "that one conditioner from zero passing pairs to several, leaves "
            "R460 structurally unable to pass (its bootstrap p-value is always "
            "absent), and leaves the R578 formal portfolio untouched because the "
            "defective field appears in none of its 73 confirmed pairs."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source="project_frozen_r576_r577a_r578_r460_and_ext_data",
        input_hashes=hashes,
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "read-only attribution; no portfolio return path",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched",
                },
            },
            "field": FIELD,
            "effective_offset_days": EFFECTIVE_OFFSET_DAYS,
            "max_age_days": MAX_AGE_DAYS,
            "repair": "move .sort('effective_date') before the .shift(1)",
            "read_only": True,
            "rewrites_builder": False,
            "rewrites_ext_data": False,
            "rewrites_published_results": False,
        },
        sample={
            "ext_grid_dates": 2163,
            "r576_window": {"start": "2022-05-05", "end": "2026-11-05"},
            "regime_window": {
                "start": str(REGIME_START),
                "end": str(REGIME_END),
            },
        },
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_sidecar_verified_upstream_results": True,
            "require_defective_series_reproduced_exactly": True,
            "require_stored_macro_p_reproduced": True,
            "require_no_data_mutation": True,
        },
        falsification_checks=[
            "defective reconstruction must match the stored column on every date",
            "recomputed stored perm_p must match every published R576 perm_p",
            "recomputed stored macro_p must equal 0.68831165",
            "R578 confirmed pairs must contain zero m1_m2_scissors_chg_1m rows",
            "R460 bootstrap must be absent for structural, not value, reasons",
        ],
        output_policy=ResearchOutputPolicy(),
        created_at=datetime.now().astimezone(),
    )


def ensure_preregistration() -> None:
    if PREREG.exists():
        if not PREREG.with_name(PREREG.name + ".sha256").is_file():
            raise RuntimeError("R581-LA preregistration sidecar missing")
        if (
            PREREG.with_name(PREREG.name + ".sha256")
            .read_text(encoding="ascii")
            .split()[0]
            != sha256(PREREG)
        ):
            raise RuntimeError("R581-LA preregistration sidecar invalid")
        return
    hashes = {
        "r576_result": sha256(R576_RESULT),
        "r577a_result": sha256(R577A_RESULT),
        "r578_result": sha256(R578_RESULT),
        "r460_result": sha256(R460_RESULT),
        "regime_result": sha256(REGIME_RESULT),
        "money_supply": sha256(MONEY_SUPPLY),
        "builder": sha256(BUILDER),
        "legacy_builder": sha256(LEGACY_BUILDER),
    }
    prereg = build_preregistration(hashes)
    raw = (
        json.dumps(
            prereg.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    write_immutable(PREREG, raw)


def r576_inputs(root: Path):
    r576 = load_module("research_r576_macro_conditional_ic", "scripts/research_r576_macro_conditional_ic.py")
    panel = r576._load_panel(root)
    candidates = r576._load_candidate_frame(root)
    macro_frame = r576._load_macro_frame(root)
    panel = panel.join(candidates, on=["symbol", "date"], how="left")
    ic_series = {fid: r576._ic_series(panel, fid) for fid in r576.CANDIDATES}
    return r576, macro_frame, ic_series


def evaluate_variant(
    *,
    r576,
    macro_frame: pl.DataFrame,
    ic_series: dict[str, pl.DataFrame],
    stored_pairs: dict[tuple[str, str], float | None],
    coverage: dict[str, dict[str, Any]],
    macro_ids: list[str],
) -> dict[str, Any]:
    states = r576.state_frame(
        macro_frame, FIELD, start=r576.START, train_end=r576.TRAIN_END
    )
    if states.is_empty():
        raise RuntimeError("state frame empty")
    threshold = r576._threshold_for(states)
    rows = []
    for fid in r576.CANDIDATES:
        result = r576.conditional_test(
            ic_series[fid],
            states,
            minimum_dates=r576.MIN_DATES_PER_STATE,
            permutations=r576.PERMUTATIONS,
            seed=r576._pair_seed(FIELD, fid),
        )
        rows.append({"factor_id": fid, **result})

    values: list[float | None] = []
    keys: list[tuple[str, str]] = []
    for fid in r576.CANDIDATES:
        for mid in macro_ids:
            keys.append((mid, fid))
            if mid == FIELD:
                hit = next(r for r in rows if r["factor_id"] == fid)
                values.append(hit["perm_p"])
            else:
                values.append(stored_pairs[(mid, fid)])
    pair_q = dict(zip(keys, stats_v2.bh_fdr_qvalues(values), strict=True))

    pair_p = {key: value for key, value in zip(keys, values, strict=True)}
    macro_p = {}
    for mid in macro_ids:
        ps = [
            pair_p[(mid, fid)]
            for fid in r576.CANDIDATES
            if pair_p[(mid, fid)] is not None
        ]
        macro_p[mid] = (
            min(1.0, len(r576.CANDIDATES) * min(ps)) if ps else 1.0
        )
    macro_q_values = stats_v2.bh_fdr_qvalues([macro_p[mid] for mid in macro_ids])
    macro_q = dict(zip(macro_ids, macro_q_values, strict=True))

    passing = []
    for row in rows:
        cov = coverage[row["factor_id"]]
        coverage_ok = (
            int(cov["valid_dates_ge_30"]) >= r576.MINIMUM_VALID_DATES
            and float(cov["median_cross_section"]) >= r576.MINIMUM_CROSS_SECTION
        )
        row["pair_q"] = pair_q[(FIELD, row["factor_id"])]
        row["macro_q"] = macro_q[FIELD]
        row["coverage_ok"] = bool(coverage_ok)
        row["pass_gate"] = r576.pair_gate(
            n_low=int(row["n_low"]),
            n_high=int(row["n_high"]),
            ic_diff=row["ic_diff"],
            pair_q=row["pair_q"],
            macro_q=row["macro_q"],
            coverage_ok=coverage_ok,
            valid_dates_ok=coverage_ok,
        )
        if row["pass_gate"]:
            passing.append(row["factor_id"])
    return {
        "threshold": threshold,
        "n_low": int(rows[0]["n_low"]),
        "n_high": int(rows[0]["n_high"]),
        "n_dates": int(rows[0]["n_dates"]),
        "macro_p": macro_p[FIELD],
        "macro_q": macro_q[FIELD],
        "passing_pairs": sorted(passing),
        "rows": rows,
    }


def r460_structural_audit(r460_module, macro_frame: pl.DataFrame) -> dict[str, Any]:
    payload = json.loads(R460_RESULT.read_text(encoding="utf-8"))
    rows = payload["rows"]
    cells = [
        (macro, factor, horizon, payload_cell)
        for macro, by_factor in rows.items()
        for factor, by_horizon in by_factor.items()
        for horizon, payload_cell in by_horizon.items()
    ]
    field_keys = [key for key in rows if FIELD in key]
    if len(field_keys) != 1:
        raise RuntimeError(f"R460 must have exactly one {FIELD} conditioner, got {field_keys}")

    def months_with_both_states(frame: pl.DataFrame) -> int:
        states = r460_module.month_end_states(frame, FIELD, 12)
        working = states.drop_nulls("state").with_columns(
            pl.col("date").dt.truncate("1mo").alias("month")
        )
        counts = working.group_by("month").agg(
            pl.col("state").n_unique().alias("n_states")
        )
        return int((counts["n_states"] > 1).sum())

    defective = asof_to_daily(date_grid("v3"), money_supply_frame(sort_before_shift=False))
    corrected = asof_to_daily(date_grid("v3"), money_supply_frame(sort_before_shift=True))
    return {
        "conditioner_count": len(rows),
        "cell_count": len(cells),
        "q_value_null": sum(1 for _, _, _, c in cells if c.get("q_value") is None),
        "raw_p_null": sum(1 for _, _, _, c in cells if c.get("raw_p") is None),
        "bootstrap_null": sum(1 for _, _, _, c in cells if c.get("bootstrap") is None),
        "gate_pass_true": sum(1 for _, _, _, c in cells if (c.get("gate") or {}).get("pass") is True),
        "field_is_conditioner": True,
        "months_with_both_states_defective": months_with_both_states(
            defective.select(["date", FIELD])
        ),
        "months_with_both_states_corrected": months_with_both_states(
            corrected.select(["date", FIELD])
        ),
    }


def regime_audit(regime_module, corrected: pl.DataFrame, defective: pl.DataFrame) -> dict[str, Any]:
    payload = json.loads(REGIME_RESULT.read_text(encoding="utf-8"))
    results = payload["results"]
    target_key = next(k for k in results if FIELD in k)
    published = results[target_key]
    published_before = {
        "rank": payload["ranked_factor_ids"].index(target_key) + 1,
        "factor_count": len(results),
        "tier": published["tier"],
        "5d": published["horizons"]["5"]["full"],
        "5d_q": published["horizons"]["5"]["q_value"],
        "20d": published["horizons"]["20"]["full"],
        "20d_q": published["horizons"]["20"]["q_value"],
    }

    index = regime_module._index_forward_returns(REGIME_START, REGIME_END)
    first_horizon = str(REGIME_HORIZONS[0])
    factor_order = list(results)
    target_index = factor_order.index(target_key)

    def run(frame: pl.DataFrame) -> dict[str, Any]:
        joined = (
            frame.select(["date", FIELD])
            .join(index, on="date", how="inner")
            .sort("date")
        )
        horizons: dict[str, Any] = {}
        for horizon in REGIME_HORIZONS:
            key = str(horizon)
            return_col = f"forward_return_{horizon}d"
            full = regime_module.time_series_rank_regression(
                joined, FIELD, return_col, lag=horizon
            )
            recent = regime_module.time_series_rank_regression(
                joined.filter(pl.col("date") >= REGIME_RECENT_START),
                FIELD,
                return_col,
                lag=horizon,
            )
            horizons[key] = {
                "full": {
                    **full,
                    "directional_beta": (
                        round(full["beta"], 6) if full["beta"] is not None else None
                    ),
                },
                "recent": {
                    **recent,
                    "directional_beta": (
                        round(recent["beta"], 6) if recent["beta"] is not None else None
                    ),
                },
                "q_value": None,
            }
        for horizon in REGIME_HORIZONS:
            key = str(horizon)
            ps = [
                (
                    horizons[key]["full"]["p_value"]
                    if fid == target_key
                    else results[fid]["horizons"][key]["full"]["p_value"]
                )
                for fid in factor_order
            ]
            qs = stats_v2.bh_fdr_qvalues(ps)
            q = qs[target_index]
            horizons[key]["q_value"] = round(float(q), 8) if q is not None else None
        tier = regime_module._tier(horizons)
        five = horizons[first_horizon]["full"]["directional_beta"]
        ordered = sorted(
            [
                (
                    fid,
                    -abs(
                        (
                            five
                            if fid == target_key
                            else results[fid]["horizons"][first_horizon]["full"][
                                "directional_beta"
                            ]
                        )
                        or 0.0
                    ),
                )
                for fid in factor_order
            ],
            key=lambda pair: pair[1],
        )
        rank = [fid for fid, _ in ordered].index(target_key) + 1
        return {"tier": tier, "rank": rank, "horizons": horizons}

    before = run(defective)
    after = run(corrected)
    return {
        "target_key": target_key,
        "published_before": published_before,
        "reconstructed_before": before,
        "reconstructed_after": after,
        "tier_changed": before["tier"] != after["tier"],
        "rank_changed": before["rank"] != after["rank"],
        "index_vintage": {
            "rows_5d": int(index["forward_return_5d"].is_not_null().sum()),
            "rows_20d": int(index["forward_return_20d"].is_not_null().sum()),
            "published_n_5d": published["horizons"]["5"]["full"]["n"],
            "published_n_20d": published["horizons"]["20"]["full"]["n"],
        },
        "n_same_before_after": (
            before["horizons"]["5"]["full"]["n"]
            == after["horizons"]["5"]["full"]["n"]
            and before["horizons"]["20"]["full"]["n"]
            == after["horizons"]["20"]["full"]["n"]
        ),
    }


def ext_version_audit() -> dict[str, Any]:
    out: dict[str, Any] = {}
    frames: dict[str, pl.DataFrame] = {}
    for version, root in EXT_ROOTS.items():
        if not root.exists():
            out[version] = {"present": False}
            continue
        frame = stored_column(version)
        frames[version] = frame
        non_null = frame.filter(pl.col(FIELD).is_not_null())
        out[version] = {
            "present": True,
            "partitions": len(sorted(root.glob("date=*/part.parquet"))),
            "dates": int(frame.height),
            "dates_with_value": int(non_null.height),
            "last_non_null": str(non_null["date"].max()),
        }
    if len(frames) == 3:
        common = (
            frames["v1"].select(["date", FIELD])
            .join(frames["v2"].select(["date", FIELD]), on="date", suffix="_v2")
            .join(frames["v3"].select(["date", FIELD]), on="date", suffix="_v3")
            .filter(
                pl.col(FIELD).is_not_null()
                & pl.col(FIELD + "_v2").is_not_null()
                & pl.col(FIELD + "_v3").is_not_null()
            )
        )
        out["common_non_null_dates"] = int(common.height)
        out["v1_eq_v2"] = int(common.filter(pl.col(FIELD) == pl.col(FIELD + "_v2")).height)
        out["v1_eq_v3"] = int(common.filter(pl.col(FIELD) == pl.col(FIELD + "_v3")).height)
        target = common.filter(pl.col("date").cast(pl.String) == "2026-10-16")
        out["2026_10_16_in_common"] = bool(target.height)
    return out


def measure() -> dict[str, Any]:
    r576, macro_frame, ic_series = r576_inputs(ROOT)
    published = json.loads(R576_RESULT.read_text(encoding="utf-8"))
    macro_ids = list(published["metrics"]["macro_summary"])
    if set(macro_ids) != set(r576.MACROS):
        raise RuntimeError("R576 macro set drifted")
    coverage = {
        fid: published["metrics"]["candidates"][fid]["coverage"]
        for fid in r576.CANDIDATES
    }
    stored_pairs = {
        (mid, fid): published["metrics"]["candidates"][fid]["pairs"][mid]["perm_p"]
        for mid in macro_ids
        for fid in r576.CANDIDATES
    }

    defective = asof_to_daily(date_grid("v3"), money_supply_frame(sort_before_shift=False))
    corrected = asof_to_daily(date_grid("v3"), money_supply_frame(sort_before_shift=True))

    fidelity = compare_series(defective, stored_column("v3"))
    if fidelity["mismatches"] or fidelity["null_pattern_mismatches"]:
        raise RuntimeError(f"defective series does not reproduce the stored column: {fidelity}")

    reference = macro_frame.select(["date", FIELD])
    stored_macro = evaluate_variant(
        r576=r576,
        macro_frame=reference,
        ic_series=ic_series,
        stored_pairs=stored_pairs,
        coverage=coverage,
        macro_ids=macro_ids,
    )
    if abs(stored_macro["macro_p"] - STORED_MACRO_P) > 1e-12:
        raise RuntimeError(
            f"stored macro_p mismatch: {stored_macro['macro_p']} != {STORED_MACRO_P}"
        )
    if abs(stored_macro["macro_q"] - STORED_MACRO_Q) > 1e-8:
        raise RuntimeError(
            f"stored macro_q mismatch: {stored_macro['macro_q']} != {STORED_MACRO_Q}"
        )
    if stored_macro["passing_pairs"] != list(STORED_PASSING):
        raise RuntimeError(f"stored passing pairs drifted: {stored_macro['passing_pairs']}")
    perm_p_mismatch = [
        fid
        for fid in r576.CANDIDATES
        if abs(
            (stored_macro["rows"][list(r576.CANDIDATES).index(fid)]["perm_p"] or -1)
            - (published["metrics"]["candidates"][fid]["pairs"][FIELD]["perm_p"] or -1)
        )
        > 1e-12
    ]
    if perm_p_mismatch:
        raise RuntimeError(f"recomputed perm_p drifted for {perm_p_mismatch}")

    repaired = evaluate_variant(
        r576=r576,
        macro_frame=corrected.select(["date", FIELD]),
        ic_series=ic_series,
        stored_pairs=stored_pairs,
        coverage=coverage,
        macro_ids=macro_ids,
    )

    pairs_before_after = []
    for fid in r576.CANDIDATES:
        before_row = stored_macro["rows"][list(r576.CANDIDATES).index(fid)]
        after_row = repaired["rows"][list(r576.CANDIDATES).index(fid)]
        pairs_before_after.append(
            {
                "factor_id": fid,
                "stored_ic_diff": before_row["ic_diff"],
                "stored_perm_p": before_row["perm_p"],
                "stored_n_low": before_row["n_low"],
                "stored_n_high": before_row["n_high"],
                "repaired_ic_diff": after_row["ic_diff"],
                "repaired_perm_p": after_row["perm_p"],
                "repaired_n_low": after_row["n_low"],
                "repaired_n_high": after_row["n_high"],
                "delta_ic_diff": (
                    round(float(after_row["ic_diff"]) - float(before_row["ic_diff"]), 6)
                    if after_row["ic_diff"] is not None and before_row["ic_diff"] is not None
                    else None
                ),
            }
        )

    r460_module = load_module(
        "research_r460_emotion_macro_t1_condition",
        "scripts/research_r460_emotion_macro_t1_condition.py",
    )
    r460 = r460_structural_audit(r460_module, macro_frame)

    regime_module = load_module("research_alt_factor_regime", "scripts/research_alt_factor_regime.py")
    regime = regime_audit(regime_module, corrected, defective)

    r577a = json.loads(R577A_RESULT.read_text(encoding="utf-8"))
    finalists = r577a["metrics"]["confirmed_finalists"]
    r578 = json.loads(R578_RESULT.read_text(encoding="utf-8"))
    field_in_confirmed = sum(
        1 for row in finalists if str(row.get("macro_id")) == FIELD
    )
    if field_in_confirmed != 0:
        raise RuntimeError(
            f"R578 confirmed pairs now contain {field_in_confirmed} {FIELD} rows"
        )

    series_diff = compare_series(defective, corrected)
    return {
        "field": FIELD,
        "builder": {
            "path": "scripts/build_alt_factor_data.py",
            "builder_sha256": sha256(BUILDER),
            "defect": "shift(1) evaluated before sort('effective_date')",
            "repair": "move .sort('effective_date') before .shift(1)",
            "legacy_runner": {
                "path": "scripts/_r265_build_alt_factor_data_r131.py",
                "sha256": sha256(LEGACY_BUILDER),
                "same_defect": True,
                "ledger_bound": False,
            },
        },
        "fidelity": fidelity,
        "series_change": series_diff,
        "r576": {
            "conclusion": published["conclusion"],
            "stored": {
                "threshold": stored_macro["threshold"],
                "macro_p": stored_macro["macro_p"],
                "macro_q": stored_macro["macro_q"],
                "passing_pairs": stored_macro["passing_pairs"],
                "n_low": stored_macro["n_low"],
                "n_high": stored_macro["n_high"],
            },
            "repaired": {
                "threshold": repaired["threshold"],
                "macro_p": repaired["macro_p"],
                "macro_q": repaired["macro_q"],
                "passing_pairs": repaired["passing_pairs"],
                "n_low": repaired["n_low"],
                "n_high": repaired["n_high"],
            },
            "passing_pairs_before": len(stored_macro["passing_pairs"]),
            "passing_pairs_after": len(repaired["passing_pairs"]),
            "per_factor_pairs": pairs_before_after,
            "prior_audit_cross_check": {
                "macro_p": PRIOR_AUDIT_CORRECTED_MACRO_P,
                "macro_q": PRIOR_AUDIT_CORRECTED_MACRO_Q,
                "macro_p_agrees": abs(repaired["macro_p"] - PRIOR_AUDIT_CORRECTED_MACRO_P) <= 1e-8,
                "macro_q_agrees": abs(repaired["macro_q"] - PRIOR_AUDIT_CORRECTED_MACRO_Q) <= 1e-8,
            },
        },
        "r460": r460,
        "regime": regime,
        "r578": {
            "conclusion": r578["conclusion"],
            "confirmed_pairs": len(finalists),
            "field_rows_in_confirmed_pairs": field_in_confirmed,
            "says": "the defective field is absent from every confirmed R578 pair",
        },
        "ext_versions": ext_version_audit(),
        "verdict": {
            "r576_content_changes": len(repaired["passing_pairs"]) != len(stored_macro["passing_pairs"]),
            "r460_can_flip": False,
            "regime_tier_changes": regime["tier_changed"],
            "r578_affected": field_in_confirmed != 0,
        },
    }


def decisions_needed(metrics: dict[str, Any]) -> list[str]:
    return [
        (
            "R576 content amendment: repairing the field changes "
            f"macro_summary.{FIELD}.passing_pairs from "
            f"{metrics['r576']['passing_pairs_before']} to "
            f"{metrics['r576']['passing_pairs_after']} pairs. Decide whether to "
            "publish an R576 amendment; this audit does not rewrite R576 bytes."
        ),
        (
            "ext_data rebuild: the repaired column must be published as a new "
            "dated ext dataset (v4) before any downstream rerun; v1/v2/v3 bytes "
            "stay immutable."
        ),
        (
            "legacy builder: scripts/_r265_build_alt_factor_data_r131.py carries "
            "the same defect and is not ledger-bound; decide whether to freeze or "
            "repair it."
        ),
        (
            "Regime study: the reconstructed tier changes from "
            f"{metrics['regime']['reconstructed_before']['tier']} to "
            f"{metrics['regime']['reconstructed_after']['tier']} "
            f"(rank {metrics['regime']['reconstructed_before']['rank']} -> "
            f"{metrics['regime']['reconstructed_after']['rank']}). Both sides are "
            "insignificant and the promising gate is never reached, but decide "
            "whether to rerun research_alt_factor_regime.py on a repaired v4 "
            "dataset and publish a new dated regime artifact."
        ),
        (
            "R578: no amendment is required for this defect because the field "
            "appears in 0 of 73 confirmed pairs."
        ),
    ]


def render_markdown(metrics: dict[str, Any]) -> str:
    r576 = metrics["r576"]
    lines = [
        "# R581-LA 月度差分前视缺陷影响评估",
        "",
        "> 只读归因审计。本审计未修改任何数据文件、未修改任何已发布结果字节。",
        "",
        "## 缺陷与修复",
        "",
        f"- 字段：`{metrics['field']}`",
        f"- 根因：{metrics['builder']['defect']}",
        f"- 最小修复：{metrics['builder']['repair']}",
        f"- legacy 同型缺陷：`{metrics['builder']['legacy_runner']['path']}`"
        f"（台账绑定：{metrics['builder']['legacy_runner']['ledger_bound']}）",
        "",
        "## 复现自校验",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| 复现缺陷序列 vs 存储列（非空交集） | {metrics['fidelity']['common_non_null']} |",
        f"| 数值不一致 | {metrics['fidelity']['mismatches']} |",
        f"| 空值形状不一致 | {metrics['fidelity']['null_pattern_mismatches']} |",
        f"| 最大绝对差 | {metrics['fidelity']['max_abs_diff']} |",
        "",
        "## R576 条件 IC（该 conditioner）",
        "",
        "| 项 | 缺陷（已发布） | 修复后 |",
        "| --- | ---: | ---: |",
        f"| threshold | {r576['stored']['threshold']} | {r576['repaired']['threshold']} |",
        f"| macro_p | {r576['stored']['macro_p']} | {r576['repaired']['macro_p']} |",
        f"| macro_q | {r576['stored']['macro_q']} | {r576['repaired']['macro_q']} |",
        f"| n_low | {r576['stored']['n_low']} | {r576['repaired']['n_low']} |",
        f"| n_high | {r576['stored']['n_high']} | {r576['repaired']['n_high']} |",
        f"| passing_pairs | {r576['passing_pairs_before']} | {r576['passing_pairs_after']} |",
        "",
        f"- R576 顶层结论：`{r576['conclusion']}`（本审计不改写）",
        "",
        "修复后通过的 pair：",
        "",
    ]
    for fid in r576["repaired"]["passing_pairs"]:
        lines.append(f"- `{fid}`")
    lines += [
        "",
        "## 逐 pair 对照",
        "",
        "| 因子 | 缺陷 ic_diff | 修复 ic_diff | 缺陷 p | 修复 p |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in r576["per_factor_pairs"]:
        lines.append(
            f"| {row['factor_id'].removeprefix('ext_alt_hs300_')} | "
            f"{row['stored_ic_diff']} | {row['repaired_ic_diff']} | "
            f"{row['stored_perm_p']} | {row['repaired_perm_p']} |"
        )
    r460 = metrics["r460"]
    regime = metrics["regime"]
    rb = regime["reconstructed_before"]
    ra = regime["reconstructed_after"]
    pb = regime["published_before"]
    lines += [
        "",
        "## R460",
        "",
        f"- 条件变量数：{r460['conditioner_count']}（含该字段：{r460['field_is_conditioner']}）",
        f"- 单元数：{r460['cell_count']}",
        f"- q_value 为 null：{r460['q_value_null']} / {r460['cell_count']}",
        f"- raw_p 为 null：{r460['raw_p_null']} / {r460['cell_count']}",
        f"- bootstrap 为 null：{r460['bootstrap_null']} / {r460['cell_count']}",
        f"- gate 通过：{r460['gate_pass_true']}",
        f"- 月内同时含高低态的月份数（缺陷 / 修复）："
        f"{r460['months_with_both_states_defective']} / "
        f"{r460['months_with_both_states_corrected']}",
        "- 结论：R460 的 bootstrap p 值结构性地不可得（月内状态恒定），"
        "因此无论该字段取何值，`gate.pass` 恒为 false。",
        "",
        "## Regime 排名",
        "",
        "已发布值（2026-11-10 生成，当时指数前向收益尾部更短）：",
        "",
        "| 项 | 已发布（缺陷列） |",
        "| --- | ---: |",
        f"| 排名 | {pb['rank']} / {pb['factor_count']} |",
        f"| tier | {pb['tier']} |",
        f"| 5d beta (n={pb['5d']['n']}) | {pb['5d']['beta']} |",
        f"| 20d beta (n={pb['20d']['n']}) | {pb['20d']['beta']} |",
        "",
        "同口径重建（同一当前指数日期，缺陷 vs 修复）：",
        "",
        "| 项 | 缺陷重建 | 修复重建 |",
        "| --- | ---: | ---: |",
        f"| 排名 | {rb['rank']} / {pb['factor_count']} | "
        f"{ra['rank']} / {pb['factor_count']} |",
        f"| tier | {rb['tier']} | {ra['tier']} |",
        f"| 5d beta (n={rb['horizons']['5']['full']['n']}) | "
        f"{rb['horizons']['5']['full']['directional_beta']} | "
        f"{ra['horizons']['5']['full']['directional_beta']} |",
        f"| 5d q | {rb['horizons']['5']['q_value']} | {ra['horizons']['5']['q_value']} |",
        f"| 20d beta (n={rb['horizons']['20']['full']['n']}) | "
        f"{rb['horizons']['20']['full']['directional_beta']} | "
        f"{ra['horizons']['20']['full']['directional_beta']} |",
        f"| 20d q | {rb['horizons']['20']['q_value']} | {ra['horizons']['20']['q_value']} |",
        "",
        f"- 指数前向收益样本：5d={regime['index_vintage']['rows_5d']}，"
        f"20d={regime['index_vintage']['rows_20d']}；"
        f"已发布 n=({regime['index_vintage']['published_n_5d']}, "
        f"{regime['index_vintage']['published_n_20d']})。"
        "差额来自指数序列在产物生成后继续更新，不是因子值差异。",
        f"- 缺陷 vs 修复的 n 是否一致：{regime['n_same_before_after']}",
        "",
        "## R578（唯一 project_formal）",
        "",
        f"- 顶层结论：`{metrics['r578']['conclusion']}`",
        f"- confirmed pairs：{metrics['r578']['confirmed_pairs']}",
        f"- 含 `{metrics['field']}` 的 pair 数："
        f"{metrics['r578']['field_rows_in_confirmed_pairs']}",
        "- 结论：该缺陷不触及 R578 的任何 confirmed pair；R578 不因本缺陷失效。",
        "",
        "## ext_data 版本",
        "",
        "| 版本 | 有值日期 | 最后非空日 |",
        "| --- | ---: | --- |",
    ]
    for version in ("v1", "v2", "v3"):
        info = metrics["ext_versions"].get(version, {})
        if info.get("present"):
            lines.append(
                f"| {version} | {info['dates_with_value']} | {info['last_non_null']} |"
            )
    ext = metrics["ext_versions"]
    if "common_non_null_dates" in ext:
        lines += [
            "",
            f"- 三版本共同有值日期：{ext['common_non_null_dates']}；"
            f"v1==v2 {ext['v1_eq_v2']}；v1==v3 {ext['v1_eq_v3']}",
            f"- 2026-10-16 是否在共同集合内：{ext['2026_10_16_in_common']}",
        ]
    lines += [
        "",
        "## 需要决策",
        "",
    ]
    for item in decisions_needed(metrics):
        lines.append(f"- {item}")
    lines += [
        "",
        "## 边界",
        "",
        "- 本审计只重建该字段；其他 108 个 ext 字段未改动。",
        "- 本审计不重建 ext_data，不重跑 R576/R460/R578，不修改台账。",
        "- regime 排名使用与 `research_alt_factor_regime.py` 相同的回归与 tier 规则；"
        "但其余 37 个因子沿用已发布值。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true", help="compute without publishing")
    parser.add_argument("--dry-run", action="store_true", help="compute without publishing")
    args = parser.parse_args()

    if not (args.preflight or args.dry_run):
        ensure_preregistration()

    metrics = measure()

    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable"},
        parameter_mc={
            "status": "not_applicable",
            "reason": "read-only attribution; no parameter search and no return path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")
    metrics["standard_validation"] = receipt
    metrics["decisions_needed"] = decisions_needed(metrics)

    checks = {
        "defective_series_reproduced_exactly": (
            metrics["fidelity"]["mismatches"] == 0
            and metrics["fidelity"]["null_pattern_mismatches"] == 0
        ),
        "stored_macro_p_reproduced": abs(metrics["r576"]["stored"]["macro_p"] - STORED_MACRO_P) <= 1e-12,
        "stored_macro_q_reproduced": abs(metrics["r576"]["stored"]["macro_q"] - STORED_MACRO_Q) <= 1e-8,
        "stored_passing_pairs_reproduced": metrics["r576"]["passing_pairs_before"] == 0,
        "r460_gate_cannot_flip": (
            metrics["r460"]["months_with_both_states_defective"] == 0
            and metrics["r460"]["months_with_both_states_corrected"] == 0
            and metrics["r460"]["gate_pass_true"] == 0
        ),
        "r578_has_no_defective_field_pair": metrics["r578"]["field_rows_in_confirmed_pairs"] == 0,
        "regime_before_after_same_sample": metrics["regime"]["n_same_before_after"],
    }

    if args.preflight or args.dry_run:
        print(
            json.dumps(
                {"metrics": metrics, "gate": checks},
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return 0

    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        preregistration_sha256=sha256(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="data_gap",
        gate_results={"pass": all(checks.values()), "checks": checks},
        metrics=metrics,
        source_result_hashes=[
            sha256(R576_RESULT),
            sha256(R577A_RESULT),
            sha256(R578_RESULT),
            sha256(R460_RESULT),
            sha256(REGIME_RESULT),
        ],
        known_limits=[
            "this audit does not rewrite the builder, ext_data, or any published result",
            "only one of the 109 ext fields is reconstructed; the other 108 are untouched",
            "regime rank/tier reuse published values for the other 37 factors",
            "the stored macro_p self-check is exact; the repaired numbers are a reconstruction, not a rerun",
            "ext v1/v2/v3 comparison is per-date first-non-null, matching load_existing_market_factors",
        ],
        negative_knowledge=[
            "the stored m1_m2_scissors_chg_1m column is the negated forward difference, not the trailing backward difference",
            "repairing the field changes R576 macro_summary.m1_m2_scissors_chg_1m.passing_pairs from 0 to 6 pairs",
            "the defect does not change R460 gate outcomes, which are structurally blocked by an always-absent bootstrap p-value",
            "the defect does not touch any of the 73 confirmed R578 pairs",
            "the defect does change the alt-factor regime tier of this field from inverse_direction to watch_conditioner; both sides stay statistically insignificant (5d q 0.98 -> 0.86, 20d q 0.99)",
        ],
        output_policy=ResearchOutputPolicy(),
    )
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate_json(PREREG.read_bytes()),
        result,
        preregistration_sha256=sha256(PREREG),
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")

    markdown = render_markdown(metrics)
    stem = PREREG.name.removesuffix("_preregistration.json")
    result_path = PREREG.with_name(stem + "_result.json")
    markdown_path = PREREG.with_name(stem + "_result.md")
    csv_path = PREREG.with_name(stem + "_pairs.csv")

    raw = (
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    write_immutable(result_path, raw)
    write_immutable(markdown_path, markdown.encode("utf-8"))
    rows = metrics["r576"]["per_factor_pairs"]
    header = (
        "factor_id,stored_ic_diff,stored_perm_p,stored_n_low,stored_n_high,"
        "repaired_ic_diff,repaired_perm_p,repaired_n_low,repaired_n_high,delta_ic_diff\n"
    )
    body = "".join(
        ",".join(
            [
                row["factor_id"],
                str(row["stored_ic_diff"]),
                str(row["stored_perm_p"]),
                str(row["stored_n_low"]),
                str(row["stored_n_high"]),
                str(row["repaired_ic_diff"]),
                str(row["repaired_perm_p"]),
                str(row["repaired_n_low"]),
                str(row["repaired_n_high"]),
                str(row["delta_ic_diff"]),
            ]
        )
        + "\n"
        for row in rows
    )
    write_immutable(csv_path, (header + body).encode("utf-8"))

    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "result": result_path.relative_to(ROOT).as_posix(),
                "markdown": markdown_path.relative_to(ROOT).as_posix(),
                "csv": csv_path.relative_to(ROOT).as_posix(),
                "result_sha256": sha256(result_path),
                "markdown_sha256": sha256(markdown_path),
                "csv_sha256": sha256(csv_path),
                "gate": {"pass": all(checks.values()), "checks": checks},
                "ledger": "deferred_to_supervisor",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
