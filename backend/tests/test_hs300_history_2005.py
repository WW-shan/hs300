import hashlib
import importlib.util
import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/prepare_hs300_history_2005.py"
spec = importlib.util.spec_from_file_location("hs300_history_2005", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


CALENDAR = ["2005-04-08", "2005-04-11", "2005-04-12", "2005-04-13"]
INITIAL = [f"{i:06d}" for i in range(1, 301)]


def _events(*changes, publish="2005-04-08", effective="2005-04-12"):
    return [
        dict(publish_date=publish, effective_date=effective, code=code, action=action)
        for code, action in changes
    ]


def test_replay_swaps_only_on_effective_date():
    events = _events(
        ("600001", "add"), ("300001", "add"), ("000001", "remove"), ("000002", "remove")
    )
    result = m.replay(CALENDAR, INITIAL, events)
    assert set(result) == set(CALENDAR)
    before = set(INITIAL)
    after = (before - {"000001", "000002"}) | {"600001", "300001"}
    for day, expected in zip(CALENDAR, (before, before, after, after), strict=True):
        assert isinstance(result[day], tuple)
        assert len(result[day]) == 300
        assert set(result[day]) == expected


@pytest.mark.parametrize(
    "calendar",
    [
        CALENDAR[1:],
        [CALENDAR[0], CALENDAR[2], CALENDAR[1]],
        [CALENDAR[0], CALENDAR[0]],
        [CALENDAR[0], "2005-4-11"],
    ],
)
def test_replay_rejects_invalid_calendar(calendar):
    with pytest.raises(ValueError):
        m.replay(calendar, INITIAL, [])


@pytest.mark.parametrize(
    "initial",
    [
        INITIAL[:-1],
        [*INITIAL, "600001"],
        [*INITIAL[:-1], INITIAL[0]],
        *([*INITIAL[:-1], code] for code in ("60001", "60000X", "200001")),
    ],
)
def test_replay_rejects_invalid_initial_members(initial):
    with pytest.raises(ValueError):
        m.replay(CALENDAR, initial, [])


@pytest.mark.parametrize(
    "events",
    [
        _events(("600001", "add")),
        _events(("000001", "remove"), ("600001", "add")) * 2,
        _events(("000001", "remove"), ("000001", "add")),
        _events(("000001", "remove"), ("000002", "add")),
        _events(("600002", "remove"), ("600001", "add")),
        _events(("000001", "remove")) + _events(("600001", "add"), effective="2005-04-13"),
        _events(("000001", "remove"), ("600001", "add"), publish="2005-04-13"),
    ],
)
def test_replay_rejects_invalid_event_batches(events):
    with pytest.raises(ValueError):
        m.replay(CALENDAR, INITIAL, events)


def inputs():
    members = pl.DataFrame(
        {
            "date": [date(2005, 4, 8)] * 3,
            "symbol": ["600018.SH", "000001.SZ", "000002.SZ"],
            "security_id": ["old", "a", "b"],
        }
    )
    bars = members[:1].with_columns(
        pl.lit(10.0).alias("raw_open"),
        pl.lit(12.0).alias("raw_high"),
        pl.lit(9.0).alias("raw_low"),
        pl.lit(11.0).alias("raw_close"),
        pl.lit(5.0).alias("volume_lots"),
    )
    return members, bars, members[1:2]


def test_missing_is_not_a_halt_or_zero_price():
    members, bars, halts = inputs()
    result = m.align(members, bars, halts)
    assert result["status"].to_list() == ["halted", "unknown", "observed"]
    assert result["raw_close"].to_list() == [None, None, 11.0]
    with pytest.raises(ValueError):
        m.align(members, pl.concat([bars, bars]), halts)
    with pytest.raises(ValueError):
        m.align(members, bars, members[:1])
    with pytest.raises(ValueError):
        m.align(members, bars.with_columns(pl.lit("new").alias("security_id")), halts)
    extra_bar = bars.with_columns(pl.lit(date(2005, 4, 11)).alias("date"))
    with pytest.raises(ValueError, match="outside the membership calendar"):
        m.align(members, pl.concat([bars, extra_bar]), halts)
    extra_halt = members[:1].with_columns(pl.lit(date(2005, 4, 11)).alias("date"))
    with pytest.raises(ValueError, match="outside the membership calendar"):
        m.align(members, bars, pl.concat([halts, extra_halt]))


@pytest.mark.parametrize(
    ("col", "bad"),
    [
        ("raw_low", 12.0),
        ("raw_high", 10.0),
        ("raw_open", float("nan")),
        ("raw_close", float("inf")),
        ("volume_lots", 0.0),
    ],
)
def test_bad_quotes_fail_closed(col, bad):
    members, bars, halts = inputs()
    with pytest.raises(ValueError):
        m.align(members, bars.with_columns(pl.lit(bad).alias(col)), halts)


def test_build_snapshot_and_reject_overwrite(tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    members, _, _ = inputs()
    monkeypatch.setattr(
        m,
        "membership",
        lambda _: members.with_columns(
            pl.when(pl.col("symbol") == "600018.SH")
            .then(pl.lit("600018.SH:legacy"))
            .otherwise(pl.col("symbol"))
            .alias("security_id")
        ),
    )
    for filename in ("initial.csv", "events.csv", "calendar.csv"):
        (source / filename).write_text("fixture")
    (source / "halts.csv").write_text("date,code\n2005-04-08,000001\n")
    pl.DataFrame(
        dict(
            date=["2005-04-08"],
            code=["000002"],
            open=[8],
            high=[9],
            low=[7],
            close=[8.5],
            volume=[2100],
        )
    ).write_parquet(source / "bars.parquet")
    inputs_by_source = {
        "membership": ["initial.csv", "events.csv"],
        "calendar": ["calendar.csv"],
        "bars": ["bars.parquet"],
        "halts": ["halts.csv"],
    }
    records = {}
    for name, files in inputs_by_source.items():
        records[name] = {
            "origin": f"test fixture {name}",
            "retrieved_at_utc": "2026-12-24T00:00:00Z",
            "request_params": {},
            "coverage": {"start": "2005-04-08", "end": "2017-12-29"},
            "missing_reasons": [],
            "input_sha256": {
                filename: hashlib.sha256((source / filename).read_bytes()).hexdigest()
                for filename in files
            },
        }
    (source / "sources.json").write_text(
        json.dumps({"schema_version": 1, "sources": records}), encoding="utf-8"
    )
    out = tmp_path / "snapshot"
    manifest = m.build(source, out)
    assert manifest["status"] == dict(observed=1, halted=1, unknown=1)
    assert json.loads((out / "manifest.json").read_text()) == manifest
    assert manifest["source_metadata_sha256"] == manifest["input_sha256"]["sources.json"]
    assert manifest["security_identity"]["return_chaining_allowed"] is False
    assert manifest["security_identity"]["status_counts"] == {
        "reviewed_split": 1, "unverified": 2
    }
    assert manifest["security_identity"]["reviewed_split_security_ids"] == [
        "600018.SH:legacy", "600018.SH"
    ]
    assert manifest["security_identity"]["unverified_symbols"] == ["000001.SZ", "000002.SZ"]
    snapshot = pl.read_parquet(out / "daily.parquet")
    assert snapshot.filter(pl.col("symbol") == "000002.SZ")["volume_lots"].item() == 21
    assert snapshot["return_chaining_allowed"].to_list() == [False, False, False]
    assert m.build(source, tmp_path / "again") == manifest
    with pytest.raises(FileExistsError):
        m.build(source, out)
    with pytest.raises(ValueError, match="outside"):
        m.build(source, source / "inside")
    bars = source / "bars.parquet"
    pl.read_parquet(bars).with_columns(pl.lit(2100.00005).alias("volume")).write_parquet(bars)
    records["bars"]["input_sha256"]["bars.parquet"] = hashlib.sha256(bars.read_bytes()).hexdigest()
    (source / "sources.json").write_text(
        json.dumps({"schema_version": 1, "sources": records}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="whole shares"):
        m.build(source, tmp_path / "fractional")


def test_source_metadata_is_required_bound_and_utc(tmp_path):
    names = ["initial.csv", "events.csv", "calendar.csv", "halts.csv", "bars.parquet"]
    hashes = {}
    for name in names:
        path = tmp_path / name
        path.write_bytes(name.encode())
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()

    records = {}
    for source_name, files in m._SOURCE_INPUTS.items():
        records[source_name] = {
            "origin": f"fixture {source_name}",
            "retrieved_at_utc": "2026-12-24T00:00:00Z",
            "request_params": {},
            "coverage": {"start": "2005-04-08", "end": "2017-12-29"},
            "missing_reasons": [],
            "input_sha256": {name: hashes[name] for name in files},
        }
    metadata = {"schema_version": 1, "sources": records}
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(metadata), encoding="utf-8")
    hashes["sources.json"] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert m._validate_sources(tmp_path, hashes) == metadata

    broken_cases = [
        {"sample": "synthetic"},
        {
            **metadata,
            "sources": {
                **records,
                "bars": {**records["bars"], "retrieved_at_utc": "unknown"},
            },
        },
        {
            **metadata,
            "sources": {
                **records,
                "bars": {**records["bars"], "retrieved_at_utc": "2026-12-24T08:00:00+08:00"},
            },
        },
        {
            **metadata,
            "sources": {
                **records,
                "bars": {key: value for key, value in records["bars"].items() if key != "origin"},
            },
        },
        {
            **metadata,
            "sources": {
                **records,
                "halts": {
                    **records["halts"],
                    "coverage": {"start": "2005-04-09", "end": "2017-12-29"},
                },
            },
        },
        {
            **metadata,
            "sources": {
                **records,
                "bars": {
                    **records["bars"],
                    "input_sha256": {"bars.parquet": "0" * 64},
                },
            },
        },
    ]
    for broken in broken_cases:
        path.write_text(json.dumps(broken), encoding="utf-8")
        with pytest.raises(ValueError):
            m._validate_sources(tmp_path, hashes)


def test_identity_change_and_calendar_gaps(tmp_path):
    day = pl.DataFrame({"date": [date(2006, 9, 25), date(2006, 10, 26)], "code": ["600018"] * 2})
    assert m._keys(day)["security_id"].n_unique() == 2
    (tmp_path / "calendar.csv").write_text("date\n2005-04-08\n2017-12-29\n")
    with pytest.raises(ValueError, match="complete"):
        m.membership(tmp_path)
    with pytest.raises(ValueError):
        m.replay(
            CALENDAR,
            INITIAL,
            _events(("000001", "remove"), ("600000", "add"), effective="2005-04-10"),
        )


def test_delistings_do_not_use_the_session_after_announcement():
    events = [
        dict(ann_id=notice, code=code, effective_date=day)
        for notice, code, day in [
            ("92", "000406", "2006-04-17"),
            ("92", "600627", "2006-04-17"),
            ("92", "600002", "2006-04-17"),
            ("92", "000793", "2006-04-17"),
            ("792", "600631", "2011-08-08"),
            ("6802", "601299", "2015-05-15"),
            ("6271", "000562", "2015-01-26"),
        ]
    ]
    m._apply_delisting_dates(events)
    assert [r["effective_date"] for r in events] == [
        "2006-04-21",
        "2006-04-24",
        "2006-04-24",
        "2006-04-21",
        "2011-08-23",
        "2015-05-20",
        "2015-01-26",
    ]


def test_reject_shifted_rebalance_batch(tmp_path, monkeypatch):
    import hashlib

    (tmp_path / "calendar.csv").write_text("date\n" + "\n".join(CALENDAR))
    monkeypatch.setattr(m, "CALENDAR_SHA", hashlib.sha256("\n".join(CALENDAR).encode()).hexdigest())
    # The rescheduled batch still passes the generic replay checks.
    shifted = _events(("000001", "remove"), ("600000", "add"), effective="2005-04-13")
    assert "000001" in m.replay(CALENDAR, INITIAL, shifted)["2005-04-12"]
    (tmp_path / "initial.csv").write_text("code\n" + "\n".join(INITIAL))
    (tmp_path / "events.csv").write_text(
        "publish_date,effective_date,code,action\n"
        + "".join("{publish_date},{effective_date},{code},{action}\n".format(**x) for x in shifted)
    )
    original = (tmp_path / "events.csv").read_bytes().replace(b"2005-04-13", b"2005-04-12")
    monkeypatch.setattr(m, "SEED_HASHES", {"events.csv": hashlib.sha256(original).hexdigest()})
    with pytest.raises(ValueError, match="pinned"):
        m.membership(tmp_path)
