import importlib.util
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
    import json

    source = tmp_path / "input"
    source.mkdir()
    members, _, _ = inputs()
    monkeypatch.setattr(
        m, "membership", lambda _: members.with_columns(pl.col("symbol").alias("security_id"))
    )
    for filename in ("initial.csv", "events.csv", "calendar.csv"):
        (source / filename).write_text("fixture")
    (source / "sources.json").write_text('{"sample":"synthetic"}')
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
    out = tmp_path / "snapshot"
    manifest = m.build(source, out)
    assert manifest["status"] == dict(observed=1, halted=1, unknown=1)
    assert json.loads((out / "manifest.json").read_text()) == manifest
    assert (
        pl.read_parquet(out / "daily.parquet")
        .filter(pl.col("symbol") == "000002.SZ")["volume_lots"]
        .item()
        == 21
    )
    assert m.build(source, tmp_path / "again") == manifest
    with pytest.raises(FileExistsError):
        m.build(source, out)
    with pytest.raises(ValueError, match="outside"):
        m.build(source, source / "inside")
    bars = source / "bars.parquet"
    pl.read_parquet(bars).with_columns(pl.lit(2100.00005).alias("volume")).write_parquet(bars)
    with pytest.raises(ValueError, match="whole shares"):
        m.build(source, tmp_path / "fractional")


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
