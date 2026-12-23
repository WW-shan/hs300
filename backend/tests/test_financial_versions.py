from datetime import date

import polars as pl
import pytest

from app.custom.assistant import tools
from app.services import financial_analyzer, stock_analyzer
from app.services import financial_sync as fs
from app.services.financial_versions import ReportConflictError, select_reports


def _rows():
    return pl.DataFrame({
        "symbol": ["001299.SZ"] * 5,
        "period_end": ["2024-03-31", "2024-03-31", "2023-12-31", "2023-09-30", "2023-06-30"],
        "announce_date": ["2024-04-28", "2024-08-27", "2024-04-03", "2023-10-30", "2023-08-30"],
        "income": [10, -20, 7, 8, 9],
        "eps": [1, None, 3, 4, 5],
    })


def test_full_then_incremental_preserves_versions_and_rejects_conflicts(tmp_path, monkeypatch):
    source = _rows()
    symbol = "001299.SZ"
    table = "income"
    monkeypatch.setattr(fs, "_fetch_table", lambda *a, **k: pl.concat([source, source.head(1)]))
    for _ in range(2):
        assert fs._sync_history_table_for_symbols(table, [symbol], tmp_path, None) == 5
    raw = fs.get_financial_df(tmp_path, table)
    before = select_reports(raw, symbol, table, 1, as_of=date(2024, 8, 26))
    assert before["income"].item() == 10
    first = financial_analyzer._load_stock_financials(tmp_path, symbol)[table]
    assert len(first) == 4
    assert first[0]["income"] == -20 and first[0]["eps"] is None
    assert first[0]["restated"] and first[0]["versions_available"] == 2
    assert first[0]["selected_announce_date"] == "2024-08-27"
    assert stock_analyzer._load_financials(tmp_path, symbol)[table] == first[:2]
    ctx = tools.ToolContext.build(data_dir=tmp_path)
    args = {"symbol": symbol, "table": table, "as_of": "2024-08-26"}
    assert tools._get_financials(args, ctx)["rows"][-1]["income"] == 10
    conflict = source.slice(1, 1).with_columns(pl.lit(88, dtype=pl.Int64).alias("income"))
    with pytest.raises(ReportConflictError, match="公告版本冲突"):
        select_reports(pl.concat([source, conflict]), symbol, table, 1)


@pytest.mark.parametrize("legacy_source", [False, True])
def test_incremental_write_does_not_hide_ann_date_versions(tmp_path, monkeypatch, legacy_source):
    symbol = "001299.SZ"
    initial, revision = _rows().head(1), _rows().slice(1, 1)
    if legacy_source:
        revision = revision.rename({"announce_date": "ann_date"})
    else:
        initial = initial.rename({"announce_date": "ann_date"})
    fs._write_table("income", initial, tmp_path)
    monkeypatch.setattr(fs, "_fetch_table", lambda *a, **kw: revision)
    for _ in range(2):
        assert fs._sync_history_table_for_symbols("income", [symbol], tmp_path, None) == 2
        history = fs.get_financial_df(tmp_path, "income")
        assert select_reports(history, symbol, "income", 1, as_of=date(2024, 7, 1))["income"].to_list() == [10]
        assert select_reports(history, symbol, "income", 1, as_of=date(2024, 8, 27))["income"].to_list() == [-20]


def test_mixed_announcement_columns_recover_previously_hidden_versions():
    mixed = pl.concat([
        _rows().head(1).rename({"announce_date": "ann_date"}),
        _rows().slice(1, 1),
    ], how="diagonal")
    before = select_reports(mixed, "001299.SZ", "income", 1, as_of=date(2024, 7, 1))
    after = select_reports(mixed, "001299.SZ", "income", 1, as_of=date(2024, 8, 27))
    assert before["income"].to_list() == [10]
    assert after["versions_available"].to_list() == [2]
    assert after["income"].to_list() == [-20]


def test_mixed_aliases_do_not_hide_revisions_or_rewrite_identical_history(tmp_path, monkeypatch):
    symbol = "001299.SZ"
    path = tmp_path / "financials/income/part.parquet"
    path.parent.mkdir(parents=True)
    original = _rows().head(3).with_columns(
        pl.Series("announce_date", ["2024-04-28", None, "2024-04-03"]),
        pl.Series("ann_date", ["2024-04-25", "20240827", "20240403"]),
    )
    original.write_parquet(path)
    before = path.read_bytes()
    batch = _rows().slice(1, 2)
    monkeypatch.setattr(fs, "_fetch_table", lambda *a, **kw: batch)
    counts = {}
    fs._sync_history_table_for_symbols("income", [symbol], tmp_path, None, counts=counts)
    assert counts == {"added": 0, "revised": 0}
    assert path.read_bytes() == before

    batch = _rows().slice(3, 1)
    fs._sync_history_table_for_symbols("income", [symbol], tmp_path, None, counts=counts)
    stored = pl.read_parquet(path)
    assert counts == {"added": 1, "revised": 0}
    # 双列相异时保留原凭证，只有旧列的修订写入统一的公告日期。
    assert stored.filter(pl.col("income") == 10).select("announce_date", "ann_date").row(0) == (
        "2024-04-28", "2024-04-25",
    )
    assert stored.filter(pl.col("income") == -20)["announce_date"].item() == "2024-08-27"
    assert select_reports(stored, symbol, "income", 1)["versions_available"].item() == 2
    batch = original
    fs._sync_history_table_for_symbols("income", [symbol], tmp_path, None, counts=counts)
    assert counts == {"added": 0, "revised": 0}


@pytest.mark.parametrize("old_alias", [20240418, "20240418"])
def test_conflicting_alias_format_does_not_create_revisions(tmp_path, monkeypatch, old_alias):
    path = tmp_path / "financials/income/part.parquet"
    path.parent.mkdir(parents=True)
    source = _rows().head(1).with_columns(pl.lit(old_alias).alias("ann_date"))
    source.write_parquet(path)
    original = path.read_bytes()
    batch = source.with_columns(pl.lit("2024-04-18").alias("ann_date"))
    monkeypatch.setattr(fs, "_fetch_table", lambda *a, **kw: batch)
    counts = {}
    fs._sync_history_table_for_symbols("income", ["001299.SZ"], tmp_path, None, counts=counts)
    assert counts == {"added": 0, "revised": 0}
    assert path.read_bytes() == original

    batch = source.with_columns(pl.lit("2024-04-17").alias("ann_date"))
    fs._sync_history_table_for_symbols("income", ["001299.SZ"], tmp_path, None, counts=counts)
    assert counts == {"added": 0, "revised": 1}
    stored = pl.read_parquet(path)
    assert stored["announce_date"].to_list() == ["2024-04-28"] * 2
    assert stored["ann_date"].to_list() == ["2024-04-18", "2024-04-17"]
    assert select_reports(stored, "001299.SZ", "income", 1)["versions_available"].item() == 1


def test_alias_only_report_cannot_hide_same_day_content_conflict():
    source = _rows().head(1)
    other = source.rename({"announce_date": "ann_date"}).with_columns(-pl.col("income"))
    with pytest.raises(ReportConflictError, match="公告版本冲突"):
        select_reports(pl.concat([source, other], how="diagonal"), "001299.SZ", "income", 1)


@pytest.mark.parametrize("canonical, alias", [(None, "2024-02-30"), ("bad", "2024-08-27")])
def test_invalid_mixed_announcement_fails_sync_before_writing(tmp_path, monkeypatch, canonical, alias):
    fs._write_table("income", _rows().head(1), tmp_path)
    path = tmp_path / "financials/income/part.parquet"
    previous = path.read_bytes()
    incoming = _rows().head(2).with_columns(
        pl.Series("announce_date", ["2024-04-28", canonical]), pl.Series("ann_date", ["2024-04-27", alias]),
    )
    monkeypatch.setattr(fs, "_fetch_table", lambda *a, **kw: incoming)
    with pytest.raises(ValueError, match="公告日期无效"):
        fs._sync_history_table_for_symbols("income", ["001299.SZ"], tmp_path, None)
    assert path.read_bytes() == previous


def test_api_and_selection_recover_alias_only_rows_without_overwriting_evidence(tmp_path):
    from types import SimpleNamespace

    from app.api.financials import get_income

    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        capabilities=SimpleNamespace(has=lambda *_: True), repo=SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)),
    )))
    symbol = "001299.SZ"
    original = _rows().head(3).with_columns(
        pl.Series("announce_date", ["2024-04-28", None, "bad"]),
        pl.Series("ann_date", ["2024-04-25", "2024-08-27", "2024-04-03"]),
    )
    path = tmp_path / "financials/income/part.parquet"
    path.parent.mkdir(parents=True)
    for source in (original, original.head(2).drop("announce_date")):
        source.write_parquet(path)
        raw = get_income(req, symbol)["data"]
        assert [row["ann_date"] for row in raw] == source["ann_date"].to_list()
        assert raw[1]["announce_date"] == "2024-08-27"
        result = select_reports(source, symbol, "income", 2)
        assert result["announce_date"].to_list() == result["selected_announce_date"].to_list() == ["2024-08-27"]
        assert result["versions_available"].item() == 2
        if "announce_date" in source.columns:
            assert raw[0]["announce_date"] == "2024-04-28" and raw[2]["announce_date"] == "bad"
            assert select_reports(source, symbol, "income", 1, as_of=date(2024, 4, 26)).is_empty()
        assert pl.read_parquet(path).equals(source)

    # 历史批次全空的正式列有时以浮点列落盘。补齐后须按新的列类型清理 JSON 非有限数。
    original.head(1).with_columns(pl.lit(None, dtype=pl.Float64).alias("announce_date")).write_parquet(path)
    assert get_income(req, symbol)["data"][0]["announce_date"] == "2024-04-25"
    original.head(1).drop("announce_date").with_columns(pl.lit(float("nan")).alias("ann_date")).write_parquet(path)
    assert get_income(req, symbol)["data"][0]["announce_date"] is None
    mixed = original.head(2).with_columns(pl.Series("announce_date", [float("nan"), None]))
    mixed.write_parquet(path)
    assert [r["announce_date"] for r in get_income(req, symbol)["data"]] == [None, "2024-08-27"]
    assert select_reports(mixed, symbol, "income", 1, as_of=date(2024, 4, 26)).is_empty()
    original.head(2).with_columns(pl.lit(float("inf")).alias("ann_date")).write_parquet(path)
    assert [r["announce_date"] for r in get_income(req, symbol)["data"]] == ["2024-04-28", None]


def test_wide_income_table_keeps_version_metadata_in_assistant(tmp_path):
    wide = _rows().with_columns(*[pl.lit(i).alias(f"metric_{i}") for i in range(70)])
    fs._write_table("income", wide, tmp_path)
    ctx = tools.ToolContext.build(data_dir=tmp_path)
    result = tools._get_financials({"symbol": "001299.SZ", "table": "income", "periods": 1}, ctx)
    row = result["rows"][0]
    assert row["selected_announce_date"] == "2024-08-27" and row["restated"]
    assert row["versions_available"] == 2


def test_no_future_or_invalid_announcement_and_legacy_dates():
    df = _rows().with_columns(pl.col("period_end").str.to_date(), pl.col("announce_date").str.to_date())
    assert select_reports(df, "001299.SZ", "income", 1, as_of=date(2023, 8, 29)).is_empty()
    nulls = df.with_columns(pl.lit(None).alias("announce_date"))
    assert select_reports(nulls, "001299.SZ", "income", 1).is_empty()
    assert select_reports(df.drop("announce_date"), "001299.SZ", "income", 2, as_of=date(2024, 9, 1)).is_empty()


def test_legacy_dates_deduplicate_before_counting_or_selecting_versions(tmp_path, monkeypatch):
    from types import SimpleNamespace

    new = _rows().head(1)
    old = new.with_columns(
        pl.col("period_end").str.replace_all("-", "").cast(pl.Int32),
        pl.lit("2024-04-28T15:00:00+08:00").alias("announce_date"),
    )
    service = _scheduler(tmp_path, monkeypatch, SimpleNamespace(get_financials=lambda *a, **k: new))
    path = tmp_path / "financials/income/part.parquet"
    path.parent.mkdir(parents=True)
    old.write_parquet(path)
    original = path.read_bytes()
    assert service.run_now("income") == {"income": 1}
    assert service.sync_results["income"] == "unchanged"
    assert path.read_bytes() == original
    mixed = pl.concat([new, old], how="vertical_relaxed")
    assert select_reports(mixed, "001299.SZ", "income", 1)["versions_available"].item() == 1
    new = new.with_columns(pl.lit("2024-05-01").alias("announce_date"))
    assert service.run_now("income") == {"income": 2}
    assert service.status()["sync_counts"]["income"] == {"added": 0, "revised": 1}
    assert pl.read_parquet(path)["period_end"].to_list() == ["2024-03-31"] * 2


def test_status_and_data_distinguish_missing_and_unreadable_files(tmp_path):
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.data import _safe_aggregate_financials
    from app.api.financials import router

    app = FastAPI()
    app.include_router(router)
    app.state.capabilities = SimpleNamespace(has=lambda *_: True)
    app.state.repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    path = tmp_path / "financials/metrics/part.parquet"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"corrupt")
    with TestClient(app) as client:
        tables = client.get("/api/financials/status").json()["tables"]
        assert tables["metrics"]["read_error"]
        assert _safe_aggregate_financials(app.state.repo)["tables"] == tables
        assert tables["income"] == {"rows": 0, "symbols": 0}
        assert client.get("/api/financials/metrics?symbol=001299.SZ").status_code == 503
        assert client.get("/api/financials/income").json() == {"data": []}
        frame = _rows().head(3).with_columns(pl.Series("roe", [float("inf"), float("nan"), 0.0]))
        frame.write_parquet(path)
        assert "read_error" not in client.get("/api/financials/status").json()["tables"]["metrics"]
        assert [r["roe"] for r in client.get("/api/financials/metrics").json()["data"]] == [None, None, 0.0]
        assert client.get("/api/financials/metrics?symbol=600000.SH").json() == {"data": []}


def test_empty_instruments_and_null_only_instruments_are_distinct(tmp_path):
    path = tmp_path / "instruments/instruments.parquet"
    path.parent.mkdir()
    pl.DataFrame({"symbol": []}).write_parquet(path)
    assert fs._get_symbols(tmp_path) == []
    pl.DataFrame({"symbol": [None]}).write_parquet(path)
    with pytest.raises(RuntimeError, match="没有有效的标的"):
        fs._get_symbols(tmp_path)


@pytest.mark.parametrize("previous,incoming", [(2**60 + 1, 1.5), (1.5, 2**60 + 1), (100, "N/A")])
def test_sync_rejects_lossy_financial_column_conversion(tmp_path, monkeypatch, previous, incoming):
    from types import SimpleNamespace

    data = _rows().head(1).with_columns(pl.lit(previous).alias("amount"))
    service = _scheduler(tmp_path, monkeypatch, SimpleNamespace(get_financials=lambda *a, **k: data))
    service.run_now("income")
    path = tmp_path / "financials/income/part.parquet"
    original = path.read_bytes()
    synced = service.last_sync.copy()
    data = _rows().tail(1).with_columns(pl.lit(incoming).alias("amount"))
    with pytest.raises(ValueError, match=r"amount.*原文件"):
        service.run_now("income")
    assert path.read_bytes() == original
    assert service.last_sync == synced
    assert service.sync_results["income"] == "failed"


def test_merge_widens_financial_values_only_when_exact():
    old = _rows().head(1).with_columns(pl.lit(10).alias("amount"), pl.lit(None).alias("eps"))
    new = _rows().tail(1).with_columns(pl.lit(1.5).alias("amount"))
    result = fs._merge_report_history(old, new)
    assert result["amount"].to_list() == [1.5, 10.0]
    assert result["eps"].to_list() == [5, None]


def test_bad_instrument_rows_are_not_sent_to_provider(tmp_path, monkeypatch):
    from types import SimpleNamespace

    calls = []

    def fetch(table, symbols, latest_only):
        calls.append(symbols)
        return _rows()

    service = _scheduler(tmp_path, monkeypatch, SimpleNamespace(get_financials=fetch),
                         symbols=("001299.SZ", "", "  ", "bad", None, "001299.SZ"))
    assert service.run_now("income") == {"income": 5}
    assert calls == [["001299.SZ"]]


def test_failed_and_empty_sync_do_not_republish_old_rows(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.api.financials import financial_status
    from app.data_providers import custom
    from app.services import preferences

    (tmp_path / "instruments").mkdir()
    pl.DataFrame({"symbol": ["001299.SZ"]}).write_parquet(tmp_path / "instruments/instruments.parquet")
    fs._write_table("metrics", _rows(), tmp_path)
    target = tmp_path / "financials/metrics/part.parquet"
    stamp = target.stat().st_mtime_ns
    monkeypatch.setattr(custom, "provider_has_dataset", lambda name, dataset: (name, dataset) == ("example", "financial"))
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "example")
    monkeypatch.setattr(preferences, "get_financial_sync_times", lambda: {"metrics": "previous"})
    saved = {}
    monkeypatch.setattr(preferences, "set_financial_sync_time", lambda key, ts: saved.update({key: ts}))

    def fail(*args, **kwargs):
        raise RuntimeError("upstream failure")

    provider = SimpleNamespace(get_financials=fail)
    monkeypatch.setattr(custom, "get_provider", lambda _: provider)
    service = fs.FinancialScheduler()
    cap = SimpleNamespace(has=lambda *args: True)
    service.start(tmp_path, cap)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        capabilities=cap, repo=SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)), financial_scheduler=service,
    )))
    with pytest.raises(RuntimeError, match="metrics"):
        service.run_now("metrics")
    status = financial_status(req)
    assert status["last_sync"]["metrics"] == "previous" and not saved
    assert status["sync_results"]["metrics"] == "failed"
    assert status["sync_errors"]["metrics"] and not status["syncing"]
    assert "upstream failure" not in str(status)
    provider.get_financials = lambda *a, **k: pl.DataFrame()
    assert service.run_now("metrics") == {"metrics": 0}
    assert financial_status(req)["sync_results"]["metrics"] == "empty"
    assert not financial_status(req)["sync_errors"]
    assert target.stat().st_mtime_ns == stamp
    assert not saved
    provider.get_financials = lambda *a, **k: _rows().head(1).with_columns(pl.lit("2025-04-04").alias("announce_date"))
    assert service.run_now("metrics") == {"metrics": 6}
    assert financial_status(req)["last_sync"]["metrics"] == saved["metrics"] != "previous"


def test_partial_share_failure_preserves_history_and_last_success(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.data_providers import custom
    from app.data_providers.custom.managed import ManagedProvider
    from app.plugins.akshare import provider
    from app.services import preferences

    symbols = ["600000.SH", "600001.SH"]
    (tmp_path / "instruments").mkdir()
    pl.DataFrame({"symbol": symbols}).write_parquet(tmp_path / "instruments/instruments.parquet")
    fs._write_table("shares", pl.DataFrame({
        "symbol": symbols, "period_end": ["2023-12-31"] * 2, "announce_date": ["2024-01-15"] * 2,
        "float_shares": [1e6, 2e6], "total_shares": [3e6, 4e6],
    }), tmp_path)
    target = tmp_path / "financials/shares/part.parquet"
    before = target.read_bytes()

    class Fake:
        @staticmethod
        def stock_share_change_cninfo(symbol, **kwargs):
            if symbol == "600001":
                raise TimeoutError("connection lost")
            return pl.DataFrame([{
                "证券代码": symbol, "变动日期": "2024-03-31", "公告日期": "2024-04-15",
                "总股本": 500.0, "已流通股份": 200.0,
            }])

    managed = ManagedProvider(provider.AkShareProvider())
    monkeypatch.setattr(provider, "_akshare", lambda: Fake)
    monkeypatch.setattr(custom, "get_provider", lambda name: managed)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *args: True)
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "akshare")
    monkeypatch.setattr(preferences, "get_financial_sync_times", lambda: {"shares": "previous"})
    saved = {}
    monkeypatch.setattr(preferences, "set_financial_sync_time", lambda key, ts: saved.update({key: ts}))
    scheduler = fs.FinancialScheduler()
    scheduler.start(tmp_path, SimpleNamespace(has=lambda cap: True))
    recomputed = []
    monkeypatch.setattr(scheduler, "_recompute_share_dependents", lambda: recomputed.append(True))
    with pytest.raises(RuntimeError, match="shares"):
        scheduler.run_now("shares")
    assert scheduler.sync_results == {"shares": "failed"}
    assert scheduler.sync_errors.get("shares") and "connection lost" not in str(scheduler.sync_errors)
    assert scheduler.last_sync == {"shares": "previous"}
    assert not saved and not recomputed
    assert target.read_bytes() == before


def test_unreadable_instruments_are_not_a_successful_empty_sync(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.services import preferences

    monkeypatch.setattr(preferences, "get_financial_sync_times", lambda: {"income": "previous"})
    service = fs.FinancialScheduler()
    service.start(tmp_path, SimpleNamespace(has=lambda cap: True))
    assert service.run_now("income") == {"income": 0}
    assert service.sync_results["income"] == "empty"
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments/instruments.parquet").write_bytes(b"corrupt")
    with pytest.raises(RuntimeError, match="instruments"):
        service.run_now("income")
    assert service.sync_results["income"] == "failed"
    assert service.last_sync == {"income": "previous"}


def _scheduler(tmp_path, monkeypatch, provider, symbols=("001299.SZ",)):
    from types import SimpleNamespace

    from app.data_providers import custom
    from app.services import preferences

    (tmp_path / "instruments").mkdir()
    pl.DataFrame({"symbol": symbols}).write_parquet(tmp_path / "instruments/instruments.parquet")
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "example")
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *_: True)
    monkeypatch.setattr(custom, "get_provider", lambda name: provider)
    monkeypatch.setattr(preferences, "get_financial_sync_times", lambda: {})
    monkeypatch.setattr(preferences, "set_financial_sync_time", lambda *_: None)
    scheduler = fs.FinancialScheduler()
    scheduler.start(tmp_path, SimpleNamespace(has=lambda *_: True))
    return scheduler


def test_same_financial_rows_do_not_republish_or_advance_last_change(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.api.financials import financial_status

    data = _rows()
    provider = SimpleNamespace(get_financials=lambda *a, **k: data)
    scheduler = _scheduler(tmp_path, monkeypatch, provider)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        capabilities=scheduler._capset, repo=SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)),
        financial_scheduler=scheduler,
    )))
    assert scheduler.run_now("income") == {"income": 5}
    target = tmp_path / "financials/income/part.parquet"
    version = fs.financial_file_version(target)
    first = financial_status(req)
    data = data.reverse().with_columns(
        pl.col("period_end").str.replace_all("-", ""), pl.col("announce_date").str.to_date(),
    )
    scheduler.run_now("income")
    assert fs.financial_file_version(target) == version
    status = financial_status(req)
    assert first["sync_counts"]["income"] == {"added": 4, "revised": 1}
    assert status["sync_counts"]["income"] == {"added": 0, "revised": 0}
    assert status["sync_results"]["income"] == "unchanged"
    assert status["last_sync"] == first["last_sync"]
    assert status["last_attempt"]["income"] >= first["last_attempt"]["income"]
    assert not status["sync_targets"]
    data = _rows().head(1).with_columns(pl.lit("2025-01-02").alias("announce_date"))
    assert scheduler.run_now("income") == {"income": 6}
    assert financial_status(req)["sync_counts"]["income"] == {"added": 0, "revised": 1}


@pytest.mark.parametrize("column, bad", [
    ("symbol", "600000.SH"), ("symbol", None), ("period_end", "bad"), ("period_end", None),
    ("announce_date", "2024-02-31"), ("period_end", "2024-02-29bad"),
    ("announce_date", "2024-04-28T99:99:00"), ("first_announce_date", "nan"),
    ("announce_date", "2024122"), ("period_end", "2024-2-3"),
    ("first_announce_date", "0000-01-01"), ("period_end", "-2000-01-01"),
])
def test_invalid_or_unrelated_rows_fail_without_touching_history(tmp_path, monkeypatch, column, bad):
    from types import SimpleNamespace

    data = _rows().with_columns(pl.lit(bad).alias(column))
    provider = SimpleNamespace(get_financials=lambda *a, **k: data)
    scheduler = _scheduler(tmp_path, monkeypatch, provider)
    fs._write_table("shares", _rows(), tmp_path)
    target = tmp_path / "financials/shares/part.parquet"
    version = fs.financial_file_version(target)
    monkeypatch.setattr(scheduler, "_recompute_share_dependents", lambda: None)
    with pytest.raises(ValueError):
        scheduler.run_now("shares")
    assert fs.financial_file_version(target) == version
    assert scheduler.sync_results == {"shares": "failed"}
    assert scheduler.last_sync == {}


def test_provider_is_pinned_and_full_market_return_is_narrowed(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.data_providers import custom
    from app.services import preferences

    calls = []
    source = _rows().head(1)
    other = source.with_columns(pl.lit("600000.SH").alias("symbol"))

    def fetch(table, symbols, latest_only):
        monkeypatch.setattr(preferences, "get_financial_provider", lambda: "other")
        return pl.concat([source, other])

    provider = SimpleNamespace(get_financials=fetch)
    scheduler = _scheduler(tmp_path, monkeypatch, provider)
    monkeypatch.setattr(custom, "get_provider", lambda name: calls.append(name) or provider)
    monkeypatch.setattr(scheduler, "_recompute_share_dependents", lambda: None)
    result = scheduler.run_now()
    assert calls and set(calls) == {"example"}
    assert result == dict.fromkeys(fs.FINANCIAL_TABLES, 1)
    for table in result:
        assert fs.get_financial_df(tmp_path, table)["symbol"].to_list() == ["001299.SZ"]
    scheduler.run_now("metrics")
    assert calls[-1] == "other"


def test_background_thread_start_failure_releases_scheduler(tmp_path, monkeypatch):
    def fail(_):
        raise RuntimeError("no thread")

    service = _scheduler(tmp_path, monkeypatch, object())
    monkeypatch.setattr(fs.threading.Thread, "start", fail)
    with pytest.raises(RuntimeError, match="no thread"):
        service.trigger("metrics")
    assert not service.is_syncing


def test_share_recompute_retries_after_failure_but_skips_unchanged_data(tmp_path, monkeypatch):
    from types import SimpleNamespace

    service = _scheduler(tmp_path, monkeypatch, SimpleNamespace(get_financials=lambda *a, **k: _rows()))
    calls = []

    def rebuild():
        calls.append(True)
        if len(calls) == 1:
            raise RuntimeError("rebuild failed")

    monkeypatch.setattr(service, "_recompute_share_dependents", rebuild)
    with pytest.raises(RuntimeError, match="rebuild failed"):
        service.run_now("shares")
    assert not service.last_sync
    service.run_now("shares")
    assert service.last_sync.get("shares") and len(calls) == 2
    service.run_now("shares")
    assert len(calls) == 2
    assert service.sync_results["shares"] == "unchanged"


def test_unsuccessful_share_write_does_not_create_false_success_on_empty_retry(tmp_path, monkeypatch):
    from types import SimpleNamespace

    data = _rows()
    service = _scheduler(tmp_path, monkeypatch, SimpleNamespace(get_financials=lambda *a, **k: data))

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(fs, "atomic_write_parquet", fail)
    with pytest.raises(OSError, match="disk full"):
        service.run_now("shares")
    data = pl.DataFrame()
    service.run_now("shares")
    assert service.sync_results == {"shares": "empty"}
    assert not service.last_sync


def test_progress_does_not_publish_success_with_stale_counts(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.api.financials import financial_status

    data = _rows()
    service = _scheduler(tmp_path, monkeypatch, SimpleNamespace(get_financials=lambda *a, **k: data))
    service.run_now("metrics")
    data = data.head(1).with_columns(pl.lit("2025-01-02").alias("announce_date"))
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        capabilities=service._capset, repo=SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)),
        financial_scheduler=service,
    )))
    service._begin_sync("metrics")
    read = pl.read_parquet

    def read_then_finish(*args, **kwargs):
        frame = read(*args, **kwargs)
        monkeypatch.setattr(pl, "read_parquet", read)
        service._run_body("metrics")
        service._end_sync()
        return frame

    monkeypatch.setattr(pl, "read_parquet", read_then_finish)
    partial = financial_status(req)
    assert partial["syncing"] and partial["sync_targets"] == ["metrics"]
    assert partial["tables"]["metrics"]["rows"] == 5
    done = financial_status(req)
    assert not done["syncing"] and done["tables"]["metrics"]["rows"] == 6


@pytest.mark.parametrize("provider", ["tickflow", "disabled-plugin"])
def test_unavailable_selected_source_cannot_start_financial_jobs(tmp_path, monkeypatch, provider):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.api.financials import financial_status
    from app.data_providers import custom
    from app.data_providers.capability_set import Cap, CapabilityLimits, CapabilitySet
    from app.services import preferences

    monkeypatch.setattr(preferences, "get_financial_provider", lambda: provider)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *_: False)
    native = {} if provider == "tickflow" else {Cap.FINANCIAL: CapabilityLimits()}
    cap = CapabilitySet(native)
    cap.grant(Cap.FINANCIAL)
    service = fs.FinancialScheduler()
    monkeypatch.setattr(service, "_begin_sync", Mock(side_effect=AssertionError("wrong source")))
    service.start(tmp_path, cap)
    assert service.run_now() == {}
    assert not service.trigger()["started"]
    assert fs.sync_all(tmp_path, cap) == {}
    state = SimpleNamespace(capabilities=cap, repo=SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)))
    assert financial_status(SimpleNamespace(app=SimpleNamespace(state=state)))["available"] is False
