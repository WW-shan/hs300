"""Replay supplied HS300 constituent changes without accessing external data."""

import argparse
import csv
import hashlib
import itertools
import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl

_START_DATE = date(2005, 4, 8)
_A_SHARE_CODE = re.compile(r"[036][0-9]{5}")


def _replay_date(value: object, field: str) -> date:
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if parsed.isoformat() == value:
                return parsed
    raise ValueError(f"{field} must be a valid YYYY-MM-DD date")


def _replay_code(value: object) -> str:
    if not isinstance(value, str) or _A_SHARE_CODE.fullmatch(value) is None:
        raise ValueError("code must contain six ASCII digits and start with 0, 3, or 6")
    return value


def replay(
    calendar: list[str], initial: list[str], events: list[dict[str, str]]
) -> dict[str, tuple[str, ...]]:
    """Apply each complete batch on its effective trading day."""
    days = [_replay_date(day, "calendar date") for day in calendar]
    if not days or days[0] != _START_DATE:
        raise ValueError("calendar must start on 2005-04-08")
    if any(day.weekday() >= 5 for day in days):
        raise ValueError("calendar must not contain weekends")
    if any(previous >= current for previous, current in itertools.pairwise(days)):
        raise ValueError("calendar must be strictly increasing")

    members = {_replay_code(code) for code in initial}
    if len(initial) != 300 or len(members) != 300:
        raise ValueError("initial membership must contain exactly 300 unique codes")

    batches: dict[date, dict[str, str]] = {}
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("each event must be a dictionary")
        published = _replay_date(event.get("publish_date"), "publish_date")
        effective = _replay_date(event.get("effective_date"), "effective_date")
        code = _replay_code(event.get("code"))
        action = event.get("action")
        if action not in ("add", "remove"):
            raise ValueError("action must be add or remove")
        if published > effective:
            raise ValueError(f"publication follows effective date for {code}")
        if effective == days[0] or effective not in days:
            raise ValueError(f"effective date {effective} is outside the calendar span")
        changes = batches.setdefault(effective, {})
        if code in changes:
            raise ValueError(f"duplicate or conflicting change for {code} on {effective}")
        changes[code] = action

    snapshot = tuple(sorted(members))
    result = {}
    for label, day in zip(calendar, days, strict=True):
        if day in batches:
            changes = batches[day]
            additions = {code for code, action in changes.items() if action == "add"}
            removals = changes.keys() - additions
            if len(additions) != len(removals) or additions & members or removals - members:
                raise ValueError(f"invalid member change on {day}")
            members = members - removals | additions
            snapshot = tuple(sorted(members))
        result[label] = snapshot
    return result


KEY = ["date", "symbol", "security_id"]
FIELDS = ["raw_open", "raw_high", "raw_low", "raw_close", "volume_lots"]
# SHA-256 of the 3,098 Shanghai/Shenzhen sessions, ISO dates joined with LF, no trailing LF.
CALENDAR_SHA = "ee2b2bcb4e16627af819d51c9450be9794eec6e7572c4571cb2ab7f2ff11cdf8"


def align(members: pl.DataFrame, bars: pl.DataFrame, halts: pl.DataFrame) -> pl.DataFrame:
    """Preserve each expected member, including days without an observation."""
    for name, frame in (("members", members), ("bars", bars), ("halts", halts)):
        if (
            any(frame.select(KEY).null_count().row(0))
            or frame.select("date", "symbol").is_duplicated().any()
        ):
            raise ValueError(f"{name}: null or duplicate keys")
    low, high = pl.col("raw_low"), pl.col("raw_high")
    bad = bars.filter(
        pl.any_horizontal(
            [pl.col(c).is_null() | ~pl.col(c).is_finite() | (pl.col(c) <= 0) for c in FIELDS]
        )
        | (low > pl.min_horizontal("raw_open", "raw_close"))
        | (high < pl.max_horizontal("raw_open", "raw_close"))
    )
    if bad.height:
        raise ValueError("invalid unadjusted price or volume")
    if bars.join(halts, on=["date", "symbol"], how="semi").height:
        raise ValueError("trading status conflicts with prices")
    for frame in (bars, halts):
        matched = frame.select(KEY).join(members, on=["date", "symbol"], how="inner")
        if matched.filter(pl.col("security_id") != pl.col("security_id_right")).height:
            raise ValueError("security identity mismatch")
    panel = members.join(bars, on=KEY, how="left").join(
        halts.with_columns(pl.lit(True).alias("_halted")), on=KEY, how="left"
    )
    status = (
        pl.when(pl.col("raw_close").is_not_null())
        .then(pl.lit("observed"))
        .when(pl.col("_halted"))
        .then(pl.lit("halted"))
        .otherwise(pl.lit("unknown"))
    )
    return panel.with_columns(status.alias("status")).drop("_halted").sort("date", "symbol")


def _keys(frame: pl.DataFrame) -> pl.DataFrame:
    if frame.filter(~pl.col("code").str.contains(r"^[036][0-9]{5}$")).height:
        raise ValueError("invalid stock code")
    code = pl.col("code")
    symbol = code + pl.when(code.str.starts_with("6")).then(pl.lit(".SH")).otherwise(pl.lit(".SZ"))
    # Separate the old security from the successor. No conversion return is imputed.
    legacy = (code == "600018") & (pl.col("date") < date(2006, 10, 26))
    return frame.with_columns(
        symbol.alias("symbol"),
        pl.when(legacy).then(pl.lit("600018.SH:legacy")).otherwise(symbol).alias("security_id"),
    ).drop("code")


def _sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# Byte-identical CSV output of seed(), including its effective-date corrections.
SEED_HASHES = {
    "initial.csv": "77e034c058e04d376b7e47cda7cfc0494fe9e8aec8691540992197f7fd1ce6af",
    "events.csv": "14a20cf7a158214e01a2a2f5937e7f7c01053c1e7ab9f0e74a2baabaff404d91",
}


def membership(source: Path) -> pl.DataFrame:
    days = [row["date"] for row in _rows(source / "calendar.csv")]
    if hashlib.sha256("\n".join(days).encode()).hexdigest() != CALENDAR_SHA:
        raise ValueError("expected the complete 2005-04-08 to 2017-12-29 trading calendar")
    for name, expected in SEED_HASHES.items():
        if _sha(source / name) != expected:
            raise ValueError(f"{name} differs from the pinned seed; regenerate with --seed")
    initial = [r["code"] for r in _rows(source / "initial.csv")]
    events = _rows(source / "events.csv")
    if len(events) != 1212:
        raise ValueError("expected the complete 2005-17 event set (606 replacements)")
    history = replay(days, initial, events)
    if len(set().union(*history.values())) != 744:
        raise ValueError("expected 744 unique symbols in the reconstruction")
    return _keys(
        pl.DataFrame({"date": days, "code": list(history.values())})
        .explode("code", empty_as_null=False)
        .with_columns(pl.col("date").str.to_date("%Y-%m-%d"))
    )


def _apply_delisting_dates(events: list[dict[str, str]]) -> None:
    # These three notices take effect on delisting, not the next session after publication.
    for row in events:
        announcement = row["ann_id"]
        if announcement == "92":
            row["effective_date"] = (
                "2006-04-24" if row["code"] in {"600002", "600627"} else "2006-04-21"
            )
        elif announcement == "792":
            row["effective_date"] = "2011-08-23"
        elif announcement == "6802":
            row["effective_date"] = "2015-05-20"


def seed(source: Path) -> None:
    """Convert the two pinned, locally supplied reconstruction CSVs. No download."""
    intervals = source / "csi300_membership_intervals.csv"
    adjustments = source / "csi300_adjustment_events.csv"
    if (_sha(intervals), _sha(adjustments)) != (
        "a256ff024788845b319bd03afe0a23406954af0a0ce0c81de10965cedfb1aa17",
        "f70d710d41351ff5982ee17868b3555650e562b416bb92d2fea7dfd4ad8216f9",
    ):
        raise ValueError("unexpected membership version; review effective dates before importing")
    initial = [{"code": r["code"]} for r in _rows(intervals) if r["start_date"] == "2005-04-08"]
    events = [
        r
        for r in _rows(adjustments)
        if r["pending"] == "False" and r["effective_date"] < "2018-01-01"
    ]
    _apply_delisting_dates(events)
    symbols = {r["code"] for r in initial + events}
    for name in ("initial.csv", "events.csv", "symbols.txt"):
        if (source / name).exists() or (source / name).is_symlink():
            raise FileExistsError(name)
    for name, fields, rows in (
        ("initial.csv", ["code"], initial),
        ("events.csv", ["ann_id", "publish_date", "effective_date", "action", "code"], events),
    ):
        with (source / name).open("x", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
    with (source / "symbols.txt").open("x", encoding="utf-8") as out:
        out.writelines(c + "\n" for c in sorted(symbols))


def build(source: Path, output: Path) -> dict:
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if source.resolve() in output.resolve().parents:
        raise ValueError("keep output outside the input directory")
    names = [
        "initial.csv",
        "events.csv",
        "calendar.csv",
        "halts.csv",
        "bars.parquet",
        "sources.json",
    ]
    hashes = {n: _sha(source / n) for n in names}
    origin = json.loads((source / "sources.json").read_text(encoding="utf-8"))
    if not isinstance(origin, dict) or not origin:
        raise ValueError("missing source metadata")
    members = membership(source)
    halts = _keys(
        pl.read_csv(
            source / "halts.csv", schema_overrides={"code": pl.String, "date": pl.Date}
        ).select("date", "code")
    )
    bars = _keys(
        pl.read_parquet(
            source / "bars.parquet",
            columns=["date", "code", "open", "high", "low", "close", "volume"],
        ).select(
            pl.col("date").cast(pl.String).str.to_date("%Y-%m-%d"),
            "code",
            *[
                pl.col(k).cast(pl.Float64).alias("raw_" + k)
                for k in ("open", "high", "low", "close")
            ],
            pl.col("volume").cast(pl.Float64),
        )
    )
    if bars.filter(pl.col("volume") != pl.col("volume").floor()).height:
        raise ValueError("volume must be in whole shares")
    bars = bars.with_columns((pl.col("volume") / 100).alias("volume_lots")).drop("volume")
    panel = align(members, bars, halts)
    if any(_sha(source / n) != v for n, v in hashes.items()):
        raise ValueError("input changed while building snapshot")
    counts = dict(panel.group_by("status").len().sort("status").rows())
    if not counts.get("observed"):
        raise ValueError("no member quotes")
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)
        panel.write_parquet(stage / "daily.parquet")
        panel.filter(pl.col("status") != "observed").select(*KEY, "status").write_csv(
            stage / "gaps.csv"
        )
        coverage = (
            panel.group_by("date")
            .agg(
                *[(pl.col("status") == k).sum().alias(k) for k in ("observed", "halted", "unknown")]
            )
            .sort("date")
        )
        coverage.write_csv(stage / "coverage.csv")
        manifest = {
            "start": str(panel["date"].min()),
            "end": str(panel["date"].max()),
            "membership": "reconstruction_proxy",
            "volume_unit": "lots_100_shares",
            "sessions": coverage.height,
            "symbols": panel["symbol"].n_unique(),
            "rows": panel.height,
            "status": counts,
            "input_sha256": hashes,
            "sources": origin,
            "output_sha256": {
                n: _sha(stage / n) for n in ("daily.parquet", "gaps.csv", "coverage.csv")
            },
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument(
        "--seed", action="store_true", help="prepare lists from local pinned membership files"
    )
    args = parser.parse_args()
    if args.seed:
        seed(args.source)
    else:
        print(build(args.source, args.output)["status"])
