from __future__ import annotations

import hashlib
import importlib.util
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/preflight_r809_strict_past_asset_turnover.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r809_strict_past_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_published_preregistration_requires_matching_head_sidecar_and_remote() -> None:
    runner = _runner()
    raw = b'{"research_id":"R809","runner":"scripts/preflight_r809_strict_past_asset_turnover.py"}'
    sidecar = runner.sidecar_bytes(raw, Path(runner.CANONICAL_REL).name)
    def validator(_: bytes) -> SimpleNamespace:
        return SimpleNamespace(research_id="R809", runner=runner.RUNNER)
    assert runner.verify_published_bytes(
        canonical_raw=raw, canonical_sidecar=sidecar, head_raw=raw,
        head_sidecar=sidecar, head="abc", remote_head="abc", validator=validator,
    ) == hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError, match="verified HEAD"):
        runner.verify_published_bytes(
            canonical_raw=raw, canonical_sidecar=sidecar, head_raw=raw + b" ",
            head_sidecar=sidecar, head="abc", remote_head="abc", validator=validator,
        )
    with pytest.raises(ValueError, match="origin/main"):
        runner.verify_published_bytes(
            canonical_raw=raw, canonical_sidecar=sidecar, head_raw=raw,
            head_sidecar=sidecar, head="abc", remote_head="def", validator=validator,
        )


def test_frozen_payload_comparison_ignores_only_created_at() -> None:
    runner = _runner()
    current = {"research_id": "R809", "created_at": "2026-12-19T10:00:00Z", "input_hashes": {"x": "1"}}
    frozen = {**current, "created_at": "2026-12-19T09:00:00Z"}
    runner.assert_current_payload_matches_frozen(current, frozen)
    changed = {**current, "input_hashes": {"x": "2"}}
    with pytest.raises(ValueError, match="bindings differ"):
        runner.assert_current_payload_matches_frozen(changed, frozen)


def test_materialized_copy_is_byte_identical_and_never_overwrites(tmp_path: Path, monkeypatch) -> None:
    runner = _runner()

    class Schema:
        @staticmethod
        def model_validate_json(raw: bytes) -> object:
            assert raw == b"canonical bytes\n"
            return object()

    import app.factor_research.research_contract as contract

    monkeypatch.setattr(contract, "ResearchPreregistration", Schema)
    target, digest = runner.materialize_canonical_copy(b"canonical bytes\n", tmp_path)
    assert target.read_bytes() == b"canonical bytes\n"
    assert digest == hashlib.sha256(target.read_bytes()).hexdigest()
    assert target.with_name(target.name + ".sha256").is_file()
    with pytest.raises(FileExistsError):
        runner.materialize_canonical_copy(b"canonical bytes\n", tmp_path)


def test_draft_writer_is_confined_to_system_temp_directory(tmp_path: Path, monkeypatch) -> None:
    runner = _runner()
    monkeypatch.setattr(runner.tempfile, "gettempdir", lambda: str(tmp_path))
    target = runner.write_draft_tmp({"draft": True}, tmp_path / "draft.json")
    assert target.parent == tmp_path.resolve()
    with pytest.raises(ValueError, match="system temp directory"):
        runner.write_draft_tmp({"draft": True}, tmp_path / "nested" / "draft.json")


def test_strict_past_asset_blend_preserves_base_when_asset_is_missing(monkeypatch) -> None:
    runner = _runner()
    monkeypatch.setattr(
        runner.r802, "materialize_scores",
        lambda raw, gate, runtime: pl.DataFrame({
            "date": ["2024-01-02", "2024-01-02", "2024-01-03"],
            "symbol": ["A", "B", "A"],
            runtime["r775"].CANDIDATE: [50.0, 70.0, None],
        }),
    )
    monkeypatch.setattr(
        runner.r794.r715.r652, "_directional_percentile_expr",
        lambda field, direction: pl.col(field).alias("rank"),
    )
    raw = pl.DataFrame({"date": ["x"], "symbol": ["x"]})
    asset = pl.DataFrame({
        "date": ["2024-01-02", "2024-01-02", "2024-01-03"],
        "symbol": ["A", "B", "A"],
        "asset_turnover_ttm": [None, 1.0, 2.0],
    })
    panel, _ = runner.build_strict_past_panel(raw, pl.DataFrame(), asset, {"r775": SimpleNamespace(CANDIDATE="base")})
    rows = panel.sort(["date", "symbol"]).to_dicts()
    assert rows[0][runner.CONTROL] == rows[0][runner.CANDIDATE] == 50.0
    assert rows[1][runner.CANDIDATE] == pytest.approx((0.7 + 0.05) / 1.05 * 100)
    assert rows[2][runner.CONTROL] is None and rows[2][runner.CANDIDATE] is None


def test_prepared_windows_bind_both_new_scores() -> None:
    runner = _runner()
    matrix = SimpleNamespace(
        close=__import__("numpy").array([[1.0, 2.0]]),
        symbols=("A", "B"), timestamp_labels=("2024-01-02T00:00:00",),
        fields={"strict_past_r775": __import__("numpy").array([[1.0, 2.0]]),
                "strict_past_r775_plus_asset_turnover_ttm_high_w0p05": __import__("numpy").array([[3.0, 4.0]])},
    )
    original = object()
    p5 = SimpleNamespace(_extend_prepared_with_panel=lambda item, panel, fields: SimpleNamespace(market_data=matrix))
    panel = pl.DataFrame({"date": ["2024-01-02", "2024-01-02"], "symbol": ["A", "B"],
                          runner.CONTROL: [1.0, 2.0], runner.CANDIDATE: [3.0, 4.0]})
    prepared, bindings, previews = runner.attach_prepared_windows(
        {"train": original}, p5, panel, preview=lambda _: {"bound": True},
    )
    assert prepared["train"].market_data is matrix
    assert set(bindings["train"]) == {runner.CONTROL, runner.CANDIDATE}
    assert previews["train"] == {"bound": True}


def test_full_coverage_excludes_warmup_and_padding_dates() -> None:
    runner = _runner()
    panel = pl.DataFrame({
        "date": [date(2021, 12, 31), date(2022, 1, 3), date(2022, 1, 4), date(2026, 11, 6)],
        "symbol": ["A"] * 4,
        runner.ASSET_FIELD: [None, 1.0, None, None],
    })
    assert runner.full_asset_coverage(panel, date(2022, 1, 1), date(2026, 11, 5)) == 0.5


def test_expected_prepared_score_reconstructs_actual_axes_and_rejects_drift() -> None:
    runner = _runner()
    np = __import__("numpy")
    matrix = SimpleNamespace(
        symbols=("B", "A"),
        timestamp_labels=("2024-01-02T00:00:00", "2024-01-03T00:00:00"),
    )
    panel = pl.DataFrame({
        "date": ["2024-01-02", "2024-01-02", "2024-01-03", "2024-01-03"],
        "symbol": ["A", "B", "A", "B"],
        "score": [10.0, 20.0, None, 30.0],
    })
    expected = runner.expected_matrix_score(panel, "score", matrix)
    assert np.array_equal(expected, np.array([[20, 10], [30, np.nan]], dtype=np.float32), equal_nan=True)
    bad = panel.with_columns(pl.when(pl.col("symbol") == "B").then(pl.lit(99.0)).otherwise(pl.col("score")).alias("score"))
    assert not np.array_equal(runner.expected_matrix_score(bad, "score", matrix), expected, equal_nan=True)


@pytest.mark.parametrize("flag", ["--freeze-preregistration", "--run"])
def test_unpushed_canonical_rejects_freeze_and_run_without_side_effects(monkeypatch, flag: str) -> None:
    runner = _runner()
    calls = []
    monkeypatch.setattr(runner, "confirm_frozen_canonical", lambda: (_ for _ in ()).throw(ValueError("origin/main does not match")))
    monkeypatch.setattr(runner, "build_draft_payload", lambda: calls.append("draft"))
    with pytest.raises(ValueError, match="origin/main"):
        runner.main([flag])
    assert calls == []


def test_run_refuses_diagnostic_preregistration_even_when_published(monkeypatch) -> None:
    runner = _runner()
    diagnostic = {"research_type": "diagnostic_simulation", "parameters": {"standard_validation": {"gbm": {"required": False}}}}
    monkeypatch.setattr(runner, "confirm_frozen_canonical", lambda: (diagnostic, "sha", "head"))
    monkeypatch.setattr(runner, "materialize_canonical_copy", lambda *_: pytest.fail("must not materialize"))
    with pytest.raises(ValueError, match="research_type=project_formal"):
        runner.run_formal()


def test_project_formal_run_requires_real_gbm_receipt(monkeypatch) -> None:
    runner = _runner()
    payload = {"research_type": "project_formal", "parameters": {
        "standard_validation": {"gbm": {"required": True, "path_count": 100}}}}
    with pytest.raises(ValueError, match="GBM receipts"):
        runner.require_formal_research_standard(payload)


def test_r809_preflight_declares_formal_gbm_and_seven_windows() -> None:
    runner = _runner()

    assert runner.RESEARCH_TYPE == "project_formal"
    assert runner.WINDOW_SPECIFICATION == (
        "f1", "f2", "f3", "train", "validation", "recent", "full"
    )
