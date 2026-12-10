from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r661a_full_library_incremental_screen.py"
PREREG = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "r661a_full_library_incremental_screen_preregistration.json"
)
RESULT = PREREG.with_name(
    PREREG.name.removesuffix("_preregistration.json") + "_result.json"
)
MARKDOWN = RESULT.with_suffix(".md")
AMENDMENT = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "r661_invalidation_amendment_2026-12-10.json"
)

AUCTION_FACTORS = {
    "ext_ext_auction_scan_auction_price",
    "ext_ext_auction_scan_auction_vol_ratio",
    "ext_ext_auction_scan_auction_volume",
    "ext_ext_auction_scan_open_gap_pct",
    "ext_ext_auction_scan_prev_close",
}


def _load_runner() -> Any:
    assert RUNNER.is_file(), f"missing R661A runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r661a_full_library_incremental_screen_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _weekdays(start: date, count: int) -> list[date]:
    out: list[date] = []
    current = start
    while len(out) < count:
        if current.weekday() < 5:
            out.append(current)
        current += timedelta(days=1)
    return out


def _row(
    factor_id: str,
    *,
    train_t: float = 2.0,
    coverage: float = 0.95,
    disposition: str = "weak_diagnostic",
    candidate_eligible: bool = True,
    axis: str | None = None,
    baseline_corr: float = 0.1,
) -> dict[str, Any]:
    return {
        "factor_id": factor_id,
        "train_partial_nw_t": train_t,
        "train_partial_directional_mean": 0.02,
        "train_partial_dates": 200,
        "coverage_ratio_full": coverage,
        "max_abs_baseline_corr": baseline_corr,
        "candidate_eligible": candidate_eligible,
        "axis": {"axis": axis} if axis else {},
        "orientation": {"selected_orientation": "declared_high", "selected_sign": 1},
        "disposition": disposition,
        "suggested_use": "retain",
        "partial_ic": {
            "selected": {
                "validation": {"directional_mean": -0.02},
                "recent": {"directional_mean": -0.01},
            }
        },
    }


def _payload_for_markdown(module: Any, candidate_count: int = 3) -> dict[str, Any]:
    factors: dict[str, dict[str, Any]] = {}
    for index in range(258):
        factor_id = f"f{index:03d}"
        factors[factor_id] = {
            "factor_id": factor_id,
            "disposition": "weak_diagnostic",
            "disposition_reason": "unit-test",
            "suggested_use": "retain",
            "orientation": {
                "selected_orientation": "declared_high",
                "selected_sign": 1,
                "original_train_partial_nw_t": 1.5,
                "reversed_train_partial_nw_t": -1.5,
            },
            "train_partial_nw_t": 1.5,
            "coverage_ratio_full": 0.95,
            "baseline_correlation": {"abs_mean_signed": 0.1},
        }
    candidates = []
    for rank in range(candidate_count):
        factor_id = f"f{255 + rank:03d}"
        disposition = "coverage_limited" if rank == 0 else "direct_candidate"
        factors[factor_id]["disposition"] = disposition
        candidates.append(
            {
                "rank": rank + 1,
                "factor_id": factor_id,
                "direction": "high",
                "selected_orientation": "declared_high",
                "train_partial_nw_t": 2.5 - rank,
                "train_partial_ic": 0.02,
                "validation_partial_ic": -0.002 if rank == 1 else 0.001,
                "recent_partial_ic": -0.003 if rank == 2 else 0.001,
                "coverage_full": 0.95,
                "max_abs_baseline_corr": 0.1,
                "disposition": disposition,
            }
        )
    counts = module.disposition_counts(factors.values())
    return {
        "schema_version": 1,
        "research_id": "R661A",
        "research_type": "statistical_screen",
        "runner": module.RUNNER,
        "runner_sha256": "a" * 64,
        "preregistration_sha256": "b" * 64,
        "factor_count": 258,
        "disposition_counts": counts,
        "candidates": candidates,
        "factor_table": list(factors.values()),
        "factors": factors,
        "negative_knowledge": [],
        "lookahead_audit": {
            "all_pass": True,
            "cutoff_binding_audit": {
                "kline_latest": "2026-11-05",
                "ext_latest": "2026-11-05",
            },
            "future_data_status_counts": {
                "clear": 198,
                "unknown": 60,
            },
            "candidate_data_integrity_pass": True,
            "known_forward_dependencies": {"fields": ["m1_m2_scissors_chg_1m"]},
            "static_definition_audit": {"pass": True},
            "prefix_invariance": {"pass": True},
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Statistical factor screen produces no portfolio path.",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "No portfolio parameters are searched.",
            },
        },
        "output_policy": module.strict_output_policy(),
        "cutoff": {"end": "2026-11-05"},
        "baseline": {},
        "universe": {},
        "panel_evidence": {},
        "known_limits": ["statistical screen only"],
        "metrics_summary": {},
    }


def _assert_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert sidecar.read_text(encoding="ascii") == f"{digest}  {path.name}\n"
    return digest


def test_identity_and_258_library_scope(use_portable_v8_config) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    specs = module.factor_specs()

    assert module.RESEARCH_ID == "R661A"
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RUNNER == "scripts/research_r661a_full_library_incremental_screen.py"
    assert date(2026, 11, 5) == module.CUTOFF
    assert len(specs) == 258


def test_limit_up_counts_are_computable_and_only_auction_scan_is_missing() -> None:
    module = _load_runner()
    specs = module.factor_specs()
    availability = module.dependency_availability(ROOT)

    assert specs["limit_up_count_20d"]["computable"] is True
    assert specs["limit_up_count_60d"]["computable"] is True
    assert "consecutive_limit_ups" in module.RAW_PRICE_COLUMNS
    assert set(availability["missing_by_factor"]) == AUCTION_FACTORS
    for factor_id in AUCTION_FACTORS:
        details = availability["missing_by_factor"][factor_id]
        assert details["reason"] == "only_post_cutoff_partition_no_historical_prefix"
        assert details["available_dates"]
        assert all(date.fromisoformat(value) > module.CUTOFF for value in details["available_dates"])


def test_coverage_limited_remains_primary_through_selection_and_state_assignment() -> None:
    module = _load_runner()
    rows = {
        "covered_high": _row(
            "covered_high",
            train_t=2.5,
            coverage=0.60,
            disposition="coverage_limited",
            axis="shared",
        ),
        "covered_peer": _row(
            "covered_peer",
            train_t=2.0,
            coverage=0.65,
            disposition="coverage_limited",
            axis="shared",
        ),
    }
    selected, decisions = module.select_candidates(rows, correlation=None)
    module._assign_state_candidates(rows)

    assert selected == ["covered_high"]
    assert decisions["covered_high"]["disposition"] == "coverage_limited"
    assert decisions["covered_high"]["candidate_rank"] == 1
    assert decisions["covered_peer"]["disposition"] == "coverage_limited"
    assert decisions["covered_peer"]["candidate_decision"] == "redundant"
    assert rows["covered_peer"]["disposition"] == "coverage_limited"

    assert module.classify_coverage(
        {
            "factor_non_null_ratio": 1.0,
            "valid_dates": 0,
            "minimum_cross_section": 0,
        }
    ) == "weak_diagnostic"


def test_statistical_pass_incremental_factors_are_prior_components_not_candidates(
    use_portable_v8_config,
) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    specs = module.factor_specs()
    availability = module.dependency_availability(ROOT)
    table = {row["factor_id"]: row for row in module.initial_disposition_table(specs, availability)}

    for factor_id in (
        "inventory_turnover_improvement_yoy",
        "amihud_20d",
    ):
        spec = specs[factor_id]
        assert spec["prior_research"]["incremental_status"] == "statistical_pass"
        assert table[factor_id]["candidate_eligible"] is False

    assert table["amihud_20d"]["disposition"] == "already_tested_component"
    assert table["inventory_turnover_improvement_yoy"]["disposition"] == (
        "already_tested_component"
    )
    assert specs["inventory_turnover_improvement_yoy"]["prior_research"][
        "incremental_status"
    ] == "statistical_pass"


def test_label_end_purges_cross_boundary_train_labels() -> None:
    module = _load_runner()
    raw_ic = pl.DataFrame(
        {
            "date": [date(2024, 12, 20), date(2024, 12, 27)],
            "label_end": [date(2024, 12, 27), date(2025, 1, 3)],
            "n": [35, 35],
            "ic": [0.1, 0.2],
        }
    )
    stats = module._raw_ic_window_stats(
        raw_ic, 1, module.TRAIN_START, module.TRAIN_END
    )
    assert stats is not None
    assert stats["n_dates"] == 1
    assert stats["label_end_max"] == "2024-12-27"


def test_partial_window_applies_label_end_purge_before_stats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_runner()
    captured: dict[str, Any] = {}
    base = module._r634a()

    def fake_stats(frame, sign, begin, finish):
        captured["dates"] = frame["date"].to_list()
        captured["label_end"] = frame["label_end"].to_list()
        captured["sign"] = sign
        captured["window"] = (begin, finish)
        return {"n_dates": frame.height}

    monkeypatch.setattr(base, "_partial_window_stats", fake_stats)
    partial = pl.DataFrame(
        {
            "date": [date(2024, 12, 20), date(2024, 12, 27)],
            "label_end": [date(2024, 12, 27), date(2025, 1, 3)],
            "n": [35, 35],
            "partial": [0.1, 0.2],
        }
    )

    result = module._partial_window_stats_purged(
        partial, 1, module.TRAIN_START, module.TRAIN_END
    )

    assert result == {"n_dates": 1}
    assert captured["dates"] == [date(2024, 12, 20)]
    assert captured["label_end"] == [date(2024, 12, 27)]
    assert captured["window"] == (module.TRAIN_START, module.TRAIN_END)


def test_state_candidate_is_posthoc_and_cannot_change_candidate_list() -> None:
    module = _load_runner()
    rows = {
        "to_state": _row(
            "to_state",
            train_t=1.0,
            disposition="weak_diagnostic",
            candidate_eligible=False,
        ),
        "direct": _row("direct", train_t=2.0, disposition="weak_diagnostic"),
    }
    selected_before, _ = module.select_candidates(rows, correlation=None)
    module._assign_state_candidates(rows)
    selected_after, _ = module.select_candidates(rows, correlation=None)

    assert rows["to_state"]["disposition"] == "state_candidate"
    assert rows["to_state"]["used_for_candidate_selection"] is False
    assert rows["to_state"]["posthoc_validation_recent_only"] is True
    assert selected_before == selected_after


def test_industry_axes_are_not_broadly_collapsed_to_industry_cash_quality(
    use_portable_v8_config,
) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    specs = module.factor_specs()

    assert specs["ext_alt_hs300_industry_mom_20d"]["axis"] == {"axis": "industry_momentum"}
    assert specs["ext_alt_hs300_industry_mom_60d"]["axis"] == {"axis": "industry_momentum"}
    assert specs["ext_alt_hs300_industry_rps_20d"]["axis"] == {"axis": "industry_rps"}
    assert specs["ext_alt_hs300_industry_breadth_20d"]["axis"] == {"axis": "industry_breadth"}
    assert specs["ext_alt_hs300_stock_rel_industry_20d"]["axis"] == {
        "axis": "stock_relative_industry"
    }
    for factor_id in (
        "ext_alt_hs300_industry_mom_20d",
        "ext_alt_hs300_industry_mom_60d",
        "ext_alt_hs300_industry_rps_20d",
        "ext_alt_hs300_industry_breadth_20d",
        "ext_alt_hs300_stock_rel_industry_20d",
    ):
        assert "peer_to" not in specs[factor_id]["axis"]


def test_prereg_selection_text_matches_two_stage_algorithm(use_portable_v8_config) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    design = module.scientific_design()
    protocol = design["selection_protocol"]

    assert protocol["stage_1"].startswith("train-only t/info/coverage/baseline-corr")
    assert protocol["stage_2"].startswith("scan ranked factors and prune pairwise")
    assert protocol["candidate_correlation_used_in_initial_sort"] is False
    assert design["label_protocol"]["purge_rule"] == "label_end <= window_end"
    assert design["label_protocol"]["label_horizon_trading_days"] == 5


def test_envelope_conclusion_uses_candidate_disposition_semantics() -> None:
    module = _load_runner()

    assert module.envelope_conclusion({"candidates": []}) == "inconclusive"
    assert module.envelope_conclusion(
        {"candidates": [{"disposition": "coverage_limited"}]}
    ) == "watch_only"
    assert module.envelope_conclusion(
        {
            "candidates": [
                {"disposition": "coverage_limited"},
                {"disposition": "direct_candidate"},
            ]
        }
    ) == "admitted_for_research"


def test_data_integrity_counts_unknowns_and_gates_candidates(use_portable_v8_config) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    specs = module.factor_specs()
    summary = module.data_integrity_summary(
        specs, ["ext_alt_hs300_capex_intensity_low"]
    )

    assert summary["future_data_status_counts"]["clear"] == 198
    assert summary["future_data_status_counts"]["unknown"] == 60
    assert summary["candidate_data_integrity_pass"] is False
    assert summary["candidate_unknown_ids"] == ["ext_alt_hs300_capex_intensity_low"]

    clean = module.data_integrity_summary(specs, ["inventory_turnover_improvement_yoy"])
    assert clean["candidate_data_integrity_pass"] is True


def test_markdown_discloses_validation_recent_and_posthoc_state_language() -> None:
    module = _load_runner()
    payload = _payload_for_markdown(module, candidate_count=3)
    markdown = module.render_markdown(payload)
    complete = markdown.split("## 完整处置表", 1)[1]
    rows = [line for line in complete.splitlines() if line.startswith("| `")]

    assert len(rows) == 258
    assert "validation partial IC" in markdown
    assert "recent partial IC" in markdown
    assert "state_candidate 是 posthoc 负知识" in markdown
    assert "不代表已验证 state alpha" in markdown
    assert "`active_version`: `None`" in markdown


def test_invalidation_amendment_binds_original_r661_and_replacement() -> None:
    assert AMENDMENT.is_file(), "missing R661 invalidation amendment"
    digest = _assert_sidecar(AMENDMENT)
    payload = json.loads(AMENDMENT.read_text(encoding="utf-8"))

    original = payload["original"]
    assert original["preregistration_sha256"] == (
        "b64f9507dad570be1eb2cabe18f753502ac68ccc2451aa5154cb7188f4f47fbb"
    )
    assert original["result_sha256"] == (
        "a055fc85ea985e6f9ac90aebab036e882d89b7c810fc985a9d4ec47622d43ca8"
    )
    assert original["markdown_sha256"] == (
        "8d1d85aa688d4aeb3c66a29cdcd98f7f9e0ef159419857d10d2b727c1cd29468"
    )
    assert original["usable_for_r662"] is False
    assert payload["replacement"]["research_id"] == "R661A"
    assert payload["replacement"]["preregistration"].endswith(PREREG.name)
    assert payload["replacement"]["result"].endswith(RESULT.name)
    assert payload["replacement"]["markdown"].endswith(MARKDOWN.name)
    assert payload["declaration"]["supersedes_original"] is True
    assert digest == hashlib.sha256(AMENDMENT.read_bytes()).hexdigest()


def test_published_artifacts_sidecars_runner_prereg_ledger_and_no_overwrite() -> None:
    module = _load_runner()
    assert PREREG.is_file()
    assert RESULT.is_file()
    assert MARKDOWN.is_file()

    prereg_sha = _assert_sidecar(PREREG)
    result_sha = _assert_sidecar(RESULT)
    markdown_sha = _assert_sidecar(MARKDOWN)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    envelope = json.loads(RESULT.read_text(encoding="utf-8"))
    metrics = envelope["metrics"]

    assert prereg["runner"] == module.RUNNER
    assert prereg["runner_sha256"] == hashlib.sha256(RUNNER.read_bytes()).hexdigest()
    assert envelope["preregistration_sha256"] == prereg_sha
    assert envelope["runner"] == module.RUNNER
    assert envelope["research_type"] == "statistical_screen"
    assert envelope["formal_evidence"] is None
    assert envelope["output_policy"]["active_version"] is None
    assert metrics["factor_count"] == 258
    assert len(metrics["factors"]) == 258
    assert sum(metrics["disposition_counts"].values()) == 258
    assert set(metrics["factors"]) == {
        row["factor_id"] for row in json.loads(
            (ROOT / "data/factor_research/catalog/library_manifest_2026-12-03_v2.json").read_text()
        )["records"]
    }

    markdown = MARKDOWN.read_text(encoding="utf-8")
    complete = markdown.split("## 完整处置表", 1)[1]
    assert len([line for line in complete.splitlines() if line.startswith("| `")]) == 258
    candidate_ids = [row["factor_id"] for row in metrics["candidates"]]
    for factor_id in candidate_ids:
        assert f"`{factor_id}`" in markdown

    assert prereg["input_hashes"]["ext_v8_cutoff_timeseries_bound_end"] == "2026-11-05"
    assert "r659a_corrected_markdown" in prereg["input_hashes"]
    assert "r659a_markdown_correction" in prereg["input_hashes"]

    ledger_path = ROOT / "data" / "factor_research" / "ledger" / "records.jsonl"
    records = [json.loads(line) for line in ledger_path.read_text().splitlines() if line.strip()]
    match = [
        row
        for row in records
        if row.get("operation") == "r661a_full_library_incremental_screen_published"
        and row.get("input_fingerprints", {}).get("result_sha256") == result_sha
    ]
    assert len(match) == 1
    record = match[0]
    assert record["input_fingerprints"]["preregistration_sha256"] == prereg_sha
    assert record["input_fingerprints"]["markdown_sha256"].removeprefix("sha256:") == markdown_sha
    assert record["verdict"] in {"admitted_for_research", "watch_only", "inconclusive"}

    with pytest.raises(FileExistsError, match="refusing overwrite"):
        module._ensure_result_paths_available()


def test_ledger_supersedes_r661_and_binds_replacement() -> None:
    ledger_path = ROOT / "data" / "factor_research" / "ledger" / "records.jsonl"
    records = [json.loads(line) for line in ledger_path.read_text().splitlines() if line.strip()]
    original = next(
        row
        for row in records
        if row.get("operation") == "r661_full_library_incremental_screen_published"
    )
    replacement = next(
        row
        for row in records
        if row.get("operation") == "r661a_full_library_incremental_screen_published"
    )
    binding = [
        row
        for row in records
        if row.get("operation") == "r661_invalidation_supersedes_record"
    ]
    assert len(binding) == 1
    record = binding[0]
    assert record["supersedes_record_id"] == original["record_id"]
    assert record["verdict"] == "invalidated_for_r662_use"
    assert record["input_fingerprints"]["replacement_record_id"] == replacement["record_id"]
    assert record["input_fingerprints"]["r661_result_sha256"] == (
        "a055fc85ea985e6f9ac90aebab036e882d89b7c810fc985a9d4ec47622d43ca8"
    )
    assert record["input_fingerprints"]["r661a_result_sha256"] == (
        "972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
    )
    assert any(
        item.get("kind") == "research_supersession_amendment"
        for item in record["evidence_refs"]
    )


def test_prior_component_label_amendment_preserves_r632b_provenance() -> None:
    amendment = (
        ROOT
        / "data/factor_research/research/"
        "r661a_prior_component_label_amendment_2026-12-10.json"
    )
    _assert_sidecar(amendment)
    payload = json.loads(amendment.read_text(encoding="utf-8"))
    assert payload["counts"] == {
        "rows": 35,
        "r632b_prior_components": 25,
        "baseline_or_core_components": 10,
    }
    rows = {row["factor_id"]: row for row in payload["rows"]}
    assert rows["cf_fundamental_growth_quality"]["corrected_reason"] == "prior_component:R632B:reject"
    assert rows["ext_alt_hs300_dividend_yield"]["corrected_reason"] == (
        "prior_component:baseline_or_core_component"
    )
    ledger_path = ROOT / "data" / "factor_research" / "ledger" / "records.jsonl"
    records = [json.loads(line) for line in ledger_path.read_text().splitlines() if line.strip()]
    binding = [
        row
        for row in records
        if row.get("operation") == "r661a_prior_component_label_amendment_published"
    ]
    assert len(binding) == 1
    assert binding[0]["input_fingerprints"]["amendment_sha256"] == hashlib.sha256(
        amendment.read_bytes()
    ).hexdigest()


def test_auction_not_computable_evidence_is_digest_bound() -> None:
    amendment = (
        ROOT
        / "data/factor_research/research/"
        "r661a_auction_not_computable_evidence_2026-12-10.json"
    )
    _assert_sidecar(amendment)
    payload = json.loads(amendment.read_text(encoding="utf-8"))
    assert payload["research_cutoff"] == "2026-11-05"
    assert payload["auction_partition_count"] == 1
    assert payload["auction_partition_dates"] == ["2026-12-03"]
    assert payload["reason"] == "only_post_cutoff_partition_no_historical_prefix"
    assert len(payload["factor_ids"]) == 5

    ledger_path = ROOT / "data" / "factor_research" / "ledger" / "records.jsonl"
    records = [json.loads(line) for line in ledger_path.read_text().splitlines() if line.strip()]
    binding = [
        row
        for row in records
        if row.get("operation") == "r661a_auction_not_computable_evidence_published"
    ]
    assert len(binding) == 1
    assert binding[0]["input_fingerprints"]["auction_timeseries_tree_sha256"] == payload[
        "auction_timeseries_tree_sha256"
    ]
