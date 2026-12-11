#!/usr/bin/env python3
"""R666C: retain R666's statistical design with typed macro loading.

R666 used physical instead of logical loader aliases, R666A used the wrong
inherited replay namespace, and R666B inferred integer macro columns before
later floats. This final recovery only resolves those execution adapters.
It creates no new formal backtest, active version, order or scheduled work.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r665_credit_state_screen as base  # noqa: E402
import research_r666_etf_share_state_screen as r666  # noqa: E402
import research_r666_etf_share_state_stats as etf_stats  # noqa: E402
import research_r666b_etf_share_state_recovery as r666b  # noqa: E402

from app.factor_research.extended_parameter_data import (  # noqa: E402
    load_existing_ext_factors,
)

RESEARCH_ID = "R666C"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r666c_etf_share_state_recovery.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r666c_etf_share_state_screen_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r666c_etf_share_state_screen_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
R666B_PREREG_PATH = ROOT / r666b.RESEARCH_PREREGISTRATION
R666B_ATTEMPT_PATH = ROOT / "data/factor_research/research/r666b_etf_share_state_screen_attempt.json"
EXPECTED_R666B_PREREGISTRATION_SHA256 = (
    "d050ff8c2bcba3c39845adbbecba8c8f636b80916f84d263bb77a575b7e2729b"
)
EXPECTED_R666B_RUNNER_SHA256 = (
    "229307fc152ad82e3e51968ba760ef6fb7cb9d05cfa7383368c303c6c8a23454"
)


def _load_failed_attempt() -> dict[str, Any]:
    base.verify_sidecar(R666B_PREREG_PATH)
    attempt = json.loads(R666B_ATTEMPT_PATH.read_text(encoding="utf-8"))
    assert base.verify_sidecar(R666B_ATTEMPT_PATH) == (
        "e6c703836f4bdd188f1ccd95c735c5fe4719adf99f225a700b1180096972d707"
    )
    assert attempt["research_id"] == "R666B"
    assert attempt["attempted_preregistration"] == r666b.RESEARCH_PREREGISTRATION
    assert attempt["attempted_preregistration_sha256"] == (
        EXPECTED_R666B_PREREGISTRATION_SHA256
    )
    assert attempt["attempted_runner_sha256"] == EXPECTED_R666B_RUNNER_SHA256
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["impact"]["result_published"] is False
    assert attempt["impact"]["conditional_statistics_computed"] is False
    assert attempt["impact"]["new_formal_runs"] == 0
    assert attempt["impact"]["active_version"] is None
    assert attempt["impact"]["readonly_replay_completed"] is True
    assert not r666b.RESULT_PATH.exists()
    assert not r666b.MARKDOWN_PATH.exists()
    return attempt


def _recovery_lineage() -> dict[str, Any]:
    attempt = _load_failed_attempt()
    return {
        "predecessor_research_id": "R666B",
        "predecessor_preregistration": r666b.RESEARCH_PREREGISTRATION,
        "predecessor_preregistration_sha256": base.verify_sidecar(R666B_PREREG_PATH),
        "predecessor_runner": r666b.RUNNER,
        "predecessor_runner_sha256": EXPECTED_R666B_RUNNER_SHA256,
        "failed_attempt": str(R666B_ATTEMPT_PATH.relative_to(ROOT)),
        "failed_attempt_sha256": base.verify_sidecar(R666B_ATTEMPT_PATH),
        "failure_stage": attempt["stage"],
        "result_published": False,
        "conditional_statistics_computed_by_predecessor": False,
        "readonly_replay_completed_by_predecessor": True,
        "design_unchanged": True,
        "statistics_helper_unchanged": True,
        "correction": "construct collapsed macro frames with explicit Date and Float64 schema; missing values remain null",
        "new_formal_runs": 0,
        "r666_r666a_recovery": r666b._recovery_lineage(),
    }


def _preregistration_payload() -> dict[str, Any]:
    payload = r666b._preregistration_payload()
    frozen = base.ResearchPreregistration.model_validate_json(R666B_PREREG_PATH.read_bytes())
    lineage = _recovery_lineage()
    payload.update(
        research_id=RESEARCH_ID,
        runner=RUNNER,
        runner_sha256=base.sha256(Path(__file__).resolve()),
    )
    payload["parameters"]["recovery_lineage"] = lineage
    payload["input_hashes"].update(
        r666b_preregistration=lineage["predecessor_preregistration_sha256"],
        r666b_runner=lineage["predecessor_runner_sha256"],
        r666b_failed_attempt=lineage["failed_attempt_sha256"],
    )
    for binding in payload["parameters"]["bound_research_helpers"].values():
        binding["owner_research_id"] = RESEARCH_ID
    for key, value in frozen.input_hashes.items():
        assert payload["input_hashes"][key] == value
    for name, value in r666.scientific_design().items():
        assert payload["parameters"][name] == value
    assert payload["parameters"]["extension_data"] == frozen.parameters["extension_data"]
    assert payload["parameters"]["source"] == frozen.parameters["source"]
    assert payload["sample"] == frozen.sample
    assert base.ResearchPreregistration.model_validate(payload).execution == frozen.execution
    assert base.ResearchPreregistration.model_validate(payload).gates == frozen.gates
    assert payload["falsification_checks"] == frozen.falsification_checks
    base.ResearchPreregistration.model_validate(payload)
    return payload


def freeze_preregistration() -> Path:
    if PREREG_PATH.exists() or PREREG_PATH.with_name(PREREG_PATH.name + ".sha256").exists():
        raise FileExistsError(f"R666C preregistration already exists: {PREREG_PATH}")
    payload = _preregistration_payload()
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_preregistration() -> dict[str, Any]:
    prereg_hash = base.verify_sidecar(PREREG_PATH)
    prereg = base.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R666C runner changed after preregistration")
    if prereg.parameters["recovery_lineage"] != _recovery_lineage():
        raise RuntimeError("R666C recovery lineage changed")
    expected = _preregistration_payload()
    for key, value in expected.input_hashes.items():
        if prereg.input_hashes.get(key) != value:
            raise RuntimeError(f"R666C input binding changed: {key}")
    for name, value in r666.scientific_design().items():
        if prereg.parameters.get(name) != value:
            raise RuntimeError(f"R666C frozen design changed: {name}")
    if prereg.parameters["extension_data"] != expected.parameters["extension_data"]:
        raise RuntimeError("R666C extension data binding changed")
    for path, binding in prereg.parameters["bound_research_helpers"].items():
        if binding["sha256"] != base.sha256(ROOT / path):
            raise RuntimeError(f"R666C bound helper changed: {path}")
        if binding["owner_research_id"] != RESEARCH_ID:
            raise RuntimeError(f"R666C helper owner changed: {path}")
    return {"preregistration": prereg, "preregistration_sha256": prereg_hash}


def _load_macro(dates: list[Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    wide = load_existing_ext_factors(
        ROOT / "data", r666.MARKET_FIELDS, dataset_id=base.DATASET_ID
    )
    collapsed = [
        etf_stats.collapse_market_factor_rows(
            wide.select("date", pl.col(name)).to_dicts(), name
        )
        for name in r666.MARKET_FIELDS
    ]
    by_date = {row["date"]: row for row in collapsed[0]}
    for name, other in zip(tuple(r666.MARKET_FIELDS)[1:], collapsed[1:], strict=True):
        for row in other:
            by_date[row["date"]][name] = row[name]
    frame = pl.DataFrame(
        [by_date[day] for day in sorted(by_date)],
        schema={"date": pl.Date, **{name: pl.Float64 for name in r666.MARKET_FIELDS}},
    )
    if frame.is_empty() or frame["date"].max() > base.CUTOFF:
        raise RuntimeError("R666C macro data is empty or exceeds cutoff")
    joined = pl.DataFrame({"date": dates}, schema={"date": pl.Date}).join(
        frame, on="date", how="left"
    )
    if joined.height != len(dates):
        raise RuntimeError("R666C macro join changed session count")
    missing = {name: 0 for name in r666.MARKET_FIELDS}
    rows: list[dict[str, Any]] = []
    for row in joined.iter_rows(named=True):
        for name in r666.MARKET_FIELDS:
            value = row[name]
            if value is None:
                missing[name] += 1
            elif isinstance(value, bool) or not base.math.isfinite(float(value)):
                raise RuntimeError(f"R666C nonfinite/boolean macro value: {name}")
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


def _markdown(metrics: dict[str, Any], conclusion: str) -> str:
    return r666._markdown(metrics, conclusion).replace(
        "# R666 ETF", "# R666C ETF", 1
    )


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
            "manifest": r666._manifest_record(),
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
        markdown=_markdown(metrics, result.conclusion),
        operation="r666c_etf_share_state_screen_published",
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
        print(json.dumps({
            "preregistration": str(path.relative_to(ROOT)),
            "preregistration_sha256": base.verify_sidecar(path),
        }, indent=2))
    elif args.preflight:
        binding = _verify_preregistration()
        replay = base._replay_baseline()
        dates, excess = base._daily_excess(replay["curve"], replay["benchmark"])
        macro, coverage = _load_macro(dates)
        print(json.dumps({
            "preregistration_sha256": binding["preregistration_sha256"],
            "replay": {key: value for key, value in replay.items() if key not in {"curve", "benchmark"}},
            "daily_excess_sessions": len(dates),
            "daily_excess_sha256": base.canonical_sha256(
                [[str(day), value] for day, value in zip(dates, excess, strict=True)]
            ),
            "macro_rows": len(macro),
            "coverage_and_staleness": coverage,
            "output_policy": base.output_policy(),
        }, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(run_and_publish(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
