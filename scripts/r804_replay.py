"""Shared, fail-closed formal replay primitives for the R804 impact runners.

This module contains no study inputs or run grid. Callers must supply a
verified execution binding and the frozen source row they intend to replay.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OLD_SIMULATOR_REV = "96151ea1980351fcdf72538e7938c462050a0f3c"
OLD_SIMULATOR_PATH = "packages/tivelo-backtest/src/tivelo_backtest/legacy/simulator.py"
OLD_SIMULATOR_SHA256 = "b39ef1017bcd02e8d2c55568f97e936392fa9b124ca8377b8c1eb5ea3e82ec94"
LEGACY_MATCHER_NAMES = frozenset({"old", "legacy", "pinned_legacy"})


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _trade_dict(service: Any, trade: Any) -> dict[str, Any]:
    if isinstance(trade, dict):
        return dict(trade)
    converter = getattr(service, "_trade_to_dict", None)
    if converter is None:
        raise TypeError("formal replay cannot serialize a trade from this service")
    return dict(converter(trade))


def verify_frozen_manifest(path: Path, expected_sha256: str) -> str:
    """Verify the immutable source manifest referenced by a frozen result row."""
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected_sha256:
        raise RuntimeError(f"R804 frozen manifest SHA mismatch: {path}")
    return actual


def run_with_evidence_replay(
    service: Any,
    config: Any,
    prepared: Any,
    *,
    source_row: Mapping[str, Any],
    variant: str,
    matcher_version: str,
    label: str,
    data_dir: Path,
    source_manifest_path: Path,
    require_exact_match: bool,
    expected_profile: Mapping[str, Any] | None = None,
    profile_fn: Any | None = None,
) -> dict[str, Any]:
    """Run one supplied binding through the shared evidence path and verify it.

    ``source_row`` is the immutable result row. The source manifest is verified
    independently because a replay necessarily creates a fresh run ID/manifest.
    Set ``require_exact_match`` for the old-matcher leg; the corrected leg is
    allowed to change curve, trades, and profile. This routine intentionally
    performs no preparation, selection, publication, or source-file lookup.
    """
    required = ("curve_sha256", "trades_sha256", "manifest_sha256")
    missing = [key for key in required if not source_row.get(key)]
    if missing:
        raise ValueError(f"R804 source replay binding missing {missing}")
    source_manifest_sha = verify_frozen_manifest(
        source_manifest_path, str(source_row["manifest_sha256"])
    )
    frozen_profile = source_row.get("profile")
    if require_exact_match:
        if not isinstance(frozen_profile, Mapping):
            raise ValueError("R804 exact replay source row is missing its frozen profile")
        if expected_profile is not None and dict(expected_profile) != dict(frozen_profile):
            raise ValueError("R804 expected profile differs from the frozen source row")
        expected_profile = frozen_profile
    from app.factor_research.evidence_guard import require_formal_evidence

    result = service.run_with_evidence(config, prepared=prepared)
    # Validate and bind every successful run before interpreting its metrics.
    formal = require_formal_evidence(result, label=label, data_dir=data_dir)
    if result.error:
        raise RuntimeError(f"R804 {matcher_version} replay failed for {variant}: {result.error}")
    curve = list(result.equity_curve)
    trades = [_trade_dict(service, trade) for trade in result.trades]
    curve_sha = canonical_sha256(curve)
    trades_sha = canonical_sha256(trades)
    if require_exact_match and (
        curve_sha != source_row["curve_sha256"]
        or trades_sha != source_row["trades_sha256"]
    ):
        raise RuntimeError(
            f"R804 {matcher_version} exact replay mismatch for {variant}: "
            f"curve={curve_sha}/{source_row['curve_sha256']} "
            f"trades={trades_sha}/{source_row['trades_sha256']}"
        )
    profile = profile_fn(curve, trades) if profile_fn is not None else None
    if require_exact_match and profile != dict(expected_profile or {}):
        raise RuntimeError(f"R804 {matcher_version} exact profile mismatch for {variant}")
    stats = dict(getattr(result, "stats", {}) or {})
    raw_terminal_count = stats.pop("terminal_settlement_count", None)
    is_legacy_matcher = matcher_version.lower() in LEGACY_MATCHER_NAMES
    valuations_known = isinstance(stats.get("terminal_valuations"), list)
    terminal = stats.get("terminal_valuations") if valuations_known else None
    # The top-level list is the engine's complete signal-intent record. An
    # explicit empty list means known zero; absence remains unknown.
    top_level_intents = stats.get("unexecuted_exit_intents")
    intents_known = isinstance(top_level_intents, list)
    reported_intent_count = stats.get("unexecuted_exit_intent_count")
    intent_count = (
        len(top_level_intents)
        if intents_known
        else reported_intent_count if isinstance(reported_intent_count, int) else None
    )
    terminal_valuation_count = len(terminal) if valuations_known else None
    if is_legacy_matcher:
        # The pinned matcher uses this name for forced terminal-close trades.
        # Do not expose that value under the corrected valuation semantics.
        stats["legacy_forced_terminal_close_count"] = raw_terminal_count
        stats.pop("terminal_settlement_count", None)
    elif valuations_known:
        stats["terminal_settlement_count"] = terminal_valuation_count
        stats["terminal_valuation_count"] = terminal_valuation_count
    return {
        "variant": variant,
        "matcher_version": matcher_version,
        "run_id": result.run_id,
        "manifest_path": formal["formal_status"]["manifest_path"],
        "manifest_sha256": formal["formal_status"]["manifest_sha256"],
        "source_manifest_sha256": source_manifest_sha,
        "formal_evidence": formal["formal_status"],
        "curve_sha256": curve_sha,
        "trades_sha256": trades_sha,
        "curve": curve,
        "trades": trades,
        "profile": profile,
        "stats": stats,
        "terminal_details": {
            "status": "known" if valuations_known else "unknown",
            "terminal_count_semantics": (
                "legacy_forced_terminal_closures"
                if is_legacy_matcher else "open_position_valuations"
            ),
            "terminal_settlement_count": (
                None if is_legacy_matcher else terminal_valuation_count
            ),
            "terminal_valuation_count": terminal_valuation_count,
            "legacy_forced_terminal_close_count": (
                raw_terminal_count if is_legacy_matcher else None
            ),
            "terminal_valuations": terminal,
            "unexecuted_exit_intents": top_level_intents if intents_known else None,
            "unexecuted_exit_intent_count": intent_count,
            "pending_exit_details_status": "known" if intents_known else "unknown",
        },
    }


def load_pinned_legacy_simulator(root: Path = ROOT) -> tuple[Any, str]:
    """Load the reviewed old simulator bytes from the pinned local git object."""
    root = root.resolve()
    try:
        source = subprocess.check_output(
            ["git", "--no-lazy-fetch", "show", f"{OLD_SIMULATOR_REV}:{OLD_SIMULATOR_PATH}"],
            cwd=root,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("R804 cannot read the pinned legacy matcher") from exc
    digest = hashlib.sha256(source).hexdigest()
    if digest != OLD_SIMULATOR_SHA256:
        raise RuntimeError("R804 pinned legacy matcher SHA-256 mismatch")
    name = "tivelo_backtest.legacy._r804_pinned_simulator"
    spec = importlib.util.spec_from_loader(name, loader=None)
    if spec is None:
        raise RuntimeError("R804 cannot construct pinned matcher module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        exec(compile(source, f"{OLD_SIMULATOR_REV}:{OLD_SIMULATOR_PATH}", "exec"), module.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module, digest


@contextmanager
def use_simulator_class(simulator_class: type, *, engine_module: Any | None = None) -> Iterator[None]:
    """Temporarily select one matcher class; always restore the current class."""
    if engine_module is None:
        from app.backtest import engine as engine_module
    previous = engine_module.LegacySimulator
    engine_module.LegacySimulator = simulator_class
    try:
        yield
    finally:
        engine_module.LegacySimulator = previous

