from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r801a_survivorship_price_recheck.py"


def _runner() -> Any:
    assert RUNNER.is_file(), "R801A runner is not implemented"
    spec = importlib.util.spec_from_file_location("r801a_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sidecar(path: Path) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + ".sha256").write_text(
        f"{digest}  {path.name}\n", encoding="ascii"
    )


@pytest.fixture
def study(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    runner = _runner()
    days = [date(2025, 1, day) for day in (2, 3, 6, 7)]
    membership = tmp_path / "membership.parquet"
    pl.DataFrame(
        {"query_date": [day for day in days for _ in range(4)],
         "symbol": [symbol for _ in days for symbol in ("A", "B", "C", "D")]}
    ).write_parquet(membership)
    current = tmp_path / "current_result.json"
    current.write_text(json.dumps({"metrics": {"universe": {"selected_symbols": ["A", "C"]}}}))
    _sidecar(current)
    kline = tmp_path / "kline"
    rows = []
    values = {"A": [10.0, 11.0, None, 12.1], "B": [20.0, 18.0, 18.0, 18.0],
              "C": [10.0, 10.0, 11.0, 11.0], "D": [999.0] * 4}
    for index, day in enumerate(days):
        part = kline / f"date={day}" / "part.parquet"
        part.parent.mkdir(parents=True)
        frame = pl.DataFrame([
            {"symbol": symbol, "date": day, "close": prices[index]}
            for symbol, prices in values.items() if prices[index] is not None
        ])
        frame.write_parquet(part)
        rows.extend(frame.to_dicts())
    supplement = tmp_path / "supplement.parquet"
    pl.DataFrame({"symbol": ["D"] * 5,
                  "date": [*days, date(2025, 1, 8)],
                  "close": [30.0, 30.0, 33.0, 33.0, 34.0]}).write_parquet(supplement)
    _sidecar(supplement)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"sha256": hashlib.sha256(supplement.read_bytes()).hexdigest()}))
    _sidecar(manifest)
    for name, value in {
        "MEMBERSHIP": membership, "R630_RESULT": current, "KLINE": kline,
        "SUPPLEMENT": supplement, "SUPPLEMENT_MANIFEST": manifest,
        "PREREG": tmp_path / "r801a_survivorship_price_recheck_preregistration.json",
        "START": days[0], "END": date(2025, 1, 8),
    }.items():
        monkeypatch.setattr(runner, name, value)
    files = {"r381_membership": membership, "r630_result": current,
             "r797_snapshot": supplement, "r797_manifest": manifest,
             "r801a_runner": RUNNER}
    monkeypatch.setattr(runner, "source_files", lambda: files)
    return runner


def test_design_and_freeze_never_build_returns(
    study: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("design/freeze computed returns")

    monkeypatch.setattr(study, "build", forbidden)
    monkeypatch.setattr(study.r801, "_profile", forbidden)
    monkeypatch.setattr(study.r801, "_equal_weight", forbidden)
    study.main(["--design-check"])
    design = json.loads(capsys.readouterr().out)
    assert design["coverage"]["groups"]["historical_all"]["missing_member_records"] == 1
    assert "series" not in design
    study.main(["--freeze-preregistration"])
    capsys.readouterr()
    frozen = json.loads(study.PREREG.read_bytes())
    assert frozen["research_type"] == "diagnostic_simulation"
    assert frozen["execution"]["cost_multiplier"] == 1.0
    assert frozen["parameters"]["return_basis"] == "gross_observed_member_mean_proxy"
    assert frozen["parameters"]["post_hoc"] is True
    study.preflight()


def test_preflight_rejects_changed_close_content(study: Any) -> None:
    study.freeze_preregistration()
    path = study.KLINE / "date=2025-01-03" / "part.parquet"
    frame = pl.read_parquet(path).with_columns(
        pl.when(pl.col("symbol") == "A").then(12.0).otherwise(pl.col("close")).alias("close")
    )
    frame.write_parquet(path)
    with pytest.raises(ValueError, match="merged_price_content_sha256"):
        study.preflight()


def test_gross_coverage_missing_reallocation_and_gap_pairs(study: Any) -> None:
    study.freeze_preregistration()
    _, inputs, design = study.preflight()
    metrics = study.build(inputs, design)
    coverage = metrics["coverage"]["groups"]["historical_all"]
    assert (coverage["expected_member_records"], coverage["valid_member_records"],
            coverage["missing_member_records"]) == (12, 11, 1)
    assert (coverage["effective_n_min"], coverage["effective_n_max"],
            coverage["gap_pairs"]) == (3, 4, 1)
    assert metrics["coverage"]["price_pair_dates_without_membership"] == ["2025-01-08"]
    assert metrics["coverage"]["common_return_axis"]["dates"] == [
        "2025-01-03", "2025-01-06", "2025-01-07"
    ]
    for row in metrics["series"].values():
        assert row["gross_profile"]["observations"] == 3
    daily = metrics["series"]["historical_all"]["daily_gross_mean_returns"]
    assert [row["ret"] for row in daily] == pytest.approx([0.0, 0.2 / 3.0, 0.025])
    assert metrics["series"]["current_fixed"]["gross_profile"]["total_return"] == pytest.approx(0.21275)


def test_run_checks_bindings_before_build(
    study: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    study.freeze_preregistration()
    study.MEMBERSHIP.write_bytes(b"changed input")

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("run built returns before checking input bindings")

    monkeypatch.setattr(study, "build", forbidden)
    with pytest.raises(ValueError, match="r381_membership"):
        study.run_study()


def test_freeze_refuses_to_replace_existing_preregistration(study: Any) -> None:
    study.freeze_preregistration()
    original = study.PREREG.read_bytes()
    with pytest.raises(FileExistsError):
        study.freeze_preregistration()
    assert study.PREREG.read_bytes() == original


def test_canonical_price_binding_is_order_independent_and_value_sensitive() -> None:
    runner = _runner()
    frame = pl.DataFrame({"symbol": ["B", "A"],
                          "date": [date(2025, 1, 2)] * 2, "close": [1.0, 2.0]})
    assert runner.price_content_sha256(frame) == runner.price_content_sha256(frame.reverse())
    assert runner.price_content_sha256(frame) != runner.price_content_sha256(
        frame.with_columns((pl.col("close") + 0.01).alias("close"))
    )
