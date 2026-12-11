from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r666a_etf_share_state_recovery as runner  # noqa: E402

FROZEN_R666_PREREGISTRATION_SHA256 = (
    "46e7ea47e9ddb54cf4b297428b4f7545e025e22c03d3ea2de62ae3e7f95ad926"
)
FROZEN_R666_RUNNER_SHA256 = "0cf4228259d4d9542851ede42e4fc540e07421349da8b660ebdcdc5a68da5eb3"
FROZEN_R666_STATS_SHA256 = "9ff1a9994e5f8582b6646f5b7ab7a8f58fe06508ce98bf8dfc2b03b02d11eede"


def _logical_macro_frame(dates: list[date]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "symbol": ["000300.SH"] * len(dates),
            "date": dates,
            "etf_share": [float(index) / 1000.0 for index in range(len(dates))],
            "erp": [float(index) / 100.0 for index in range(len(dates))],
            "turnover_hhi_z": [float(index) / 10.0 for index in range(len(dates))],
            "hs300_turnover_z": [float(index) / 20.0 for index in range(len(dates))],
        }
    )


def test_logical_alias_adapter_recovers_frozen_physical_column_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = [date(2022, 5, 5) + timedelta(days=index) for index in range(270)]
    frame = _logical_macro_frame(dates)
    monkeypatch.setattr(runner.base, "load_existing_ext_factors", lambda *args, **kwargs: frame)

    with pytest.raises(pl.exceptions.ColumnNotFoundError, match="etf_share_chg_1m"):
        runner.base._load_macro(dates)

    observed: dict[str, object] = {}

    def load_logical(data_dir: Path, fields: dict[str, str], **kwargs: object) -> pl.DataFrame:
        observed.update(data_dir=data_dir, fields=dict(fields), kwargs=kwargs)
        return frame

    monkeypatch.setattr(runner, "load_existing_ext_factors", load_logical)
    rows, audit = runner._load_macro(dates)

    assert observed["fields"] == runner.base.MARKET_FIELDS
    assert tuple(runner.base.MARKET_FIELDS) == runner.MARKET_ALIASES
    assert set(observed["fields"]) == {
        "etf_share",
        "erp",
        "turnover_hhi_z",
        "hs300_turnover_z",
    }
    assert set(rows[0]) == {
        "date",
        "etf_share",
        "erp",
        "turnover_hhi_z",
        "hs300_turnover_z",
    }
    assert audit["session_count"] == len(dates)
    assert audit["etf_coverage_ratio"] == 1.0
    assert audit["persistence"]["monthly_carry_is_independent_sample"] is False


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_recovery_binds_frozen_prereg_runner_and_failed_attempt() -> None:
    lineage = runner._recovery_lineage()
    attempt = json.loads(runner.R666_ATTEMPT_PATH.read_text(encoding="utf-8"))

    assert lineage["predecessor_research_id"] == "R666"
    assert lineage["predecessor_preregistration_sha256"] == (FROZEN_R666_PREREGISTRATION_SHA256)
    assert lineage["predecessor_runner_sha256"] == FROZEN_R666_RUNNER_SHA256
    assert lineage["failed_attempt_sha256"] == runner.base.base.verify_sidecar(
        runner.R666_ATTEMPT_PATH
    )
    assert lineage["failure_stage"] == attempt["stage"]
    assert attempt["status"] == "attempt_1_failed_before_result_publication"
    assert attempt["impact"]["conditional_statistics_computed"] is False
    assert attempt["impact"]["result_published"] is False
    assert lineage["new_formal_runs"] == 0


def test_recovery_rejects_predecessor_attempt_without_failed_status(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    attempt = json.loads(runner.R666_ATTEMPT_PATH.read_text(encoding="utf-8"))
    attempt["status"] = "attempt_1_published_result"
    attempt_path = tmp_path / runner.R666_ATTEMPT_PATH.name
    attempt_path.write_text(
        json.dumps(attempt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    digest = hashlib.sha256(attempt_path.read_bytes()).hexdigest()
    attempt_path.with_name(attempt_path.name + ".sha256").write_text(
        f"{digest}  {attempt_path.name}\n", encoding="ascii"
    )
    monkeypatch.setattr(runner, "R666_ATTEMPT_PATH", attempt_path)

    with pytest.raises(RuntimeError, match="fail before result publication"):
        runner._load_failed_attempt()


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_recovery_preregistration_changes_only_identity_and_adapter_lineage() -> None:
    payload = runner._preregistration_payload()
    frozen = json.loads(runner.R666_PREREG_PATH.read_text(encoding="utf-8"))
    lineage = runner._recovery_lineage()

    assert payload["research_id"] == "R666A"
    assert payload["runner"] == runner.RUNNER
    assert payload["runner_sha256"] == runner.base.base.sha256(Path(runner.__file__).resolve())
    assert payload["input_hashes"]["r666_preregistration"] == (FROZEN_R666_PREREGISTRATION_SHA256)
    assert payload["input_hashes"]["r666_runner"] == FROZEN_R666_RUNNER_SHA256
    assert payload["input_hashes"]["r666_failed_attempt"] == lineage["failed_attempt_sha256"]
    for key, value in frozen["input_hashes"].items():
        assert payload["input_hashes"][key] == value
    assert set(payload["input_hashes"]) - set(frozen["input_hashes"]) == {
        "r666_preregistration",
        "r666_runner",
        "r666_failed_attempt",
    }

    for name, value in frozen["parameters"].items():
        if name != "bound_research_helpers":
            assert payload["parameters"][name] == value
    assert payload["sample"] == frozen["sample"]
    assert payload["execution"] == frozen["execution"]
    assert payload["gates"] == frozen["gates"]
    assert payload["falsification_checks"] == frozen["falsification_checks"]
    assert payload["parameters"]["recovery_lineage"] == lineage
    assert payload["output_policy"] == frozen["output_policy"]

    helpers = payload["parameters"]["bound_research_helpers"]
    frozen_helpers = frozen["parameters"]["bound_research_helpers"]
    assert set(helpers) == set(frozen_helpers)
    assert all(isinstance(binding, dict) for binding in helpers.values())
    assert all(binding["owner_research_id"] == "R666A" for binding in helpers.values())
    for path, binding in helpers.items():
        assert binding["role"] == frozen_helpers[path]["role"]
        assert binding["sha256"] == frozen_helpers[path]["sha256"]
    assert helpers[runner.base.base.STATS_RUNNER]["sha256"] == (
        runner.base.base.sha256(ROOT / runner.base.base.STATS_RUNNER)
    )
    assert helpers[runner.base.ETF_STATS_PATH.relative_to(ROOT).as_posix()]["sha256"] == (
        FROZEN_R666_STATS_SHA256
    )
    assert payload["parameters"]["new_formal_runs"] == 0
    assert payload["output_policy"]["active_version"] is None


def test_frozen_r666_bytes_and_no_r666a_publication_are_preserved() -> None:
    assert runner.base.base.sha256(runner.R666_PREREG_PATH) == (FROZEN_R666_PREREGISTRATION_SHA256)
    assert runner.base.base.sha256(ROOT / runner.base.RUNNER) == (FROZEN_R666_RUNNER_SHA256)
    assert runner.base.base.sha256(runner.base.ETF_STATS_PATH) == (FROZEN_R666_STATS_SHA256)
    assert runner.base.base.verify_sidecar(runner.PREREG_PATH) == (
        "1340ed6a8eaf8e970a498bcd278541b8e238d2077d415ead94632e7f366e42bf"
    )
    assert not runner.RESULT_PATH.exists()
    assert not runner.MARKDOWN_PATH.exists()
