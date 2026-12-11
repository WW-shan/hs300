#!/usr/bin/env python3
"""R666B: resolve frozen R666A inherited calls through the R665 namespace.

R666A retained R666's logical-column adapter but called replay, daily-excess
and condition statistics on the immediate R666 wrapper instead of its R665
base. It failed during preflight before replay, statistics or publication.
This recovery preserves R666A's loader, state, labels, controls, windows and
selection, adds recovery lineage, and resolves those inherited calls on R665.
No formal run, result, ledger record, active version or execution output is
created by the design-check path.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r666_etf_share_state_stats as etf_stats  # noqa: E402
import research_r666_etf_share_state_screen as r666  # noqa: E402
import research_r666a_etf_share_state_recovery as recovery  # noqa: E402

base = recovery.base.base  # frozen R665 execution/statistics namespace

from app.factor_research.extended_parameter_data import (  # noqa: E402
    load_existing_ext_factors,
)

RESEARCH_ID = "R666B"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r666b_etf_share_state_recovery.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r666b_etf_share_state_screen_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r666b_etf_share_state_screen_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
R666A_PREREG_PATH = ROOT / recovery.RESEARCH_PREREGISTRATION
R666A_ATTEMPT_PATH = ROOT / "data/factor_research/research/r666a_etf_share_state_screen_attempt.json"
EXPECTED_R666A_PREREGISTRATION_SHA256 = (
    "1340ed6a8eaf8e970a498bcd278541b8e238d2077d415ead94632e7f366e42bf"
)
EXPECTED_R666A_RUNNER_SHA256 = "6ef56b82d6a968d905591a6d6cd895038efe80b73906f8f5c2acb6fdc072b267"
MARKET_ALIASES = tuple(r666.MARKET_FIELDS)


def _frozen_r666a_preregistration() -> Any:
    prereg_sha = base.verify_sidecar(R666A_PREREG_PATH)
    runner_sha = base.sha256(ROOT / recovery.RUNNER)
    if prereg_sha != EXPECTED_R666A_PREREGISTRATION_SHA256:
        raise RuntimeError("R666B frozen R666A preregistration hash changed")
    if runner_sha != EXPECTED_R666A_RUNNER_SHA256:
        raise RuntimeError("R666B frozen R666A runner hash changed")
    frozen = base.ResearchPreregistration.model_validate_json(R666A_PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != EXPECTED_R666A_RUNNER_SHA256:
        raise RuntimeError("R666B frozen R666A preregistration runner binding changed")
    return frozen


def _load_failed_attempt() -> dict[str, Any]:
    base.verify_sidecar(R666A_ATTEMPT_PATH)
    _frozen_r666a_preregistration()
    attempt = json.loads(R666A_ATTEMPT_PATH.read_text(encoding="utf-8"))
    if attempt.get("research_id") != "R666A":
        raise RuntimeError("R666B failed-attempt research id changed")
    if attempt.get("attempted_preregistration") != recovery.RESEARCH_PREREGISTRATION:
        raise RuntimeError("R666B failed-attempt preregistration changed")
    status = str(attempt.get("status") or "")
    if not (status.startswith("attempt_") and status.endswith("_failed_before_result_publication")):
        raise RuntimeError("R666B predecessor did not fail before result publication")
    impact = attempt.get("impact") or {}
    required_false = {
        "conditional_statistics_computed",
        "orders_generated",
        "production_enabled",
        "result_published",
    }
    if any(impact.get(key) is not False for key in required_false):
        raise RuntimeError("R666B failed-attempt impact is not pre-result")
    if impact.get("new_formal_runs") != 0 or impact.get("active_version") is not None:
        raise RuntimeError("R666B failed-attempt formal/active state changed")
    if impact.get("readonly_replay_completed") is not False:
        raise RuntimeError("R666B failed-attempt replay boundary changed")
    if attempt.get("attempted_preregistration_sha256") != (EXPECTED_R666A_PREREGISTRATION_SHA256):
        raise RuntimeError("R666B failed-attempt preregistration hash changed")
    if attempt.get("attempted_runner_sha256") != EXPECTED_R666A_RUNNER_SHA256:
        raise RuntimeError("R666B failed-attempt runner hash changed")
    if recovery.RESULT_PATH.exists() or recovery.MARKDOWN_PATH.exists():
        raise RuntimeError("R666B predecessor result was published")
    return attempt


def _recovery_lineage() -> dict[str, Any]:
    attempt = _load_failed_attempt()
    return {
        "predecessor_research_id": "R666A",
        "predecessor_preregistration": recovery.RESEARCH_PREREGISTRATION,
        "predecessor_preregistration_sha256": base.verify_sidecar(R666A_PREREG_PATH),
        "predecessor_runner": recovery.RUNNER,
        "predecessor_runner_sha256": base.sha256(ROOT / recovery.RUNNER),
        "failed_attempt": str(R666A_ATTEMPT_PATH.relative_to(ROOT)),
        "failed_attempt_sha256": base.verify_sidecar(R666A_ATTEMPT_PATH),
        "failure_stage": attempt["stage"],
        "result_published": False,
        "conditional_statistics_computed_by_predecessor": False,
        "readonly_replay_completed_by_predecessor": False,
        "design_unchanged": True,
        "statistics_helper_unchanged": True,
        "correction": "resolve inherited replay and statistics entry points through the frozen R665 namespace",
        "new_formal_runs": 0,
        "original_r666_recovery": _frozen_r666a_preregistration().parameters["recovery_lineage"],
    }


def _bound_helpers(frozen: Any) -> dict[str, Any]:
    helpers = frozen.parameters["bound_research_helpers"]
    if not isinstance(helpers, dict) or not helpers:
        raise RuntimeError("R666 frozen helper bindings are missing")
    corrected: dict[str, Any] = {}
    for path, binding in helpers.items():
        if not isinstance(binding, dict) or not binding.get("sha256"):
            raise RuntimeError(f"R666 frozen helper binding is invalid: {path}")
        if binding["sha256"] != base.sha256(ROOT / path):
            raise RuntimeError(f"R666 frozen helper bytes changed: {path}")
        corrected[path] = {**binding, "owner_research_id": RESEARCH_ID}
    return corrected


def _preregistration_payload() -> dict[str, Any]:
    payload = r666._preregistration_payload()
    frozen = _frozen_r666a_preregistration()
    lineage = _recovery_lineage()
    payload.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=base.sha256(Path(__file__).resolve()),
    )
    payload["parameters"]["bound_research_helpers"] = _bound_helpers(frozen)
    payload["parameters"]["recovery_lineage"] = lineage
    payload["input_hashes"] = dict(frozen.input_hashes)
    payload["input_hashes"].update(
        r666a_preregistration=lineage["predecessor_preregistration_sha256"],
        r666a_runner=lineage["predecessor_runner_sha256"],
        r666a_failed_attempt=lineage["failed_attempt_sha256"],
    )
    base.ResearchPreregistration.model_validate(payload)
    return payload


def freeze_preregistration() -> Path:
    if PREREG_PATH.exists() or PREREG_PATH.with_name(PREREG_PATH.name + ".sha256").exists():
        raise FileExistsError(f"R666B preregistration already exists: {PREREG_PATH}")
    payload = _preregistration_payload()
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_preregistration() -> dict[str, Any]:
    prereg_hash = base.verify_sidecar(PREREG_PATH)
    prereg = base.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R666B runner changed after preregistration")
    lineage = _recovery_lineage()
    if prereg.parameters.get("recovery_lineage") != lineage:
        raise RuntimeError("R666B recovery lineage changed")

    frozen = base.ResearchPreregistration.model_validate_json(R666A_PREREG_PATH.read_bytes())
    for key, value in frozen.input_hashes.items():
        if prereg.input_hashes.get(key) != value:
            raise RuntimeError(f"R666B input binding changed: {key}")
    recovery_inputs = {
        "r666a_preregistration": lineage["predecessor_preregistration_sha256"],
        "r666a_runner": lineage["predecessor_runner_sha256"],
        "r666a_failed_attempt": lineage["failed_attempt_sha256"],
    }
    if any(prereg.input_hashes.get(key) != value for key, value in recovery_inputs.items()):
        raise RuntimeError("R666B recovery input binding changed")

    for name, value in r666.scientific_design().items():
        if prereg.parameters.get(name) != value:
            raise RuntimeError(f"R666B frozen design changed: {name}")
    comparisons = {
        "sample": frozen.sample,
        "execution": frozen.execution,
        "gates": frozen.gates,
        "falsification_checks": frozen.falsification_checks,
        "output_policy": frozen.output_policy,
    }
    for name, value in comparisons.items():
        if getattr(prereg, name) != value:
            raise RuntimeError(f"R666B frozen envelope changed: {name}")
    if prereg.parameters.get("extension_data") != frozen.parameters.get("extension_data"):
        raise RuntimeError("R666B extension data binding changed")
    if prereg.parameters.get("source") != frozen.parameters.get("source"):
        raise RuntimeError("R666B source binding changed")

    helpers = prereg.parameters.get("bound_research_helpers") or {}
    if set(helpers) != set(frozen.parameters.get("bound_research_helpers") or {}):
        raise RuntimeError("R666B bound helper set changed")
    for path, binding in helpers.items():
        if not isinstance(binding, dict) or binding.get("owner_research_id") != RESEARCH_ID:
            raise RuntimeError(f"R666B helper owner changed: {path}")
        if binding.get("sha256") != base.sha256(ROOT / path):
            raise RuntimeError(f"R666B bound helper hash changed: {path}")
    return {"preregistration": prereg, "preregistration_sha256": prereg_hash}


def _load_macro(dates: list[Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    wide = load_existing_ext_factors(
        ROOT / "data", r666.MARKET_FIELDS, dataset_id=base.DATASET_ID
    )
    collapsed = [
        etf_stats.collapse_market_factor_rows(
            wide.select("date", pl.col(name)).to_dicts(), name
        )
        for name in MARKET_ALIASES
    ]
    frame = pl.DataFrame(collapsed[0])
    for other in collapsed[1:]:
        frame = frame.join(pl.DataFrame(other), on="date", how="inner")
    if not frame.is_empty() and frame["date"].max() > base.CUTOFF:
        raise RuntimeError("R666B macro data is empty or exceeds cutoff")
    joined = pl.DataFrame({"date": dates}).join(frame, on="date", how="left")
    if joined.height != len(dates):
        raise RuntimeError("R666B macro join changed session count")
    missing = {name: 0 for name in MARKET_ALIASES}
    rows: list[dict[str, Any]] = []
    for row in joined.iter_rows(named=True):
        for name in MARKET_ALIASES:
            value = row[name]
            if value is None:
                missing[name] += 1
            elif isinstance(value, bool) or not base.math.isfinite(float(value)):
                raise RuntimeError(f"R666B nonfinite/boolean macro value: {name}")
        rows.append(row)
    runs: list[int] = []
    current = 0
    previous: float | None = None
    for row in rows:
        value = row["etf_share"]
        if value is None:
            if current:
                runs.append(current)
            current = 0
        else:
            current = current + 1 if value == previous else 1
        previous = value
    if current:
        runs.append(current)
    states = base._stats().rolling_t1_state(dates, [row["etf_share"] for row in rows])
    persistence = etf_stats.persistence_and_staleness(
        dates, [row["etf_share"] for row in rows], states
    )
    return rows, {
        "session_count": len(dates),
        "missing_by_field": missing,
        "etf_coverage_ratio": (len(dates) - missing["etf_share"]) / len(dates),
        "complete_unchanged_runs": {
            "count": len(runs),
            "max": max(runs, default=0),
            "median": float(sorted(runs)[len(runs) // 2]) if runs else None,
            "latest": runs[-1] if runs else 0,
            "distinct_values": len(
                {row["etf_share"] for row in rows if row["etf_share"] is not None}
            ),
        },
        "state_known_count": sum(row["high"] is not None for row in states),
        "state_unknown_count": sum(row["high"] is None for row in states),
        "state_switch_count": sum(
            1
            for index in range(1, len(states))
            if states[index - 1]["high"] is not None
            and states[index]["high"] is not None
            and states[index - 1]["high"] != states[index]["high"]
        ),
        "persistence": persistence,
        "independent_monthly_observation_claim": False,
        "publication_vintage_available": False,
    }


def run_and_publish() -> dict[str, Any]:
    binding = _verify_preregistration()
    replay = base._replay_baseline()
    dates, excess = base._daily_excess(replay["curve"], replay["benchmark"])
    macro, coverage = _load_macro(dates)
    statistical_macro = [{**row, "credit": row["etf_share"]} for row in macro]
    statistics = {
        window: {
            str(horizon): base.evaluate_condition(
                dates, excess, statistical_macro, horizon=horizon, start=start, end=end
            )
            for horizon in base.HORIZONS
        }
        for window, (start, end) in base.WINDOWS.items()
    }
    disposition = base._train_disposition(statistics)
    metrics = {
        "design": r666.scientific_design(),
        "recovery_lineage": _recovery_lineage(),
        "source": {
            "manifest": base._manifest_record(),
            "replay": {
                key: value for key, value in replay.items() if key not in {"curve", "benchmark"}
            },
            "daily_excess_sha256": base.canonical_sha256(
                [[day.isoformat(), value] for day, value in zip(dates, excess, strict=True)]
            ),
            "daily_excess_sessions": len(dates),
        },
        "extension_data": binding["preregistration"].parameters["extension_data"],
        "coverage_and_staleness": coverage,
        "statistics": statistics,
        "disposition": disposition,
        "standard_validation": base.standard_validation_receipt(),
    }
    result = base.ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": base.sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": base.datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": disposition["conclusion"],
            "gate_results": {
                "source_manifest_valid": True,
                "readonly_replay_exact": True,
                "new_formal_runs": 0,
                "selection_scope": "train_only",
                "train_supported_for_watch_only": disposition["train_supported_for_watch_only"],
                "followup_authorized": False,
                "formal_evidence": None,
                "active_version": None,
            },
            "metrics": metrics,
            "source_result_hashes": [base.verify_sidecar(base.R659A_RESULT_PATH)],
            "formal_evidence": None,
            "known_limits": r666.known_limits(),
            "negative_knowledge": []
            if disposition["train_supported_for_watch_only"]
            else [
                "ETF share state did not establish the frozen train-only conditional and controlled support; retain without reverse, threshold, or share-horizon suffix."
            ],
            "output_policy": base.output_policy(),
        }
    )
    published = base.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=r666._markdown(metrics, result.conclusion),
        operation="r666b_etf_share_state_screen_published",
    )
    return {
        "research_id": RESEARCH_ID,
        "conclusion": result.conclusion,
        "disposition": disposition,
        "result_path": str(published.result_path.relative_to(ROOT)),
        "result_sha256": published.result_sha256,
        "markdown_sha256": published.markdown_sha256,
        "ledger_record_id": published.ledger_record_id,
        "new_formal_runs": 0,
        "output_policy": base.output_policy(),
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--design-check", action="store_true")
    mode.add_argument("--freeze-preregistration", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--run-and-publish", action="store_true")
    args = parser.parse_args()
    if not args.design_check:
        _load_failed_attempt()
    if args.design_check:
        print(json.dumps(_preregistration_payload(), ensure_ascii=False, indent=2))
    elif args.freeze_preregistration:
        path = freeze_preregistration()
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": base.verify_sidecar(path),
                },
                indent=2,
            )
        )
    elif args.preflight:
        binding = _verify_preregistration()
        replay = base._replay_baseline()
        dates, excess = base._daily_excess(replay["curve"], replay["benchmark"])
        print(
            json.dumps(
                {
                    "preregistration_sha256": binding["preregistration_sha256"],
                    "replay": {
                        key: value
                        for key, value in replay.items()
                        if key not in {"curve", "benchmark"}
                    },
                    "daily_excess_sessions": len(dates),
                    "daily_excess_sha256": base.canonical_sha256(
                        [[str(day), value] for day, value in zip(dates, excess, strict=True)]
                    ),
                    "output_policy": base.output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(json.dumps(run_and_publish(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
