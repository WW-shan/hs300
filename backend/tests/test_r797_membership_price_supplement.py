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
SCRIPT = ROOT / "scripts/fetch_r797_membership_price_supplement.py"
OUT_DIR = ROOT / "data/research/r797_membership_price_supplement"
PART = OUT_DIR / "part.parquet"
MANIFEST = OUT_DIR / "manifest.json"
SNAPSHOTS = ROOT / "data/research/r381_membership/daily_snapshots.parquet"


def _script() -> Any:
    spec = importlib.util.spec_from_file_location("r797_synthetic", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_tx_symbol_maps_exchange_suffixes() -> None:
    script = _script()
    assert script._tx_symbol("600837.SH") == "sh600837"
    assert script._tx_symbol("000671.SZ") == "sz000671"
    with pytest.raises(ValueError):
        script._tx_symbol("430047.BJ")


def test_normalise_converts_sh_shares_to_lots_and_keeps_sz() -> None:
    script = _script()
    frame = pl.DataFrame(
        {
            "date": [date(2021, 1, 4)],
            "open": [12.89],
            "close": [12.96],
            "high": [12.98],
            "low": [12.72],
            "volume": [90_383_227.0],
            "amount": [1_162_658_000.0],
        }
    )
    out_sh = script._normalise(frame, "600837.SH")
    assert out_sh["volume"].to_list() == pytest.approx([903_832.27])
    assert out_sh["symbol"].to_list() == ["600837.SH"]
    assert out_sh.columns == [
        "symbol", "date", "open", "high", "low", "close", "volume", "amount",
    ]
    out_sz = script._normalise(
        frame.with_columns(
            pl.lit(426_493.0).alias("volume"),
            pl.lit(500_000_000.0).alias("amount"),
        ),
        "000671.SZ",
    )
    assert out_sz["volume"].to_list() == pytest.approx([426_493.0])


@pytest.mark.parametrize("symbol", ["600837.SH", "000671.SZ"])
def test_ambiguous_volume_unit_rows_are_quarantined_instead_of_exchange_guessed(symbol: str) -> None:
    script = _script()
    frame = pl.DataFrame({
        "date": [date(2021, 1, 4)] * 4,
        "open": [10.0] * 4,
        "close": [10.0] * 4,
        "high": [10.0] * 4,
        "low": [10.0] * 4,
        "volume": [1000.0, 1000.0, 1000.0, 1000.0],
        "amount": [10000.0, 1000000.0, 100000.0, 0.0],
    })

    normalized = script._normalise(frame, symbol, keep_quarantined=True)

    assert normalized["volume"].to_list()[:2] == [10.0, 1000.0]
    assert normalized["_volume_unit_ambiguous"].to_list() == [False, False, True, True]
    assert normalized.filter(pl.col("_volume_unit_ambiguous"))["volume"].null_count() == 2


def test_build_excludes_and_records_quarantined_volume_rows(tmp_path: Path, monkeypatch) -> None:
    script = _script()
    monkeypatch.setattr(script, "missing_symbols", lambda: ["000671.SZ"])
    monkeypatch.setattr(script, "sleep_seconds", 0.0, raising=False)
    monkeypatch.setattr(script, "fetch_symbol", lambda _symbol: pl.DataFrame({
        "symbol": ["000671.SZ", "000671.SZ"],
        "date": [date(2021, 1, 4), date(2021, 1, 5)],
        "open": [10.0, 10.0], "high": [10.0, 10.0], "low": [10.0, 10.0],
        "close": [10.0, 10.0], "raw_close": [10.0, 10.0], "amount": [10000.0, 100000.0],
        "volume": [1000.0, None], "_volume_unit_ambiguous": [False, True],
    }))
    output = tmp_path / "r797"
    monkeypatch.setattr(script, "OUT_DIR", output)
    monkeypatch.setattr(script, "PART", output / "part.parquet")
    monkeypatch.setattr(script, "MANIFEST", output / "manifest.json")

    result = script.build(sleep_seconds=0)
    script.write_snapshot(result)

    snapshot = pl.read_parquet(output / "part.parquet")
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert snapshot.height == 1
    assert snapshot["date"].to_list() == [date(2021, 1, 4)]
    assert manifest["volume_unit_quarantine"] == {
        "000671.SZ": {"rows": 1, "dates": ["2021-01-05"]},
    }
    assert manifest["quarantined_volume_rows"] == 1


def test_build_writes_quarantine_manifest_when_every_row_is_ambiguous(
    tmp_path: Path, monkeypatch,
) -> None:
    script = _script()
    monkeypatch.setattr(script, "missing_symbols", lambda: ["000671.SZ"])
    monkeypatch.setattr(script, "fetch_symbol", lambda _symbol: pl.DataFrame({
        "symbol": ["000671.SZ"], "date": [date(2021, 1, 5)],
        "open": [10.0], "high": [10.0], "low": [10.0], "close": [10.0],
        "raw_close": [10.0], "amount": [100000.0], "volume": [None],
        "_volume_unit_ambiguous": [True],
    }))
    output = tmp_path / "r797-empty"
    monkeypatch.setattr(script, "OUT_DIR", output)
    monkeypatch.setattr(script, "PART", output / "part.parquet")
    monkeypatch.setattr(script, "MANIFEST", output / "manifest.json")

    result = script.build(sleep_seconds=0)
    script.write_snapshot(result)

    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert pl.read_parquet(output / "part.parquet").is_empty()
    assert manifest["rows"] == 0
    assert manifest["date_min"] is None and manifest["date_max"] is None
    assert manifest["failures"] == {
        "000671.SZ": "all rows quarantined because volume unit was ambiguous",
    }
    assert manifest["quarantined_volume_rows"] == 1


@pytest.mark.skipif(not (PART.is_file() and MANIFEST.is_file()), reason="R797 snapshot not materialised locally")
def test_snapshot_manifest_and_integrity() -> None:
    script = _script()
    part_side = PART.with_name(PART.name + ".sha256")
    manifest_side = MANIFEST.with_name(MANIFEST.name + ".sha256")
    assert part_side.is_file() and manifest_side.is_file()
    assert part_side.read_text(encoding="ascii").split()[0] == _sha(PART)
    assert manifest_side.read_text(encoding="ascii").split()[0] == _sha(MANIFEST)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    frame = pl.read_parquet(PART)
    assert set(script.REQUIRED_COLUMNS) <= set(frame.columns)
    assert frame.height == manifest["rows"]
    assert frame["symbol"].n_unique() == manifest["symbols_fetched"]
    assert frame.select(["symbol", "date"]).is_duplicated().sum() == 0
    assert str(frame["date"].min()) == manifest["date_min"]
    assert str(frame["date"].max()) == manifest["date_max"]
    assert manifest["sha256"] == _sha(PART)
    assert manifest["symbols_fetched"] + len(manifest["failures"]) == manifest["symbols_requested"]
    assert set(manifest["per_symbol"]) == set(frame["symbol"].unique().to_list())


@pytest.mark.skipif(not (SNAPSHOTS.is_file() and MANIFEST.is_file()), reason="R381/R797 inputs unavailable locally")
def test_snapshot_covers_missing_r381_symbols() -> None:
    script = _script()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    requested = script.missing_symbols()
    assert manifest["symbols_requested"] == len(requested)
    assert set(requested) == set(
        manifest["per_symbol"].keys()
    ) | set(manifest["failures"].keys())
    split = pl.read_parquet(SNAPSHOTS).select("symbol").unique()["symbol"].to_list()
    assert set(manifest["per_symbol"].keys()) <= set(split)

def test_anchor_hfq_to_qfq_matches_raw_on_last_date() -> None:
    script = _script()
    hfq = pl.DataFrame(
        {
            "symbol": ["600837.SH", "600837.SH"],
            "date": [date(2021, 1, 4), date(2025, 2, 5)],
            "open": [12.0, 10.57],
            "high": [12.09, 10.71],
            "low": [11.83, 10.38],
            "close": [12.07, 10.41],
            "volume": [903_832.27, 922_953.0],
            "amount": [1_162_658_000.0, 974_602_300.0],
        }
    )
    raw = pl.DataFrame(
        {
            "symbol": ["600837.SH", "600837.SH"],
            "date": [date(2021, 1, 4), date(2025, 2, 5)],
            "open": [12.89, 10.57],
            "high": [12.98, 10.71],
            "low": [12.72, 10.38],
            "close": [12.96, 10.41],
            "volume": [903_832.27, 922_953.0],
            "amount": [1_162_658_000.0, 974_602_300.0],
        }
    )
    out = script._anchor_hfq_to_qfq(hfq, raw)
    assert out.columns == ["symbol", "date", "open", "high", "low", "close", "volume", "amount", "raw_close"]
    assert out["close"][-1] == pytest.approx(10.41)
    assert out["raw_close"][-1] == pytest.approx(10.41)
    assert out["close"][0] / out["close"][1] == pytest.approx(12.07 / 10.41)
