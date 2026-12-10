from __future__ import annotations

import hashlib
import importlib.util
import json
import math
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r661_full_library_incremental_screen.py"

EXPECTED_NOT_COMPUTABLE = {
    "ext_ext_auction_scan_auction_price",
    "ext_ext_auction_scan_auction_vol_ratio",
    "ext_ext_auction_scan_auction_volume",
    "ext_ext_auction_scan_open_gap_pct",
    "ext_ext_auction_scan_prev_close",
    "limit_up_count_20d",
    "limit_up_count_60d",
}

EXPECTED_PRIOR_TESTED = {
    "uf_ep_roe_pb",
    "uf_cash_quality",
    "cf_liquidity_structure",
    "cf_short_term_risk_reversal",
    "uf_low_amount",
    "uf_low_amount_20",
    "uf_merton_dd",
    "uf_quality_value_defensive",
    "ext_alt_hs300_qvix_z_252",
    "ext_alt_hs300_market_breadth_above_ma20",
}


def _load_runner() -> Any:
    assert RUNNER.is_file(), f"missing R661 runner: {RUNNER}"
    spec = importlib.util.spec_from_file_location(
        "research_r661_full_library_incremental_screen_test", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _weekdays(start: date, count: int) -> list[date]:
    rows: list[date] = []
    current = start
    while len(rows) < count:
        if current.weekday() < 5:
            rows.append(current)
        current += timedelta(days=1)
    return rows


def _candidate_row(
    factor_id: str,
    *,
    train_t: float,
    train_ic: float = 0.03,
    train_dates: int = 200,
    coverage: float = 0.95,
    baseline_corr: float = 0.1,
    eligible: bool = True,
) -> dict[str, Any]:
    return {
        "factor_id": factor_id,
        "train_partial_nw_t": train_t,
        "train_partial_directional_mean": train_ic,
        "train_partial_dates": train_dates,
        "coverage_ratio_full": coverage,
        "max_abs_baseline_corr": baseline_corr,
        "candidate_eligible": eligible,
        "orientation_choice": "reversed" if train_t < 0 else "declared",
        "disposition": "weak_diagnostic",
        "suggested_use": "retain_for_diagnostic_review",
    }


def _payload_for_markdown(module: Any, *, candidate_count: int = 3) -> dict[str, Any]:
    factors: dict[str, dict[str, Any]] = {}
    categories = (
        ["not_computable"] * 7
        + ["already_tested_component"] * 10
        + ["coverage_limited"]
        + ["redundant"]
        + ["residual_candidate"]
        + ["state_candidate"] * 3
        + ["direct_candidate"] * candidate_count
    )
    categories += ["weak_diagnostic"] * (258 - len(categories))
    for index in range(258):
        factor_id = f"f{index:03d}"
        factors[factor_id] = {
            "factor_id": factor_id,
            "label": f"factor {index}",
            "disposition": categories[index],
            "disposition_reason": "unit-test disposition",
            "suggested_use": "retain_for_research_or_negative_knowledge",
            "orientation": {
                "original_sign": 1,
                "selected_sign": -1 if index == 0 else 1,
                "selected_orientation": "reversed" if index == 0 else "declared_high",
                "original_train_partial_nw_t": -1.5 if index == 0 else 1.5,
                "reversed_train_partial_nw_t": 1.5 if index == 0 else -1.5,
            },
            "train_partial_nw_t": 1.5,
            "coverage_ratio_full": 0.95,
            "baseline_correlation": {"abs_mean_signed": 0.1},
        }
    candidates = []
    for rank in range(candidate_count):
        factor_id = f"f{258 - candidate_count + rank:03d}"
        factors[factor_id]["disposition"] = "inverse_candidate" if rank == 0 else "direct_candidate"
        candidates.append(
            {
                "rank": rank + 1,
                "factor_id": factor_id,
                "direction": "low" if rank == 0 else "high",
                "selected_orientation": "reversed" if rank == 0 else "declared_high",
                "train_partial_nw_t": 2.5 - rank,
                "train_partial_ic": 0.02,
                "coverage_full": 0.95,
                "max_abs_baseline_corr": 0.1,
            }
        )
    counts = module.disposition_counts(factors.values())
    return {
        "schema_version": 1,
        "research_id": "R661",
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
                "reason": "No portfolio parameters are searched in R661.",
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


def test_identity_and_preregistration_contract_are_frozen() -> None:
    module = _load_runner()

    assert module.RESEARCH_ID == "R661"
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RUNNER == "scripts/research_r661_full_library_incremental_screen.py"
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "r661_full_library_incremental_screen_preregistration.json"
    )
    assert date(2026, 11, 5) == module.CUTOFF
    assert module.CUTOFF_EXT_DATASET == "alt_hs300_v8_cutoff_2026_11_05"
    assert module.BASELINE_SCORE_SHA256 == (
        "1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06"
    )
    assert module.FIXED_UNIVERSE_SYMBOLS_SHA256 == (
        "ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1"
    )


def test_all_258_dispositions_are_complete_248_plus_10(use_portable_v8_config) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    specs = module.factor_specs()
    availability = module.dependency_availability(ROOT)
    table = module.initial_disposition_table(specs, availability)

    assert len(specs) == 258
    assert len(table) == 258
    assert {row["factor_id"] for row in table} == set(specs)
    assert set(module.PRIOR_TESTED_COMPONENTS) == EXPECTED_PRIOR_TESTED
    prior_rows = [
        row
        for row in table
        if row["disposition"] == "already_tested_component"
    ]
    assert len(prior_rows) == 10
    assert len(table) - len(prior_rows) == 248
    assert sum(row["disposition"] == "not_computable" for row in table) == 7
    assert set(module.disposition_counts(table)) <= set(module.DISPOSITION_CATEGORIES)
    assert sum(module.disposition_counts(table).values()) == 258


def test_runtime_dependency_detection_finds_exactly_seven_local_gaps() -> None:
    module = _load_runner()
    availability = module.dependency_availability(ROOT)

    assert set(availability["missing_by_factor"]) == EXPECTED_NOT_COMPUTABLE
    assert availability["missing_by_factor"]["limit_up_count_20d"] == [
        "consecutive_limit_ups"
    ]
    assert availability["missing_by_factor"]["limit_up_count_60d"] == [
        "consecutive_limit_ups"
    ]
    for factor_id in EXPECTED_NOT_COMPUTABLE:
        if factor_id.startswith("ext_ext_auction_scan_"):
            assert availability["missing_by_factor"][factor_id] == [factor_id]


def test_reverse_orientation_is_selected_from_train_only_partial_t() -> None:
    module = _load_runner()
    dates = _weekdays(date(2022, 5, 5), 260)
    partial = pl.DataFrame(
        {
            "date": dates,
            "n": [35] * len(dates),
            "partial": [-0.08 + 0.02 * math.sin(index) for index in range(len(dates))],
        }
    )
    raw_ic = pl.DataFrame(
        {
            "date": dates,
            "ic": [-0.04 + 0.01 * math.cos(index) for index in range(len(dates))],
        }
    )

    decision = module.orientation_decision(partial, raw_ic, "high")

    assert decision["original_sign"] == 1
    assert decision["reversed_sign"] == -1
    assert decision["original_train_partial_nw_t"] < 0
    assert decision["reversed_train_partial_nw_t"] > 0
    assert decision["selected_orientation"] == "reversed"
    assert decision["selected_sign"] == -1

    none_decision = module.orientation_decision(
        partial.with_columns(-pl.col("partial")),
        raw_ic,
        "none",
    )
    assert none_decision["base_orientation_source"] == "train_raw_ic"
    assert none_decision["original_sign"] == -1


def test_validation_and_recent_never_enter_direction_or_candidate_sort() -> None:
    module = _load_runner()
    base_rows = {
        "a": _candidate_row("a", train_t=2.5),
        "b": _candidate_row("b", train_t=2.0),
        "c": _candidate_row("c", train_t=1.5),
    }
    alternate_rows = {
        key: {
            **row,
            "validation_partial_nw_t": -99.0 if key == "a" else 99.0,
            "recent_partial_nw_t": 99.0 if key == "b" else -99.0,
        }
        for key, row in base_rows.items()
    }

    selected_base, _ = module.select_candidates(base_rows, correlation=None)
    selected_alternate, _ = module.select_candidates(alternate_rows, correlation=None)
    assert selected_base == selected_alternate == ["a", "b", "c"]
    assert module.candidate_sort_key(base_rows["a"]) == module.candidate_sort_key(
        alternate_rows["a"]
    )


def test_coverage_limited_is_retained_but_not_marked_not_computable() -> None:
    module = _load_runner()

    assert module.classify_coverage(
        {
            "factor_non_null_ratio": 0.633,
            "valid_dates": 620,
            "minimum_cross_section": 35,
        }
    ) == "coverage_limited"
    assert module.classify_coverage(
        {
            "factor_non_null_ratio": 0.0,
            "valid_dates": 0,
            "minimum_cross_section": 0,
        }
    ) == "coverage_limited"
    assert module.classify_coverage(
        {
            "factor_non_null_ratio": 0.90,
            "valid_dates": 700,
            "minimum_cross_section": 80,
        }
    ) is None


def test_r632b_outcomes_are_adopted_as_prior_research_not_new_axes(use_portable_v8_config) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    outcomes = module._r632b_outcomes()
    specs = module.factor_specs()

    assert len(outcomes) == 33
    assert outcomes["cf_volume_price_structure"]["tier"] == "candidate_for_portfolio"
    assert specs["cf_volume_price_structure"]["prior_research"]["source"] == "R632B"
    assert specs["vol_price_corr_20d"]["axis"]["peer_to"] == "cf_volume_price_structure"
    assert specs["amount_mean_20d"]["axis"]["peer_to"] == "uf_low_amount"


def test_high_correlation_marks_residual_or_redundant_without_deleting() -> None:
    module = _load_runner()
    rows = {
        "leader": _candidate_row("leader", train_t=3.0),
        "duplicate": _candidate_row("duplicate", train_t=2.8),
        "baseline_proxy": _candidate_row(
            "baseline_proxy", train_t=2.7, baseline_corr=0.91
        ),
        "independent": _candidate_row("independent", train_t=1.6),
    }

    def correlation(left: str, right: str) -> float | None:
        if {left, right} == {"leader", "duplicate"}:
            return 0.94
        return 0.05

    selected, decisions = module.select_candidates(rows, correlation=correlation)

    assert selected == ["leader", "independent"]
    assert decisions["duplicate"]["disposition"] == "redundant"
    assert decisions["baseline_proxy"]["disposition"] == "residual_candidate"
    assert decisions["duplicate"]["suggested_use"]
    assert decisions["baseline_proxy"]["suggested_use"]
    assert len(rows) == 4


def test_candidate_cap_is_three_and_can_return_fewer_than_three() -> None:
    module = _load_runner()
    rows = {
        f"f{index}": _candidate_row(f"f{index}", train_t=5.0 - index)
        for index in range(5)
    }

    selected, _ = module.select_candidates(rows, correlation=None)
    assert len(selected) == 3
    assert selected == ["f0", "f1", "f2"]

    one, _ = module.select_candidates(
        {"only": {**rows["f0"], "factor_id": "only"}}, correlation=None
    )
    assert one == ["only"]

    none, decisions = module.select_candidates(
        {"neg": _candidate_row("neg", train_t=-0.5)}, correlation=None
    )
    assert none == []
    assert decisions["neg"]["disposition"] == "weak_diagnostic"

    reversed_row = _candidate_row("reversed", train_t=2.0)
    reversed_row["orientation"] = {"selected_orientation": "reversed"}
    reversed_selected, decisions = module.select_candidates(
        {"reversed": reversed_row}, correlation=None
    )
    assert reversed_selected == ["reversed"]
    assert decisions["reversed"]["disposition"] == "inverse_candidate"

    same_axis_top = _candidate_row("same_axis_top", train_t=2.5)
    same_axis_top["axis"] = {"axis": "shared_axis"}
    same_axis_peer = _candidate_row("same_axis_peer", train_t=2.0)
    same_axis_peer["axis"] = {"axis": "shared_axis"}
    axis_selected, decisions = module.select_candidates(
        {"same_axis_top": same_axis_top, "same_axis_peer": same_axis_peer},
        correlation=None,
    )
    assert axis_selected == ["same_axis_top"]
    assert decisions["same_axis_peer"]["disposition"] == "redundant"


def test_score_field_resolves_only_by_hash_and_matrix_becomes_long() -> None:
    module = _load_runner()
    field = "opaque_r657_score_field"
    score_binding = {
        "full": {
            "other": "f" * 64,
            field: module.BASELINE_SCORE_SHA256,
        }
    }

    assert module.resolve_baseline_score_field(score_binding) == field
    with pytest.raises(RuntimeError, match="hash"):
        module.resolve_baseline_score_field({"full": {field: "0" * 64}})

    prepared = SimpleNamespace(
        market_data=SimpleNamespace(
            timestamp_labels=("2024-01-02", "2024-01-03"),
            symbols=("S1", "S2"),
            fields={
                field: np.asarray(
                    [[0.1, np.nan], [0.2, 0.3]], dtype=np.float64
                )
            },
        )
    )
    long = module.score_matrix_to_long(prepared, field)
    assert long.columns == ["date", "symbol", "core_score"]
    assert long.height == 3
    assert long.filter(pl.col("core_score").is_finite()).height == 3


def test_input_cutoff_audit_rejects_dates_after_2026_11_05() -> None:
    module = _load_runner()
    passing = module.cutoff_policy_audit(
        [date(2026, 11, 4), date(2026, 11, 5)],
        [date(2026, 11, 5)],
    )
    assert passing["pass"] is True
    assert passing["cutoff"] == "2026-11-05"

    failing = module.cutoff_policy_audit(
        [date(2026, 11, 5), date(2026, 11, 6)],
        [date(2026, 11, 5)],
    )
    assert failing["pass"] is False
    assert failing["kline_latest"] == "2026-11-06"


def test_design_uses_train_only_and_active_is_always_null(use_portable_v8_config) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    design = module.scientific_design()

    assert design["selection_protocol"]["selection_scope"] == "train_only"
    assert design["selection_protocol"]["validation_used_for_selection"] is False
    assert design["selection_protocol"]["recent_used_for_selection"] is False
    assert design["windows"]["full"]["end"] == "2026-11-05"
    assert design["standard_validation"]["gbm"]["status"] == "not_applicable"
    assert design["standard_validation"]["parameter_mc"]["status"] == "not_applicable"
    assert module.strict_output_policy() == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def test_preregistration_payload_is_contract_compatible_and_has_sidecar(
    use_portable_v8_config,
    tmp_path: Path,
) -> None:
    module = _load_runner()
    use_portable_v8_config(module)
    design = module.scientific_design()
    payload = module.build_preregistration_payload(
        design=design,
        input_hashes={"library_manifest": "a" * 64},
        runner_sha256=hashlib.sha256(RUNNER.read_bytes()).hexdigest(),
        created_at=module.datetime.fromisoformat("2026-12-10T12:00:00+08:00"),
    )
    validated = module.ResearchPreregistration.model_validate(payload)
    assert validated.research_type == "statistical_screen"
    assert validated.output_policy.active_version is None
    serialized = json.loads(json.dumps(payload, ensure_ascii=False))
    assert serialized["parameters"]["standard_validation"]["gbm"]["required"] is False

    path = tmp_path / "preregistration.json"
    module.write_preregistration_artifact(path, payload)
    sidecar = path.with_name(path.name + ".sha256")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert sidecar.read_text(encoding="ascii") == f"{digest}  {path.name}\n"
    with pytest.raises(FileExistsError):
        module.write_preregistration_artifact(path, payload)


def test_envelope_conclusion_is_contract_legal_and_candidate_bounded() -> None:
    module = _load_runner()

    assert module.envelope_conclusion({"candidates": []}) == "inconclusive"
    assert module.envelope_conclusion({"candidates": [{}]}) == "admitted_for_research"
    assert module.envelope_conclusion({"candidates": [{}, {}, {}]}) == (
        "admitted_for_research"
    )
    with pytest.raises(RuntimeError, match="cap"):
        module.envelope_conclusion({"candidates": [{}, {}, {}, {}]})


def test_markdown_has_full_258_row_table_candidates_and_active_null() -> None:
    module = _load_runner()
    payload = _payload_for_markdown(module, candidate_count=3)

    markdown = module.render_markdown(payload)
    table = markdown.split("## 完整处置表", 1)[1]
    rows = [line for line in table.splitlines() if line.startswith("| `")]

    assert len(rows) == 258
    assert "Candidate cap：**3**" in markdown
    assert "本次候选数：**3**" in markdown
    assert "`active_version`: `None`" in markdown
    assert "Validation/recent 不参与方向" in markdown
    assert "方向与反向使用" in markdown
    assert "Coverage limited" in markdown
    assert "Already tested component" in markdown
    assert "Lookahead all pass：`true`" in markdown


def test_publish_result_builds_legal_envelope_and_never_overwrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load_runner()
    payload = _payload_for_markdown(module, candidate_count=3)
    prereg = tmp_path / "r661_preregistration.json"
    prereg.write_text(
        json.dumps(
            {
                "runner": module.RUNNER,
                "runner_sha256": hashlib.sha256(RUNNER.read_bytes()).hexdigest(),
            }
        ),
        encoding="utf-8",
    )
    prereg.with_name(prereg.name + ".sha256").write_text(
        f"{hashlib.sha256(prereg.read_bytes()).hexdigest()}  {prereg.name}\n",
        encoding="ascii",
    )
    captured: dict[str, Any] = {}
    original_ensure_paths = module._ensure_result_paths_available

    def fake_publish(_data_dir: Path, **kwargs: Any) -> SimpleNamespace:
        captured.update(kwargs)
        return SimpleNamespace(
            result_path=tmp_path / "result.json",
            markdown_path=tmp_path / "result.md",
            result_sha256="c" * 64,
            markdown_sha256="d" * 64,
            ledger_record_id="ledger-record",
            created=True,
        )

    monkeypatch.setattr(module, "PREREG_PATH", prereg)
    monkeypatch.setattr(module, "RESULT_PATH", tmp_path / "result.json")
    monkeypatch.setattr(module, "MARKDOWN_PATH", tmp_path / "result.md")
    monkeypatch.setattr(module, "_source_result_hashes", lambda: ["e" * 64])
    monkeypatch.setattr(
        module, "_ensure_result_paths_available", lambda **kwargs: None
    )
    monkeypatch.setattr(module, "publish_research_artifacts", fake_publish)

    published = module.publish_result(payload)
    envelope = captured["result"]
    assert envelope.conclusion == "admitted_for_research"
    assert envelope.research_type == "statistical_screen"
    assert envelope.formal_evidence is None
    assert envelope.output_policy.active_version is None
    assert envelope.source_result_hashes == ["e" * 64]
    assert published["ledger_record_id"] == "ledger-record"

    result_path = tmp_path / "existing_result.json"
    markdown_path = tmp_path / "existing_result.md"
    result_path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="refusing overwrite"):
        original_ensure_paths(
            result_path=result_path, markdown_path=markdown_path
        )


def test_source_hashes_are_nonempty_and_prereg_points_to_current_runner() -> None:
    module = _load_runner()
    if not module.PREREG_PATH.is_file():
        pytest.skip("R661 preregistration not frozen yet")
    prereg = json.loads(module.PREREG_PATH.read_text(encoding="utf-8"))
    hashes = module._source_result_hashes()

    assert len(hashes) >= 20
    assert all(isinstance(value, str) and len(value) == 64 for value in hashes)
    assert prereg["runner"] == module.RUNNER
    assert prereg["runner_sha256"] == hashlib.sha256(RUNNER.read_bytes()).hexdigest()
