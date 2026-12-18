#!/usr/bin/env python3
"""Rebuild R802 dynamic-member R714 scores from five truncated local inputs.

No returns, labels, IC, matching, account, provider or publication is invoked.
The comparison establishes code prefix consistency, not historical data vintages.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import patch

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
CONTROL = "static13_cq"
KEYS = ["symbol", "date"]
END = date(2026, 11, 5)


def rebuild_prefix(root, day, scores):
    """Use the original input assembler with bounded source leaves, in memory."""
    if not scores.START <= day <= END:
        raise ValueError("prefix outside historical research window")
    dynamic, _, _ = scores._modules(root)
    from app.backtest import fundamentals

    load_metrics = fundamentals._load_metrics_snapshot
    load_optional = fundamentals._load_optional_table
    read_parquet = pl.read_parquet

    def bounded(frame, field):
        return None if frame is None else frame.filter(pl.col(field) <= day)

    def metrics(*args, **kwargs):
        return bounded(load_metrics(*args, **kwargs), "_announce_metrics")

    def optional(data_dir, table, short_name, *args, **kwargs):
        return bounded(
            load_optional(data_dir, table, short_name, *args, **kwargs),
            f"_announce_{short_name}",
        )

    def events(path, *args, **kwargs):
        frame = read_parquet(path, *args, **kwargs)
        # These original helpers read their local event files directly. Bound
        # events before dividend aggregation or holder-panel construction.
        if isinstance(path, (str, Path)) and any(
            name in Path(path).parts for name in ("r89_dividend_growth", "r87_sina_holder_full")
        ):
            return frame.filter(pl.col("announce_date") <= day)
        return frame

    with ExitStack() as stack:
        for obj, name, value in (
            (scores, "END", day),
            (dynamic, "END", day),
            (fundamentals, "_load_metrics_snapshot", metrics),
            (fundamentals, "_load_optional_table", optional),
            (pl, "read_parquet", events),
        ):
            stack.enter_context(patch.object(obj, name, value))
        return scores.build_inputs(root)


def compare_prefix(expected, rebuilt, membership, day, fields, difference):
    """Require the entire member-day axis and null masks, not just finite pairs."""
    frames = []
    for label, frame in (("expected", expected), ("rebuilt", rebuilt), ("members", membership)):
        if any("forward_return" in field for field in frame.columns):
            raise ValueError("forward-return labels are forbidden")
        if label != "expected" and frame.filter(pl.col("date") > day).height:
            raise ValueError(f"future rows in {label} prefix")
        if frame.select(pl.struct(KEYS).is_duplicated().any()).item():
            raise ValueError(f"duplicate {label} keys")
        if frame.select(pl.any_horizontal(pl.col(KEYS).is_null()).any()).item():
            raise ValueError(f"null {label} keys")
        frames.append(frame.filter(pl.col("date") <= day).sort(KEYS))
    expected, rebuilt, membership = frames
    axis = membership.select(KEYS)
    same_axis = axis.equals(expected.select(KEYS)) and axis.equals(rebuilt.select(KEYS))
    checks = {}
    if same_axis:
        for field in fields:
            checks[field] = difference(expected[field].to_numpy(), rebuilt[field].to_numpy())
    return {
        "as_of": str(day),
        "member_days": membership.height,
        "members_on_cutoff": membership.filter(pl.col("date") == day).height,
        "same_full_prefix_axis": same_axis,
        "stage_differences": checks,
        "passed": bool(
            same_axis
            and checks
            and all(c.get("exact", False) and not c.get("infinite_values") for c in checks.values())
        ),
    }


@contextmanager
def scoped_matrix_cache(cache_src: Path | None = None):
    """Redirect matrix disk cache into a temporary view so data/ is never mutated.

    Existing cache entries are exposed via per-entry directories of symlinks so
    frozen covering-cache slices match identically while utime/build/prune stay
    inside the temporary directory.
    """
    from app.backtest import engine

    if getattr(sys, "frozen", False):
        raise RuntimeError("source checkout required")
    src = (cache_src or (ROOT / "data/.backtest_matrix_cache")).resolve()
    orig_load = engine.load_market_data_matrix_from_parquet
    with tempfile.TemporaryDirectory(prefix="r805_matrix_cache_") as tmp:
        tmp_cache = Path(tmp) / "cache"
        tmp_cache.mkdir()
        if src.is_dir():
            for item in src.iterdir():
                if item.is_dir():
                    dst = tmp_cache / item.name
                    dst.mkdir()
                    for child in item.iterdir():
                        os.symlink(child, dst / child.name)
                else:
                    os.symlink(item, tmp_cache / item.name)

        def redirected(*args, cache_root=None, **kwargs):
            target = tmp_cache if cache_root is not None else None
            return orig_load(*args, cache_root=target, **kwargs)

        with patch.object(engine, "load_market_data_matrix_from_parquet", side_effect=redirected):
            yield tmp_cache


@contextmanager
def prepare_scoped(members, cache_src: Path | None = None):
    """Standalone diagnostic only. Keep memmaps valid and data/ untouched until exit."""
    with scoped_matrix_cache(cache_src):
        prepared = members.prepare()
        digest = members.c.design._verify_frozen(members.PREREG, prepared[0])
        yield prepared, digest


def build_report(root=ROOT):
    root = root.resolve()
    if root != ROOT:
        raise ValueError("expected current repository")
    for folder in (root / "scripts", root / "backend"):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    import preflight_r802_member_scores as scores
    import research_r802_dynamic_membership as members

    with prepare_scoped(members) as (prepared, digest):
        inputs = prepared[2]
        axis = members.c.axis
        dynamic, _, _ = scores._modules(root)
        fields = [
            *[f"ext_alt_hs300_{name}" for name in dynamic.CORE],
            "uf_cash_quality",
            "core_score",
            "_r657_rank_cash_quality_raw",
            "_r657_rank_cash_quality_residual",
            CONTROL,
        ]
        checks = []
        for day in axis.PREFIXES:
            _, membership, rebuilt, _ = rebuild_prefix(root, day, scores)
            expected_members = inputs.membership.filter(pl.col("date") <= day).sort(KEYS)
            if not membership.select(KEYS).sort(KEYS).equals(expected_members.select(KEYS)):
                raise ValueError(f"source membership drift at {day}")
            checks.append(
                compare_prefix(inputs.scores, rebuilt, membership, day, fields, axis._difference)
            )
        return {
            "research_id": "R805",
            "scope": "R714_dynamic_member_raw_input_prefix_consistency",
            "status": "unfrozen_read_only_preflight",
            "cutoff": str(END),
            "passed": all(row["passed"] for row in checks),
            "prefix_checks": checks,
            "source_preregistration_sha256": digest,
            "input_source_information": inputs.source_info,
            "source_sha256": {
                str(path.resolve().relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in (Path(__file__), Path(scores.__file__), Path(members.__file__))
            },
            "historical_pit_pass": False,
            "forward_or_portfolio_returns_computed": False,
            "ic_computed": False,
            "orders_created": False,
            "account_connected": False,
            "active_version": None,
            "limitations": [
                "Five complete prefixes only; not a per-date rolling rebuild.",
                "Local prices and factor histories are reconstructed snapshots, not first-published vintages.",
                "Financial source tables use existing normalized availability dates before TTM derivation; publication-date fallbacks and revisions remain.",
                "R381 membership and stock factor vintages remain reconstruction_proxy; passing does not establish historical PIT.",
                "R714 only; no enhanced-candidate, execution or paper migration conclusion.",
            ],
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="optional new direct /tmp JSON only")
    args = parser.parse_args(argv)
    output = args.output.resolve() if args.output else None
    if output is not None and (
        output.parent != Path("/tmp").resolve() or output.exists() or args.output.is_symlink()
    ):
        raise ValueError("output must be a new direct /tmp file")
    report = build_report()
    encoded = json.dumps(report, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n"
    if output is None:
        print(encoded, end="")
    else:
        with output.open("x", encoding="utf-8") as handle:
            handle.write(encoded)
        print(json.dumps({"passed": report["passed"], "prefixes": len(report["prefix_checks"])}))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
