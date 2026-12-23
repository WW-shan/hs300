"""Keep local P8/P9 replay outputs away from the published research tree."""

from __future__ import annotations

import hashlib
import shutil
from functools import partial
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[3] / "data"


def _published_files(root: Path) -> dict[Path, str]:
    files = {}
    for directory in ("research", "ledger", "sets"):
        for path in (root / "factor_research" / directory).rglob("*"):
            if path.is_file():
                with path.open("rb") as stream:
                    files[path.relative_to(root)] = hashlib.file_digest(stream, "sha256").hexdigest()
    return files


@pytest.fixture
def private_financial_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Replay the frozen runners in-process so the read-only HS300 fixture also applies."""
    data = tmp_path / "data"
    data.mkdir()
    # Keep parent directories private. DataStore creates missing financial subdirectories.
    for name in (
        "kline_daily_enriched",
        "instruments/instruments.parquet",
        "ext_data/ext_hy_ths/part.parquet",
        "ext_data/alt_hs300/timeseries",
        "ext_data/alt_hs300_v9_live/timeseries",
        "ext_data/alt_hs300_v3_2026_12_02/timeseries",
        "ext_data/alt_hs300_event_parity_2026_11_30/timeseries",
        "financials/metrics/part.parquet",
        "financials/balance_sheet/part.parquet",
        "financials/income/part.parquet",
        "financials/cash_flow/part.parquet",
        "financials/shares/part.parquet",
    ):
        src = DATA / name
        if src.exists():
            (data / name).parent.mkdir(parents=True, exist_ok=True)
            (data / name).symlink_to(src, target_is_directory=src.is_dir())
    for name in ("automation", "pit", "candidates/p5", "sets/multi_dimension_v1", "ledger"):
        relative = Path("factor_research") / name
        shutil.copytree(DATA / relative, data / relative)

    def stage(path: Path) -> Path:
        dest = data / path.relative_to(DATA)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        sidecar = path.with_name(path.name + ".sha256")
        if sidecar.is_file():
            shutil.copyfile(sidecar, dest.with_name(sidecar.name))
        return dest

    def replay(runner, run, result: Path) -> None:
        p8 = getattr(runner, "p8", runner)
        for module in (runner, p8, p8.p5, p8.p5.portfolio):
            monkeypatch.setattr(module, "DATA", data)
        # The archived P5 runner defaults to the repository's evidence directory.
        # Verify the actual files saved by this replay, including their path and hash.
        monkeypatch.setattr(
            p8.p5,
            "require_formal_evidence",
            partial(p8.p5.require_formal_evidence, data_dir=data),
        )
        monkeypatch.setattr(runner, "ROOT", tmp_path)
        if runner is not p8:
            # P9 rejects manifest paths resolving outside its private data directory.
            stage(DATA / "regime_history/part.parquet")
            stage(runner.P8_RESULT.with_suffix(".md"))
            monkeypatch.setattr(runner, "P8_RESULT", stage(runner.P8_RESULT))
        stage(DATA / "ext_data/alt_hs300/config.json")
        output = stage(result)
        stage(result.with_suffix(".md"))
        before = _published_files(data)
        try:
            run(data, output_path=output)
        except FileExistsError as exc:
            # An input change may cause the immutable-result guard to reject this rerun.
            assert str(exc) == f"P8 result already exists: {output}"
        assert _published_files(data) == before

    return replay
