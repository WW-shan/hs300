#!/usr/bin/env python3
"""Read historical R791/R792 trial evidence without starting or publishing a study."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import sys
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research/research"
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.ledger import ResearchLedger
from app.factor_research.research_contract import _read_verified_sidecar


def trial_rows(runs: Any) -> list[dict[str, Any]]:
    """Accept the legacy row list and R809's variant|window|cost indexed runs."""
    if runs is None:
        return []
    if not isinstance(runs, (dict, list)):
        raise TypeError("metrics.runs must be a list or a label mapping")
    rows = []
    for key, row in runs.items() if isinstance(runs, dict) else enumerate(runs):
        if not isinstance(row, dict):
            raise TypeError(f"metrics.runs[{key!r}] must be an object")
        if isinstance(runs, dict):
            fields = [row.get(name) for name in ("variant", "window", "cost")]
            if (
                not all(isinstance(field, str) and field for field in fields)
                or key != row.get("label")
                or key != "|".join(fields)
            ):
                raise ValueError(f"mismatched metrics.runs label {key!r}")
            profiles = row.get("profiles")
            if not isinstance(profiles, dict) or not isinstance(
                profiles.get("price_index_excess"), dict
            ):
                raise TypeError(f"metrics.runs[{key!r}] missing price_index_excess")
            profile = profiles["price_index_excess"]
            if "profile" in row and row["profile"] != profile:
                raise ValueError(f"ambiguous metrics.runs[{key!r}] profile")
            row = {**row, "profile": profile}
        profile = row.get("profile")
        if profile is not None and not isinstance(profile, dict):
            raise ValueError(f"invalid metrics.runs[{key!r}] profile")
        sharpe = (profile or {}).get("sharpe")
        if sharpe is not None and (type(sharpe) not in (int, float) or not math.isfinite(sharpe)):
            raise ValueError(f"invalid metrics.runs[{key!r}] Sharpe")
        rows.append(row)
    return rows


class TrialResultJSON:
    """Decode result schemas for the audit and isolated copies of the original readers."""

    dumps = staticmethod(json.dumps)

    @staticmethod
    def loads(raw: str | bytes) -> dict:
        try:
            payload = json.loads(raw)
            metrics = payload.get("metrics") or {}
            if "runs" in metrics:
                metrics["runs"] = trial_rows(metrics["runs"])
            return payload
        except (TypeError, ValueError) as exc:
            # The frozen readers discard ValueError. Invalid inputs must stop the audit.
            raise RuntimeError(f"invalid trial input: {exc}") from exc


def prefix_sha256(segments: Iterable[Path], count: int) -> str:
    digest = hashlib.sha256()
    seen = 0
    for segment in segments:
        with segment.open("rb") as stream:
            for line in stream:
                digest.update(line)
                seen += 1
                if seen == count:
                    return digest.hexdigest()
    raise ValueError(f"missing frozen prefix: {seen} records, expected {count}")


def _verified_study(stem: str) -> tuple[dict, dict]:
    prereg_hash, raw = _read_verified_sidecar(RESEARCH / f"{stem}_preregistration.json")
    prereg = json.loads(raw)
    _, raw = _read_verified_sidecar(RESEARCH / f"{stem}_result.json")
    result = json.loads(raw)
    runner = ROOT / "scripts" / f"research_{stem}.py"
    test = ROOT / "backend/tests" / f"test_research_{stem}.py"
    hashes = prereg["input_hashes"]
    study = stem.split("_", 1)[0]
    if not (
        result["preregistration_sha256"] == prereg_hash
        and result["runner"] == prereg["runner"] == runner.relative_to(ROOT).as_posix()
        and result["runner_sha256"]
        == prereg["runner_sha256"]
        == hashes[f"{study}_runner_sha256"]
        == hashlib.sha256(runner.read_bytes()).hexdigest()
        and hashes[f"{study}_test_sha256"] == hashlib.sha256(test.read_bytes()).hexdigest()
    ):
        raise ValueError(f"{study} frozen evidence mismatch")
    return prereg, result


def _result_bindings(records: Iterable) -> dict[str, set[str]]:
    bindings = defaultdict(set)
    for record in records:
        fingerprints = record.input_fingerprints
        for item in fingerprints.get("evidence_sha256") or []:
            bindings[item["path"]].add(item["sha256"].removeprefix("sha256:"))
        digest = fingerprints.get("result_sha256") or fingerprints.get("output_sha256")
        if digest:
            for ref in record.evidence_refs:
                if ref.get("path", "").endswith("result.json"):
                    bindings[ref["path"]].add(digest.removeprefix("sha256:"))
    return bindings


def _result_paths(data_dir: Path, bindings: dict[str, set[str]]) -> list[Path]:
    directory = Path("factor_research/research")
    paths = sorted((data_dir / directory).glob("*result.json"))
    required = {
        data_dir / name
        for name in bindings
        if Path(name).parent == directory and name.endswith("result.json")
    }
    missing = required.difference(paths)
    if missing:
        raise ValueError(f"missing ledger result files: {sorted(path.name for path in missing)}")
    return paths


def audit() -> dict[str, Any]:
    r791, _ = _verified_study("r791_multiple_testing_weight_robustness")
    _, raw = _read_verified_sidecar(RESEARCH / "r791_process_invalidation_2026-12-17.json")
    amendment = json.loads(raw)
    prereg, result = _verified_study("r792_post_hoc_multiple_testing_audit")
    params = prereg["parameters"]
    inputs = prereg["input_hashes"]
    if (
        amendment["amendment_type"] != "process_invalidation"
        or amendment["original"]["result_sha256"] != inputs["r791_result_sha256"]
        or amendment["original"]["runner_sha256"] != r791["runner_sha256"]
        or _read_verified_sidecar(RESEARCH / "r791_multiple_testing_weight_robustness_result.json")[
            0
        ]
        != inputs["r791_result_sha256"]
        or not params["post_hoc"]
        or not result["metrics"]["post_hoc"]
    ):
        raise ValueError("R791 invalidation or R792 post-hoc status mismatch")
    sequence = params["ledger_sequence"]
    registry_count = params["trial_counts_context"]["trial_registry_records"]
    ledger = ResearchLedger(DATA)
    registry = DATA / "factor_research/trials/records.jsonl"
    if prefix_sha256(ledger._segments(), sequence) != inputs["ledger_prefix_sha256"]:
        raise ValueError("R792 ledger prefix changed")
    if prefix_sha256([registry], registry_count) != inputs["trial_registry_sha256"]:
        raise ValueError("R792 registry prefix changed")
    records = ledger.records()
    historical = _result_bindings(records[:sequence])
    current = _result_bindings(records)
    frozen_values = {}
    factors = set()
    variants = set()
    current_values = {}
    # Preserve R792's filename order and last value per variant separately for
    # the two cutoffs. Later reuses of a variant cannot change the old family.
    for path in _result_paths(DATA, current):
        digest, raw = _read_verified_sidecar(path)
        metrics = TrialResultJSON.loads(raw).get("metrics") or {}
        rows = metrics.get("runs") or []
        points = (metrics.get("selection") or {}).get("points") or []
        if not rows and not points:
            continue
        name = path.relative_to(DATA).as_posix()
        if digest not in current.get(name, ()):
            raise ValueError(f"missing ledger binding for trial result: {name}")
        frozen = digest in historical.get(name, ())
        if frozen:
            for point in points:
                variant = point.get("variant") or point.get("parameter")
                if variant and variant != "static13_cq":
                    variants.add(str(variant))
                if point.get("factor_id"):
                    factors.add(str(point["factor_id"]))
        for row in rows:
            if frozen and row.get("variant") and row["variant"] not in {"control", "static13_cq"}:
                variants.add(str(row["variant"]))
            if row.get("window") != params["window"] or row.get("cost") != params["cost"]:
                continue
            variant = row.get("variant")
            sharpe = (row.get("profile") or {}).get("sharpe")
            if not variant or variant in {"control", "static13_cq"} or sharpe is None:
                continue
            current_values[variant] = sharpe / math.sqrt(252.0)
            if frozen:
                frozen_values[variant] = current_values[variant]
    frozen_hash = hashlib.sha256(
        json.dumps(
            frozen_values, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()
    counts = params["trial_counts_context"]
    if (
        len(factors) != counts["distinct_factor_ids"]
        or len(variants) != counts["distinct_candidate_variants"]
        or sequence != counts["research_ledger_records"]
        or counts != result["metrics"]["trial_counts_context"]
    ):
        raise ValueError("R792 trial count context changed")
    family = params["trial_family"]
    if (
        frozen_hash != params["trial_family_sha256"]
        or family != result["metrics"]["trial_family"]
        or frozen_values != family["sharpe_daily"]
        or sorted(frozen_values) != family["variants"]
        or len(frozen_values) != family["count"]
    ):
        raise ValueError("R792 frozen full/2x trial family changed")
    return {
        "r791": amendment["amendment_type"],
        "r792_post_hoc": {
            "ledger_sequence": sequence,
            "trial_registry_records": registry_count,
            "distinct_factor_ids": len(factors),
            "distinct_candidate_variants": len(variants),
            "trial_family_size": len(frozen_values),
            "trial_family_sha256": frozen_hash,
        },
        "current": {
            "ledger_sequence": len(records),
            "trial_family_size": len(current_values),
            "sigma_daily_sharpe": round(statistics.stdev(current_values.values()), 12),
        },
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
