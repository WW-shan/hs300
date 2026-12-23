"""HS300 另类因子扩展的只读预览、增量补洞与研究模板边界。"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import config
from app.api import ext_data
from app.backtest.candidates import CandidateStore
from app.custom.hs300_alt import HS300AltCollector, builder, seeds
from app.extensions import BACKEND_EXTENSION_API_VERSION, ExtCollectorContext
from app.extensions.loader import configure_backend_extensions
from app.factors import ext_factors
from app.factors.registry import isolated_registry
from app.hs300 import current


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "data_dir", tmp_path)
    monkeypatch.setattr(ext_factors, "_frame_cache", {})
    monkeypatch.setattr(ext_factors, "_sync_state", None)
    with isolated_registry():
        yield


def _market(root: Path, dates: list[date]):
    symbols = ["000001.SZ", "000002.SZ"]
    path = root / "instruments" / "instruments.parquet"
    path.parent.mkdir()
    pl.DataFrame({"symbol": symbols}).write_parquet(path)
    for day in dates:
        file = root / "kline_daily_enriched" / f"date={day}" / "part.parquet"
        file.parent.mkdir(parents=True)
        pl.DataFrame(
            {
                "symbol": symbols,
                "date": [day, day],
                "close": [10.0, 20.0],
                "raw_close": [10.0, 20.0],
                "high": [11.0, 21.0],
                "low": [9.0, 19.0],
            }
        ).write_parquet(file)


def _custom_candidate(root: Path):
    return CandidateStore(root).create(
        kind="strategy",
        name="用户留存",
        source_id="hs300_allweather_barbell_p15_c2",
        config={
            "strategy_id": "hs300_allweather_barbell_p15_c2",
            "max_positions": 7,
            "end": "2023-12-29",
        },
        metrics={"annual_return": 0.04},
        status="validated",
        data_as_of="2023-12-29",
    )


def _members() -> current.CurrentMembers:
    return current.CurrentMembers(
        source="csindex",
        as_of="2025-01-03",
        fetched_at=current._now_iso(),
        members=tuple({"symbol": f"{i:06d}.SZ", "name": str(i)} for i in range(1, 301)),
    )


def _install_members(root: Path):
    current._write_cache(root / "hs300" / "current_members.json", _members())


def _snapshot(root: Path):
    return {
        p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
        for p in root.rglob("*")
    }


@pytest.mark.parametrize("day,existing", [(20, False), (18, False), (18, True)])
def test_preview_never_writes_or_refreshes(tmp_path, monkeypatch, day, existing):
    target = date(2026, 12, day)
    _market(tmp_path, [date(2026, 12, 17), date(2026, 12, 18)])
    builder.ensure_hs300_alt_config(tmp_path)
    _custom_candidate(tmp_path)
    if existing:
        part = tmp_path / "ext_data/alt_hs300_v9_live/timeseries/date=2026-12-18/part.parquet"
        part.parent.mkdir(parents=True)
        pl.DataFrame(
            {"symbol": ["600036.SH"], "dividend_yield": [0.03], "cs_spread_60d": [float("nan")]}
        ).write_parquet(part)
    app = FastAPI()
    app.include_router(ext_data.router)
    registry, errors = configure_backend_extensions(FastAPI())
    assert not errors
    app.state.repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    app.state.extension_registry = registry
    monkeypatch.setattr(ext_data, "cn_today", lambda: target)
    monkeypatch.setattr(
        current, "load_current_members", lambda **kw: pytest.fail("preview requested a refresh")
    )
    before = _snapshot(tmp_path)
    generation = ext_factors.cache_generation()
    with TestClient(app) as client:
        response = client.post("/api/ext-data/alt_hs300/pull/test")
    assert response.status_code == 200
    assert _snapshot(tmp_path) == before
    assert ext_factors.cache_generation() == generation
    result = response.json()
    if existing:
        assert result["preview"] == [
            {"symbol": "600036.SH", "dividend_yield": 0.03, "cs_spread_60d": None}
        ]
        assert result["status"] == "ok"
    else:
        assert result["status"] == "skipped" and not result["preview"]


@pytest.mark.parametrize("reverse", [False, True])
def test_missing_members_never_substitutes_instruments_or_historical_sample(
    tmp_path, monkeypatch, reverse
):
    path = tmp_path / "instruments/instruments.parquet"
    path.parent.mkdir()
    names = [f"{i:06d}.SZ" for i in range(1, 502)]
    pl.DataFrame({"symbol": sorted(names, reverse=reverse)}).write_parquet(path)
    expected_cache = tmp_path / "hs300/current_members.json"

    def offline(*, cache_path):
        assert cache_path == expected_cache
        raise current.CurrentMembersError("官方成分不可用")

    monkeypatch.setattr(current, "load_current_members", offline)
    with pytest.raises(current.CurrentMembersError):
        builder._resolve_alt_symbols(tmp_path)
    expected_cache.parent.mkdir()
    expected_cache.write_text('{"members": [{"symbol": "600901.SH"}]}', encoding="utf-8")
    extra = tmp_path / "research/r163_holder_batch/sample.parquet"
    extra.parent.mkdir(parents=True)
    pl.DataFrame({"symbol": ["600900.SH"]}).write_parquet(extra)
    with pytest.raises(current.CurrentMembersError):
        builder._resolve_alt_symbols(tmp_path)


def test_sync_reports_additional_research_symbols(tmp_path):
    _market(tmp_path, [date(2026, 12, 18)])
    _install_members(tmp_path)
    extra = tmp_path / "research/r163_holder_batch/sample.parquet"
    extra.parent.mkdir(parents=True)
    pl.DataFrame({"symbol": ["600900.SH", "000001.SZ", None, "invalid"]}).write_parquet(extra)
    summary = builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False)
    assert summary["symbols"] == 301
    assert summary["research_extra_symbols"] == ["600900.SH"]
    assert summary["members_as_of"] == "2025-01-03"
    part = tmp_path / "ext_data/alt_hs300/timeseries/date=2026-12-18/part.parquet"
    assert pl.read_parquet(part, columns=["symbol"])["symbol"].to_list() == [
        *_members().symbols,
        "600900.SH",
    ]
    result = HS300AltCollector().collect(
        ExtCollectorContext(
            api_version=BACKEND_EXTENSION_API_VERSION,
            data_dir=tmp_path,
            target_date=date(2026, 12, 18),
            config_id="alt_hs300",
            params={"refresh_online": False},
        )
    )
    assert "含额外研究样本 1 只" in result.message


def _existing_part(root: Path, day: date):
    part = root / "ext_data/alt_hs300/timeseries" / f"date={day}" / "part.parquet"
    part.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({"symbol": ["000001.SZ"], "dividend_yield": [0.02]}).write_parquet(part)
    return part


def test_incremental_repairs_holes_without_rewriting_valid_partitions(tmp_path):
    days = [date(2026, 12, d) for d in (14, 15, 16, 17, 18)]
    _market(tmp_path, days)
    _install_members(tmp_path)
    kept = [_existing_part(tmp_path, days[i]) for i in (0, 3)]
    _existing_part(tmp_path, days[2]).write_bytes(b"")
    before = [p.read_bytes() for p in kept]
    summary = builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False)
    assert summary["written_dates"] == ["2026-12-15", "2026-12-16", "2026-12-18"]
    assert summary["latest_date"] == "2026-12-18"
    assert [p.read_bytes() for p in kept] == before
    assert builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False)["written_days"] == 0


def test_force_old_day_keeps_latest_valid_watermark(tmp_path):
    days = [date(2026, 12, d) for d in (16, 17, 18)]
    _market(tmp_path, days)
    _install_members(tmp_path)
    _existing_part(tmp_path, days[0])
    _existing_part(tmp_path, days[1])
    _existing_part(tmp_path, days[2]).write_bytes(b"not parquet")
    result = builder.sync_hs300_alt_incremental(
        tmp_path,
        refresh_online=False,
        target_date=days[0],
        force_target_date=True,
    )
    assert result["written_dates"] == ["2026-12-16"]
    assert result["latest_date"] == "2026-12-17"
    no_op = builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False, target_date=days[0])
    assert no_op["latest_date"] == "2026-12-17"
    assert no_op["written_days"] == 0


def test_invalid_enriched_dates_cannot_advance_a_template(tmp_path):
    _market(tmp_path, [date(2026, 12, d) for d in (17, 18, 20)])
    last = tmp_path / "kline_daily_enriched/date=2026-12-18/part.parquet"
    last.write_bytes(b"not parquet")
    seeded = seeds.seed_hs300_research_pack(tmp_path)
    assert seeded["data_as_of"] == "2026-12-17"
    assert seeds.refresh_seeded_candidate_end_dates(tmp_path, "2026-12-20") == 0
    pl.DataFrame({"symbol": ["000001.SZ"], "close": [4.0]}).write_parquet(last)
    assert seeds.refresh_seeded_candidate_end_dates(tmp_path) == 10
    assert all(row["config"]["end"] == "2026-12-18" for row in CandidateStore(tmp_path).list())


def test_sync_only_reads_price_partitions_within_the_requested_window(tmp_path):
    days = [date(2026, 12, d) for d in (17, 18)]
    _market(tmp_path, days)
    _install_members(tmp_path)
    last = tmp_path / "kline_daily_enriched/date=2026-12-18/part.parquet"
    last.write_bytes(b"not parquet")
    summary = builder.sync_hs300_alt_incremental(
        tmp_path, target_date=days[0], refresh_online=False
    )
    assert summary["written_dates"] == ["2026-12-17"]
    assert last.read_bytes() == b"not parquet"
    last.unlink()
    last.mkdir()
    assert builder._resolve_enriched_dates(tmp_path) == days[:1]


def test_invalid_alt_partitions_are_not_counted_as_completed(tmp_path):
    _existing_part(tmp_path, date(2026, 12, 17))
    empty = _existing_part(tmp_path, date(2026, 12, 18))
    pl.DataFrame({"symbol": ["000001.SZ"]}).write_parquet(empty)
    _existing_part(tmp_path, date(2026, 12, 20))
    summary = builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False)
    assert summary["latest_date"] == "2026-12-17"


def test_formal_sync_does_not_change_user_candidate(tmp_path):
    _market(tmp_path, [date(2026, 12, 18)])
    _install_members(tmp_path)
    before = _custom_candidate(tmp_path)
    builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False)
    assert CandidateStore(tmp_path).list() == [before]


def test_seeded_templates_have_no_synthetic_results_or_date(tmp_path):
    seeded = seeds.seed_hs300_research_pack(tmp_path)
    assert seeded["data_as_of"] is None
    items = CandidateStore(tmp_path).list()
    assert len(items) == 10
    assert all(
        x["status"] == "pending"
        and x["metrics"] == {}
        and x["data_as_of"] is None
        and x["config"]["end"] is None
        for x in items
    )
    marker = json.loads((tmp_path / seeds.SEED_MARKER_REL).read_text())
    assert marker["candidate_ids"] == {x["source_id"]: x["id"] for x in items}
    assert marker["available_through"] is None
    assert seeds.refresh_seeded_candidate_end_dates(tmp_path, "2026-12-22") == 0
    assert CandidateStore(tmp_path).list() == items

    evidence = Path(__file__).resolve().parents[2] / "data/factor_research/research"
    refs = marker["research_references"]
    assert len(refs) == 5
    for ref in refs.values():
        (src,) = evidence.glob(ref["research_id"].lower() + "_*_result.json")
        record = json.loads(src.read_text())
        (run,) = (r for r in record["metrics"]["runs"] if r["run_id"] == ref["run_id"])
        window = run["profile"]["000300.SH"] if "profile" in run else run
        assert ref["start"] == window["start"] and ref["end"] == window["end"]
        assert run["cost"] == "2x" and run["window"] == "full"


def test_refresh_only_advances_unmodified_system_templates(tmp_path):
    seeds.seed_hs300_research_pack(tmp_path)
    store = CandidateStore(tmp_path)
    items = store.list()
    copied = store.create(
        **{k: items[0][k] for k in ("kind", "name", "source_id", "config", "metrics", "data_as_of")}
    )
    store.update(items[1]["id"], name="自定义名称")
    store.update(items[2]["id"], status="validated")
    store.update(items[3]["id"], status="rejected")
    rows = store.list()
    rows[5]["metrics"] = {"annual_return": 0.09}
    rows[6]["config"]["max_positions"] = 7
    rows[7]["config"]["end"] = "2022-12-30"
    store.path.write_text(json.dumps(rows))

    _market(tmp_path, [date(2026, 12, 17), date(2026, 12, 18)])
    _install_members(tmp_path)
    builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False)
    after = store.list()
    assert after[0] == copied
    assert after[2:8] == rows[2:8]
    for i in (1, 8, 9, 10):
        assert after[i]["config"]["end"] == "2026-12-18"
        assert after[i]["data_as_of"] is None and after[i]["metrics"] == {}
        assert after[i]["updated_at"] > rows[i]["updated_at"]
    marker_path = tmp_path / seeds.SEED_MARKER_REL
    marker = json.loads(marker_path.read_text())
    assert marker["available_through"] == "2026-12-18"
    assert all(ref["end"] == "2026-11-05" for ref in marker["research_references"].values())
    assert seeds.refresh_seeded_candidate_end_dates(tmp_path, "2026-12-17") == 0
    assert seeds.refresh_seeded_candidate_end_dates(tmp_path) == 0
    assert store.list() == after and json.loads(marker_path.read_text()) == marker


@pytest.mark.parametrize("marker", ['{"version":2}', '{"version":99}', "invalid"])
def test_unknown_or_unowned_seed_marker_never_claims_candidates(tmp_path, marker):
    seeds.seed_hs300_research_pack(tmp_path)
    store = CandidateStore(tmp_path)
    store.delete(store.list()[0]["id"])
    before = store.path.read_bytes()
    marker_path = tmp_path / seeds.SEED_MARKER_REL
    marker_path.write_text(marker)
    _market(tmp_path, [date(2026, 12, 18)])
    assert seeds.seed_hs300_research_pack(tmp_path)["created_candidates"] == 0
    assert store.path.read_bytes() == before
    assert marker_path.read_text() == marker


def test_unusable_margin_dump_is_preserved(tmp_path):
    path = tmp_path / "szse_2026-12-02.parquet"
    for row, codes in [
        ({"证券代码": "000001", "融资余额": 23, "融券余量": 3}, {}),
        ({"证券代码": "000001", "无关列": 5}, {"000001": "000001.SZ"}),
    ]:
        pl.DataFrame([row]).write_parquet(path)
        before = path.read_bytes()
        builder._sanitize_existing_margin_dir(tmp_path, codes)
        assert path.read_bytes() == before


def test_partial_sync_invalidates_cache_even_if_later_write_fails(tmp_path, monkeypatch):
    _market(tmp_path, [date(2026, 12, 17), date(2026, 12, 18)])
    _install_members(tmp_path)
    builder.ensure_hs300_alt_config(tmp_path)
    write = builder.atomic_write_parquet
    generation = ext_factors.cache_generation()
    other_key = ("other-data-dir", "alt_hs300", "timeseries", ("x",))
    ext_factors._frame_cache[other_key] = ((), pl.DataFrame({"x": [1]}))

    def fail_second(frame, path):
        if path.parent.name == "date=2026-12-18":
            raise OSError("disk full")
        write(frame, path)

    monkeypatch.setattr(builder, "atomic_write_parquet", fail_second)
    with pytest.raises(OSError, match="disk full"):
        builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False)
    assert ext_factors.cache_generation() > generation
    assert other_key in ext_factors._frame_cache
    monkeypatch.setattr(builder, "atomic_write_parquet", write)
    assert builder.sync_hs300_alt_incremental(tmp_path, refresh_online=False)["written_dates"] == [
        "2026-12-18"
    ]


def test_frozen_alt_builder_loads_only_bundled_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # macOS 的 app/custom 可能是符号链接，不能靠扩展模块的真实路径向上查找脚本。
    monkeypatch.setattr(config, "_IS_FROZEN", True)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(builder, "_ALT_MODULE", None)
    with pytest.raises(FileNotFoundError):
        builder.alt_fields()

    source = Path(__file__).resolve().parents[2] / "scripts" / "build_alt_factor_data.py"
    target = tmp_path / "scripts" / source.name
    target.parent.mkdir()
    shutil.copyfile(source, target)
    assert "dividend_yield" in {field.name for field in builder.alt_fields()}
    assert Path(builder._load_alt_script().__file__) == target
