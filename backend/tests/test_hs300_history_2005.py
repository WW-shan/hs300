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


def test_port_merger_separates_suspended_stock_from_unlisted_transition():
    days = [date(2006, 10, n) for n in (19, 20, 23, 24, 25, 26)]
    members = m._keys(pl.DataFrame({"date": days, "code": ["600018"] * 6}))
    _, sample, _ = inputs()
    bars = members.tail(1).hstack(sample.select(m.FIELDS))
    result = m.align(members, bars, members.head(1))
    assert result["security_id"].to_list() == [
        "600018.SH:legacy", *(["600018.SH:transition"] * 4), "600018.SH",
    ]
    assert result["status"].to_list() == ["halted", *(["merger_transition"] * 4), "observed"]
    assert result.select(m.FIELDS).null_count().row(0) == (5, 5, 5, 5, 5)
    # On October 19 the old stock was still listed. Its halt needs separate evidence.
    assert m.align(members, bars, members.clear())["status"][0] == "unknown"
    with pytest.raises(ValueError, match="transition"):
        m.align(members, bars, members.head(2))
    with pytest.raises(ValueError, match="transition"):
        m.align(members, members.slice(4, 1).hstack(sample.select(m.FIELDS)), members.clear())


def test_delistings_do_not_use_the_session_after_announcement():
    events = [
        dict(ann_id=notice, code=code, effective_date=day)
        for notice, code, day in [
            ("92", "000406", "2006-04-17"),
            ("92", "600627", "2006-04-17"),
            ("92", "600002", "2006-04-17"),
            ("92", "000793", "2006-04-17"),
            ("38", "600786", "2008-03-11"),
            ("38", "000301", "2008-03-11"),
            ("792", "600631", "2011-08-08"),
            ("6802", "601299", "2015-05-15"),
            ("6802", "300003", "2015-05-15"),
            ("4794", "600005", "2017-02-10"),
            ("4794", "600549", "2017-02-10"),
            ("6271", "000562", "2015-01-26"),
        ]
    ]
    m._apply_delisting_dates(events)
    assert [r["effective_date"] for r in events] == [
        "2006-04-21",
        "2006-04-24",
        "2006-04-24",
        "2006-04-21",
        "2008-03-18",
        "2008-03-18",
        "2011-08-23",
        "2015-05-20",
        "2015-05-21",
        "2017-02-14",
        "2017-02-14",
        "2015-01-26",
    ]


def test_steel_removals_precede_replacements_in_regular_review():
    days = ["2005-04-08", "2009-12-28", "2009-12-29", "2009-12-30", "2009-12-31", "2010-01-04"]
    initial = [*INITIAL[:-2], "600001", "600357"]
    events = _events(
        ("600001", "remove"), ("600357", "remove"), ("600246", "add"), ("600312", "add"),
        publish="2009-12-29", effective="2010-01-04",
    )
    for event in events:
        event["ann_id"] = "1335"
    events.extend(
        dict(event, ann_id="regular")
        for event in _events(("000001", "remove"), ("600999", "add"), effective="2010-01-04")
    )
    m._apply_delisting_dates(events)
    result = m.replay(days, initial, events)
    assert set(result["2009-12-28"]) == set(initial)
    for day in days[2:5]:
        assert set(result[day]) == set(INITIAL[:-2])
    assert set(result["2010-01-04"]) == {*INITIAL[1:-2], "600246", "600312", "600999"}
    events[2]["effective_date"] = "2009-12-29"
    with pytest.raises(ValueError, match="incomplete deferred"):
        m.replay(days, initial, events)


def test_may_2015_replacements_enter_on_first_session_in_basket():
    days = ["2005-04-08", "2015-05-19", "2015-05-20", "2015-05-21"]
    initial = [*INITIAL[:-2], "600832", "601299"]
    events = _events(
        ("600832", "remove"), ("601299", "remove"), ("000738", "add"), ("300003", "add"),
        publish="2015-05-14", effective="2015-05-15",
    )
    for event in events:
        event["ann_id"] = "6802"
    m._apply_delisting_dates(events)
    result = m.replay(days, initial, events)
    assert set(result[days[1]]) == set(initial)
    assert set(result[days[2]]) == set(INITIAL[:-2])
    assert set(result[days[3]]) == {*INITIAL[:-2], "000738", "300003"}


@pytest.mark.parametrize(("code", "day"), [
    ("600001", date(2009, 12, 29)), ("600357", date(2009, 12, 31)),
    ("600832", date(2015, 5, 20)), ("601299", date(2015, 5, 20)),
])
def test_pending_slots_do_not_accept_prices_or_halts(code, day):
    slot = m._keys(pl.DataFrame({"date": [day], "code": [code]}))
    _, sample, _ = inputs()
    bars = slot.hstack(sample.select(m.FIELDS))
    row = m.align(slot, bars.clear(), slot.clear()).row(0, named=True)
    assert row["security_id"] == code + ".SH:pending_replacement"
    assert row["status"] == "pending_replacement" and all(row[k] is None for k in m.FIELDS)
    with pytest.raises(ValueError, match="pending replacement"):
        m.align(slot, bars, slot.clear())
    with pytest.raises(ValueError, match="pending replacement"):
        m.align(slot, bars.clear(), slot)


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


def test_historical_port_quotes_use_legacy_volume_and_exclude_conflicting_halt(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    from reconcile_hs300_history_2005 import legacy_quotes, notice_halts

    calendar = pl.DataFrame({"date": [
        date(2006, 5, 29), date(2006, 5, 30), date(2006, 6, 5), date(2006, 6, 6),
        date(2006, 9, 25), date(2006, 9, 26), date(2006, 10, 19), date(2006, 10, 20),
    ]})
    metadata = json.loads((SCRIPT.parents[1] / "docs/hs300-history-2005-v6-sources.json").read_text())
    halts = notice_halts(calendar, metadata)
    assert halts["date"].to_list() == [
        date(2006, 5, 30), date(2006, 6, 5), date(2006, 9, 26), date(2006, 10, 19),
    ]
    raw = tmp_path / "archive.csv"
    raw.write_text(
        "date,symbol,open,high,low,close,volume\n"
        "2006-05-29,600018.SH,14.39,15.4700003,14.38,15.47,39227569\n"
        "2006-05-30,600018.SH,14.39,15.47,14.38,15.47,39227\n"
        "2006-06-05,600018.SH,15.47,15.47,15.47,15.47,0\n"
        "2006-06-06,600018.SH,17.02,17.02,17.02,17.02,1171347\n"
        "2006-10-26,600018.SH,3.67,3.94,3.62,3.79,323617530\n"
    )
    bars = legacy_quotes(raw, metadata)
    assert bars.select("date", "code", "high", "volume").rows() == [
        (date(2006, 5, 29), "600018", 15.47, 39227569),
        (date(2006, 6, 6), "600018", 17.02, 1171347),
    ]
    metadata["notices"].pop("17199032")
    with pytest.raises(ValueError, match="notice"):
        notice_halts(calendar, metadata)


def test_reconciliation_rejects_changed_inputs_and_preserves_existing_outputs(tmp_path, monkeypatch):
    from argparse import Namespace

    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    from reconcile_hs300_history_2005 import reconcile

    output = tmp_path / "snapshot"
    base = tmp_path / "v4"
    base.mkdir()
    (base / "sources.json").write_text("{}")
    args = Namespace(base=base, seed=base, checks=base, notices=base, output=output)
    with pytest.raises(ValueError, match=r"SHA-256 mismatch for sources\.json"):
        reconcile(args)
    assert not output.exists()
    output.mkdir()
    with pytest.raises(FileExistsError):
        reconcile(args)


def test_reconciliation_only_adds_verified_pre_delisting_halts(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    from reconcile_hs300_history_2005 import _pre_delisting_halts

    days = [date(2008, 3, n) for n in (11, 12, 13, 14, 17)] + [date(2017, 2, n) for n in (10, 13)]
    calendar = pl.DataFrame({"date": days})
    path = tmp_path / "baostock_delistings.csv"
    raw = (
        "date,code,volume,tradestatus\n"
        + "".join(f"{d},sh.600786,0,0\n" for d in days[:5])
        + "".join(f"{d},sh.600005,0,0\n" for d in days[5:])
        + "2017-02-14,sh.600005,,0\n2017-02-13,sh.000300,12014453800,1\n"
    )
    path.write_text(raw)
    assert _pre_delisting_halts(tmp_path, calendar)["date"].to_list() == days
    for invalid in (",,0", ",0,1", ",20,0"):
        path.write_text(raw.replace(",0,0", invalid, 1))
        with pytest.raises(ValueError, match="pre-delisting"):
            _pre_delisting_halts(tmp_path, calendar)
