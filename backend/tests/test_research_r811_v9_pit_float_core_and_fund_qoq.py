from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/research_r811_v9_pit_float_core_and_fund_qoq.py"


def module() -> Any:
    spec = importlib.util.spec_from_file_location("r811_research_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def test_contract_constants_and_run_grid_are_frozen() -> None:
    m = module()
    assert m.RESEARCH_ID == "R811"
    assert m.RESEARCH_TYPE == "project_formal"
    assert m.PREFIX == "r811_v9_pit_float_core_and_fund_qoq"
    assert m.RUNNER == "scripts/research_r811_v9_pit_float_core_and_fund_qoq.py"
    assert m.RESEARCH_PREREGISTRATION == (
        "data/factor_research/research/"
        "r811_v9_pit_float_core_and_fund_qoq_preregistration.json"
    )
    assert m.TEST_FILE == "backend/tests/test_research_r811_v9_pit_float_core_and_fund_qoq.py"
    assert m.TRIAL_FAMILY_ID == "r811_v9_pit_float_core_and_fund_qoq"
    assert len(m.factor_fields()) == 14
    assert m.formal_cells() == [
        ("f1", "2x"),
        ("f2", "2x"),
        ("f3", "2x"),
        ("train", "2x"),
        ("validation", "2x"),
        ("recent", "2x"),
        ("full", "2x"),
        ("train", "3x"),
        ("validation", "3x"),
        ("recent", "3x"),
        ("full", "3x"),
        ("full", "5x"),
    ]
    assert m.design_check()["formal_runs"] == 36


def test_input_diagnostics_count_changed_rows_nulls_and_exchanges() -> None:
    import polars as pl

    m = module()
    fields = m.factor_fields()
    symbols = ["000001.SH", "000002.SZ", "000003.SH"]
    common = {field: [1.0, 2.0, 3.0] for field in fields}
    v8 = pl.DataFrame({"date": [m.START] * 3, "symbol": symbols, **common})
    newer = {field: list(values) for field, values in common.items()}
    changed_field = fields[0]
    newer[changed_field] = [1.0, 8.0, None]
    v9 = pl.DataFrame({"date": [m.START] * 3, "symbol": symbols, **newer})

    diagnostics = m.input_change_diagnostics(v8, v9)
    changed = diagnostics["per_factor"][changed_field]
    assert changed["changed_rows"] == 2
    assert changed["null_mask_changes"] == {
        "v8_null_v9_non_null": 0,
        "v8_non_null_v9_null": 1,
        "both_null": 0,
        "both_non_null": 2,
    }
    assert changed["changed_rows_by_exchange"] == {"SH": 1, "SZ": 1, "other": 0}
    assert diagnostics["return_metrics_computed"] is False
    assert diagnostics["ic_computed"] is False


def test_qoq_null_rank_preserves_v9_score_and_non_null_rank_is_weighted() -> None:
    import polars as pl

    m = module()
    count = 31
    symbols = [f"{index:06d}.SZ" for index in range(count)]
    components = pl.DataFrame(
        {
            "date": [m.START] * count,
            "symbol": symbols,
            "_r811_base_numerator": [6.5] * count,
            "_r811_base_denominator": [13.0] * count,
            "_r811_component_control": [50.0] * count,
        }
    )
    qoq = pl.DataFrame(
        {
            "date": [m.START] * count,
            "symbol": symbols,
            m.FUND_QOQ_FIELD: [float(index) for index in range(count - 1)] + [None],
        }
    )

    blended = m.add_qoq_blend(components, qoq)
    null_row = blended.filter(pl.col("symbol") == symbols[-1]).row(0, named=True)
    non_null_row = blended.filter(pl.col("symbol") == symbols[0]).row(0, named=True)
    assert null_row[m.VARIANTS[2]] == null_row["_r811_component_control"]
    assert non_null_row[m.VARIANTS[2]] != non_null_row["_r811_component_control"]


def test_r807_control_score_binding_requires_valid_window_digests() -> None:
    m = module()
    digest = "c" * 64
    frozen = {
        "parameters": {
            "prepared_matrix_binding": {
                "score_binding": {
                    window: {"static13_cq": digest} for window in m.WINDOWS
                }
            }
        }
    }
    scores = {
        window: {field: "d" * 64 for field in m.SCORE_FIELDS} for window in m.WINDOWS
    }
    assert m.verify_r807_control_scores(frozen, scores) == {
        window: digest for window in m.WINDOWS
    }
    scores["f2"][m.VARIANTS[0]] = "bad"
    with pytest.raises(ValueError, match="missing f2"):
        m.verify_r807_control_scores(frozen, scores)


def test_schema_preflight_validates_without_data_or_disk_writes() -> None:
    m = module()
    payload = m._schema_fixture()
    assert payload["research_id"] == "R811"
    assert payload["parameters"]["trial_family_id"] == m.TRIAL_FAMILY_ID
    assert payload["parameters"]["portfolio_binding_required"] is True
    declaration = payload["parameters"]["standard_validation"]
    assert declaration["gbm"] == {
        "required": True,
        "path_count": 100,
        "scenarios": 4,
        "cost_multipliers": [2, 3, 5],
    }
    assert declaration["parameter_mc"]["status"] == "fixed_frozen"


def test_pre_run_guard_ignores_only_created_at_and_injects_push_check(
    tmp_path: Path,
) -> None:
    m = module()
    prereg = tmp_path / "r811_preregistration.json"
    frozen = {"created_at": "2026-12-20T00:00:00+08:00", "binding": "fixed"}
    raw = json.dumps(frozen, sort_keys=True).encode()
    prereg.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    prereg.with_name(prereg.name + ".sha256").write_text(
        f"{digest}  {prereg.name}\n", encoding="ascii"
    )
    calls: list[tuple[Path, str]] = []

    def push_check(path: Path, expected: str) -> None:
        calls.append((path, expected))

    current = {**frozen, "created_at": "2026-12-21T00:00:00+08:00"}
    assert (
        m.pre_run_guard(
            prereg,
            frozen,
            current,
            verify_git_push=push_check,
        )
        == digest
    )
    assert calls == [(prereg, digest)]


def test_pre_run_guard_rejects_result_collision_before_git_check(tmp_path: Path) -> None:
    m = module()
    prereg = tmp_path / "preregistration.json"
    frozen = {"created_at": "2026-12-20T00:00:00+08:00"}
    raw = json.dumps(frozen).encode()
    prereg.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    prereg.with_name(prereg.name + ".sha256").write_text(
        f"{digest}  {prereg.name}\n", encoding="ascii"
    )
    result = tmp_path / "result.json"
    result.write_text("already published", encoding="utf-8")
    called = False

    def push_check(_path: Path, _expected: str) -> None:
        nonlocal called
        called = True

    with pytest.raises(FileExistsError, match="result files already exist"):
        m.pre_run_guard(
            prereg,
            frozen,
            frozen,
            result_paths=[result],
            verify_git_push=push_check,
        )
    assert not called
