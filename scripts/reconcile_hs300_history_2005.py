"""Rebuild isolated v6 inputs from the pinned v4 merge and reviewed local evidence."""

import argparse
import json
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl
from merge_hs300_history_sources import read_baostock_halts
from prepare_hs300_history_2005 import SEED_HASHES, _sha, _validate_sources

REVIEW = Path(__file__).resolve().parents[1] / "docs/hs300-history-2005-v6-sources.json"
KEYS = ["date", "code"]
PRICES = ["open", "high", "low", "close"]
CSV_TYPES = {"date": pl.Date, "code": pl.String}


def _check(path: Path, expected: str) -> None:
    if _sha(path) != expected:
        raise ValueError(f"SHA-256 mismatch for {path.name}")


def _verify_inputs(args: argparse.Namespace, metadata: dict) -> None:
    base = metadata["base"]
    _check(args.base / "sources.json", base["sources_sha256"])
    for name, digest in base["input_sha256"].items():
        _check(args.base / name, digest)
    for name, digest in SEED_HASHES.items():
        _check(args.seed / name, digest)
    for folder in ("notices", "checks"):
        for key, record in metadata[folder].items():
            _check(getattr(args, folder) / key, record["sha256"])
    bars = metadata["sources"]["bars"]["request_params"]
    legacy = bars["legacy_600018"]
    _check(args.archive, legacy["archive_sha256"])
    _check(args.sidecar, legacy["sidecar_sha256"])
    sidecar = json.loads(args.sidecar.read_text())
    if sidecar["csv_sha256"] != legacy["archive_sha256"]:
        raise ValueError("archive does not match the source sidecar")


def legacy_quotes(raw_path: Path, metadata: dict) -> pl.DataFrame:
    """Use quote fields and integer shares for the old issuer, with no successor scaling."""
    source = metadata["sources"]["bars"]["request_params"]["legacy_600018"]
    first, last = map(date.fromisoformat, source["interval"])
    excluded = [date.fromisoformat(s) for s in source["excluded_positive_volume_dates"]]
    raw = pl.read_csv(raw_path, schema_overrides={"date": pl.Date, "volume": pl.Int64})
    return raw.filter(
        (pl.col("symbol") == "600018.SH")
        & pl.col("date").is_between(first, last)
        & ~pl.col("date").is_in(excluded)
        & (pl.col("volume") > 0)
    ).select("date", pl.lit("600018").alias("code"), pl.col(PRICES).round(2), "volume")


def notice_halts(calendar: pl.DataFrame, metadata: dict) -> pl.DataFrame:
    """Expand only the full-session suspensions reviewed against the archived notices."""
    sources = metadata["sources"]
    membership = sources["membership"]["request_params"]
    references = set(membership["delisting_notices"] + membership["merger_notices"])
    intervals = []
    for start, end, notices in sources["halts"]["request_params"]["legacy_600018"]:
        if not notices or end < start or end >= "2006-10-20":
            raise ValueError("invalid legacy halt notice range")
        references.update(notices)
        intervals.append(
            pl.col("date").is_between(date.fromisoformat(start), date.fromisoformat(end))
        )
    if references != set(metadata["notices"]):
        raise ValueError("incomplete or unused notice references")
    return calendar.filter(pl.any_horizontal(intervals)).select(
        "date", pl.lit("600018").alias("code")
    )


def _pre_delisting_halts(checks: Path, calendar: pl.DataFrame) -> pl.DataFrame:
    expected = pl.concat([
        calendar.filter(pl.col("date").is_between(start, end)).select(
            "date", pl.lit(code).alias("code")
        )
        for code, start, end in (
            ("600786", date(2008, 3, 11), date(2008, 3, 17)),
            ("600005", date(2017, 2, 10), date(2017, 2, 13)),
        )
    ])
    halts, invalid = read_baostock_halts(checks / "baostock_delistings.csv", expected)
    if invalid or halts.height != 7 or not halts.equals(expected.sort(KEYS)):
        raise ValueError("missing or conflicting pre-delisting suspension evidence")
    return halts


def _check_legacy_quotes(checks: Path, legacy: pl.DataFrame) -> None:
    rows = []
    for year in (2005, 2006):
        raw = json.loads((checks / f"tx_port_legacy{year}").read_bytes())
        for day, op, close, high, low, lots, *_ in raw["data"]["sh600018"]["day"]:
            if "2005-04-08" <= day < "2006-10-26":
                rows.append((date.fromisoformat(day), float(op), float(high), float(low),
                             float(close), Decimal(lots) * 100))
    if len(rows) != 322 or rows != legacy.sort(KEYS).select("date", *PRICES, "volume").rows():
        raise ValueError("legacy 600018 OHLCV differs from the independent Tencent series")


def _reconcile_bars(args: argparse.Namespace, metadata: dict) -> pl.DataFrame:
    bars = pl.read_parquet(args.base / "bars.parquet")
    legacy = legacy_quotes(args.archive, metadata)
    old = (pl.col("code") == "600018") & (pl.col("date") < date(2006, 10, 26))
    prior = bars.filter(old).select(*KEYS, pl.col(PRICES).round(2))
    if not prior.sort(KEYS).equals(legacy.select(*KEYS, *PRICES).sort(KEYS)):
        raise ValueError("legacy quote keys or cent prices differ from v4")
    _check_legacy_quotes(args.checks, legacy)
    exclusions = metadata["sources"]["bars"]["request_params"]["excluded_early_bars"]
    early = pl.any_horizontal(
        (pl.col("code") == code)
        & pl.col("date").is_between(date.fromisoformat(first), date.fromisoformat(last))
        for code, (first, last) in exclusions.items()
    )
    if bars.filter(early).height != 9:
        raise ValueError("unexpected number of premature addition quotes")
    return pl.concat([bars.filter(~old & ~early), legacy], how="vertical_relaxed").sort(KEYS)


def reconcile(args: argparse.Namespace) -> None:
    output = args.output
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    for source in (args.base, args.seed, args.checks, args.notices):
        if source.resolve() in output.resolve().parents:
            raise ValueError("keep output outside input directories")
    metadata = json.loads(REVIEW.read_text(encoding="utf-8"))
    _verify_inputs(args, metadata)
    calendar = pl.read_csv(args.base / "calendar.csv", schema_overrides={"date": pl.Date})
    halts = pl.read_csv(args.base / "halts.csv", schema_overrides=CSV_TYPES)
    halts = pl.concat([
        halts, notice_halts(calendar, metadata), _pre_delisting_halts(args.checks, calendar),
    ]).sort(KEYS)
    bars = _reconcile_bars(args, metadata)
    if bars.join(halts, on=KEYS, how="semi").height:
        raise ValueError("halt conflicts with an observed quote")
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        for name in SEED_HASHES:
            shutil.copyfile(args.seed / name, stage / name)
        shutil.copyfile(args.base / "calendar.csv", stage / "calendar.csv")
        bars.write_parquet(stage / "bars.parquet")
        halts.write_csv(stage / "halts.csv")
        hashes = {path.name: _sha(path) for path in stage.iterdir()}
        sources = metadata["sources"]
        sources["membership"]["input_sha256"] = SEED_HASHES
        sources["bars"]["input_sha256"] = {"bars.parquet": hashes["bars.parquet"]}
        sources["halts"]["input_sha256"] = {"halts.csv": hashes["halts.csv"]}
        (stage / "sources.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        _validate_sources(stage, hashes)
        _verify_inputs(args, metadata)
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("base", "seed", "checks", "notices", "archive", "sidecar", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    reconcile(parser.parse_args())
