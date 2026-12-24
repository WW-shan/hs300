"""Offline tests for the standalone historical daily cache."""

import importlib.util
import io
import json
import multiprocessing
import os
import sys
import unittest
from contextlib import redirect_stderr
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/fetch_hs300_history_2005.py"
spec = importlib.util.spec_from_file_location("history", SCRIPT)
history = importlib.util.module_from_spec(spec)
spec.loader.exec_module(history)

BAR = dict(date="2017-12-29", open="9.210", high=10, low=9, close=9.5, volume=12345.0)
PARAMS = dict(symbol="sh600000", start_date="20050408", end_date="20171229", adjust="")


class Frame:
    def __init__(self, *rows):
        self.rows = list(rows)

    def to_dict(self, orient):
        if orient != "records":
            raise AssertionError(orient)
        return self.rows


class ProcessFetch:
    def __init__(self, calls, entered, release=None):
        self.calls = calls
        self.entered = entered
        self.release = release

    def __call__(self, **params):
        with self.calls.get_lock():
            self.calls.value += 1
        self.entered.set()
        if self.release is not None and not self.release.wait(15):
            raise TimeoutError("test fetch release timed out")
        return Frame(BAR)


def _run_history_process(script, args, fetch, started):
    process_spec = importlib.util.spec_from_file_location("history_process", script)
    process_history = importlib.util.module_from_spec(process_spec)
    process_spec.loader.exec_module(process_history)
    started.set()
    sys.exit(process_history.main(args, fetch=fetch))


def _crash_while_holding_symbol_lock(script, path, acquired):
    process_spec = importlib.util.spec_from_file_location("history_lock_process", script)
    process_history = importlib.util.module_from_spec(process_spec)
    process_spec.loader.exec_module(process_history)
    with process_history.symbol_lock(Path(path)):
        acquired.set()
        os._exit(0)


class HistoryTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.symbols = Path(tmp.name) / "symbols.txt"
        self.symbols.write_text("600000\n", encoding="utf-8")
        self.cache = Path(tmp.name) / "cache"
        self.csv = self.cache / "600000.csv"
        self.meta = self.cache / "600000.csv.json"
        self.args = ["--symbols", str(self.symbols), "--cache", str(self.cache)]
        self.fetch = Mock(return_value=Frame(BAR))
        self.errors = io.StringIO()
        self.enterContext(redirect_stderr(self.errors))
        self.sleep = self.enterContext(patch.object(history.time, "sleep"))

    def invoke(self):
        return history.main(self.args, fetch=self.fetch)

    def test_exact_request_raw_units_order_metadata_and_skip(self):
        self.fetch.return_value = Frame(BAR, dict(BAR, date=date(2005, 4, 8), volume=100))
        self.assertEqual(self.invoke(), 0)
        self.fetch.assert_called_once_with(**PARAMS)
        data = self.csv.read_bytes()
        self.assertEqual(
            data.decode().splitlines(),
            [
                "date,code,open,high,low,close,volume",
                "2005-04-08,600000,9.210,10,9,9.5,100",
                "2017-12-29,600000,9.210,10,9,9.5,12345",
            ],
        )
        meta = json.loads(self.meta.read_bytes())
        self.assertEqual(meta["params"], PARAMS)
        self.assertEqual(meta["source"], "akshare.stock_zh_a_daily")
        self.assertEqual(meta["sha256"], sha256(data).hexdigest())
        self.assertEqual(datetime.fromisoformat(meta["fetched_at_utc"]).utcoffset(), timedelta())
        with patch.dict(sys.modules, {"akshare": None}):
            self.assertEqual(history.main(self.args), 0)
        self.sleep.assert_not_called()

    def test_default_adapter_with_fake_module(self):
        fake = Mock(stock_zh_a_daily=self.fetch)
        with patch.dict(sys.modules, {"akshare": fake}):
            self.assertEqual(history.main(self.args), 0)
        self.fetch.assert_called_once_with(**PARAMS)

    def test_default_adapter_with_fake_module_falls_back_to_eastmoney(self):
        self.fetch.side_effect = RuntimeError("Sina unavailable")
        fallback = Mock(return_value=Frame({
            "日期": "2017-12-29",
            "开盘": "9.21",
            "最高": "10",
            "最低": "9",
            "收盘": "9.5",
            "成交量": "12345",
        }))
        fake = Mock(stock_zh_a_daily=self.fetch, stock_zh_a_hist=fallback)

        with patch.dict(sys.modules, {"akshare": fake}):
            self.assertEqual(history.main(self.args), 0)

        self.fetch.assert_called_once_with(**PARAMS)
        fallback.assert_called_once_with(
            symbol="600000", period="daily", start_date="20050408",
            end_date="20171229", adjust="",
        )
        self.assertEqual(
            self.csv.read_text(encoding="utf-8").splitlines()[1],
            "2017-12-29,600000,9.21,10,9,9.5,1234500",
        )

    def test_sina_failure_falls_back_to_eastmoney_and_records_provenance(self):
        self.fetch.side_effect = RuntimeError("request https://secret.example/private?token=x")
        fallback = Mock(return_value=Frame({
            "日期": "2017-12-29",
            "开盘": "9.21",
            "最高": "10",
            "最低": "9",
            "收盘": "9.5",
            "成交量": "12345",
        }))

        self.assertEqual(history.main(self.args, fetch=self.fetch, fallback_fetch=fallback), 0)

        self.fetch.assert_called_once_with(**PARAMS)
        fallback.assert_called_once_with(
            symbol="600000", period="daily", start_date="20050408",
            end_date="20171229", adjust="",
        )
        self.assertEqual(
            self.csv.read_text(encoding="utf-8").splitlines()[1],
            "2017-12-29,600000,9.21,10,9,9.5,1234500",
        )
        meta = json.loads(self.meta.read_bytes())
        self.assertEqual(meta["source"], history.FALLBACK_SOURCE)
        self.assertEqual(meta["request_params"], history.request_params("600000"))
        self.assertEqual(meta["params"], fallback.call_args.kwargs)
        self.assertEqual(meta["attempts"][0]["error_type"], "RuntimeError")
        self.assertEqual(meta["attempts"][1]["status"], "success")
        self.assertNotIn("secret.example", self.meta.read_text(encoding="utf-8"))

    def test_raw_sina_decoder_extracts_payload_and_normalizes_rows(self):
        class FakeResponse:
            text = 'var KLC_K2_sh600000="encrypted-token";'

            def raise_for_status(self):
                return None

        class FakeRequests:
            @staticmethod
            def get(endpoint, timeout):
                self.assertEqual(
                    endpoint,
                    history.RAW_SINA_ENDPOINT.format(symbol="sh600000"),
                )
                self.assertEqual(timeout, 30)
                return FakeResponse()

        class FakeRuntime:
            def eval(self, decoder):
                self.decoder = decoder

            def call(self, function, token):
                if function != "d" or token != "encrypted-token":
                    raise AssertionError((function, token))
                return [{
                    "date": "2017-12-29T00:00:00.000Z",
                    "open": 9.21,
                    "high": 10,
                    "low": 9,
                    "close": 9.5,
                    "volume": 12345,
                }]

        import py_mini_racer
        import requests

        fake_runtime = FakeRuntime()
        with patch.object(requests, "get", FakeRequests.get), patch.object(
            py_mini_racer, "MiniRacer", return_value=fake_runtime,
        ):
            frame = history.fetch_raw_sina(
                **history.source_params("600000", history.RAW_SINA_SOURCE),
            )

        self.assertEqual(frame.to_dict("records")[0]["volume"], 12345)
        normalized = history.normalize_records(
            "600000", history.RAW_SINA_SOURCE, frame.to_dict("records"),
        )
        self.assertEqual(normalized[0]["date"], "2017-12-29")
        self.assertEqual(normalized[0]["code"], "600000")
        self.assertEqual(history.encode("600000", normalized).splitlines()[1],
                         b"2017-12-29,600000,9.21,10,9,9.5,12345")

    def test_raw_sina_fallback_records_three_source_provenance(self):
        self.fetch.side_effect = RuntimeError("Sina wrapper unavailable")
        fallback = Mock(side_effect=ValueError("Eastmoney unavailable"))
        raw = Mock(return_value=Frame({
            "date": "2017-12-29T00:00:00.000Z",
            "open": 9.21, "high": 10, "low": 9,
            "close": 9.5, "volume": 12345,
        }))

        self.assertEqual(
            history.main(
                self.args, fetch=self.fetch, fallback_fetch=fallback, raw_sina_fetch=raw,
            ),
            0,
        )
        raw.assert_called_once_with(
            **history.source_params("600000", history.RAW_SINA_SOURCE),
        )
        meta = json.loads(self.meta.read_bytes())
        self.assertEqual(meta["source"], history.RAW_SINA_SOURCE)
        self.assertEqual(
            [attempt["source"] for attempt in meta["attempts"]],
            [history.SOURCE, history.FALLBACK_SOURCE, history.RAW_SINA_SOURCE],
        )
        self.assertEqual(meta["attempts"][2]["status"], "success")
        self.assertEqual(
            history.cached(self.csv, self.meta, history.request_params("600000")),
            True,
        )

    def test_raw_sina_failure_is_summarized_without_request_text(self):
        self.fetch.side_effect = RuntimeError("https://sina.example/?secret=x")
        fallback = Mock(side_effect=ValueError("https://eastmoney.example/?secret=x"))
        raw = Mock(side_effect=TimeoutError("https://finance.sina.example/?secret=x"))

        self.assertEqual(
            history.main(
                self.args, fetch=self.fetch, fallback_fetch=fallback, raw_sina_fetch=raw,
            ),
            1,
        )
        summary = self.errors.getvalue()
        self.assertIn(f"{history.RAW_SINA_SOURCE}:TimeoutError", summary)
        self.assertNotIn("https://", summary)

    def test_eastmoney_field_mapping_and_share_conversion(self):
        normalized = history.normalize_records("600608", history.FALLBACK_SOURCE, [{
            "日期": "2005-04-08",
            "开盘": 7.4,
            "最高": 7.58,
            "最低": 7.32,
            "收盘": 7.52,
            "成交量": 99440,
        }])

        self.assertEqual(normalized, [{
            "date": "2005-04-08",
            "code": "600608",
            "open": 7.4,
            "high": 7.58,
            "low": 7.32,
            "close": 7.52,
            "volume": history.Decimal("9944000"),
        }])
        self.assertEqual(
            history.encode("600608", normalized).decode().splitlines()[1],
            "2005-04-08,600608,7.4,7.58,7.32,7.52,9944000",
        )

    def test_both_sources_fail_with_safe_error_summary(self):
        self.fetch.side_effect = RuntimeError("https://sina.example/?token=hidden")
        fallback = Mock(side_effect=ValueError("https://eastmoney.example/?token=hidden"))

        self.assertEqual(history.main(self.args, fetch=self.fetch, fallback_fetch=fallback), 1)

        summary = self.errors.getvalue()
        self.assertIn("akshare.stock_zh_a_daily:RuntimeError", summary)
        self.assertIn("akshare.stock_zh_a_hist:ValueError", summary)
        self.assertNotIn("https://", summary)
        self.assertNotIn("token=", summary)
        self.assertFalse(self.csv.exists())
        self.assertFalse(self.meta.exists())

    def test_fallback_cache_provenance_is_validated_on_reuse(self):
        fallback = Mock(return_value=Frame({
            "日期": "2017-12-29", "开盘": "9.21", "最高": "10",
            "最低": "9", "收盘": "9.5", "成交量": "12345",
        }))
        self.fetch.side_effect = RuntimeError("Sina unavailable")
        self.assertEqual(history.main(self.args, fetch=self.fetch, fallback_fetch=fallback), 0)

        self.assertTrue(history.cached(
            self.csv, self.meta, history.request_params("600000"),
        ))
        original = self.meta.read_bytes()
        corrupted = json.loads(original)
        corrupted["params"]["symbol"] = "600608"
        self.meta.write_text(json.dumps(corrupted), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "缓存不一致"):
            history.cached(self.csv, self.meta, history.request_params("600000"))
        corrupted = json.loads(original)
        corrupted["attempts"] = []
        self.meta.write_text(json.dumps(corrupted), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "缓存不一致"):
            history.cached(self.csv, self.meta, history.request_params("600000"))
        corrupted = json.loads(original)
        corrupted["attempts"][0]["params"]["symbol"] = "600608"
        self.meta.write_text(json.dumps(corrupted), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "缓存不一致"):
            history.cached(self.csv, self.meta, history.request_params("600000"))
        corrupted = json.loads(original)
        corrupted["request_params"]["code"] = "600608"
        self.meta.write_text(json.dumps(corrupted), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "缓存不一致"):
            history.cached(self.csv, self.meta, history.request_params("600000"))
        self.meta.write_bytes(original)

    def test_malformed_list_rejected_before_requests(self):
        for text in ("", "600000\n12345", "../123", "６０００００", "510300", "000000", "999999"):
            with self.subTest(text=text), self.assertRaises(SystemExit) as failure:
                self.symbols.write_text(text, encoding="utf-8")
                self.invoke()
            self.assertEqual(failure.exception.code, 2)
        self.fetch.assert_not_called()

    def test_invalid_records_fail_whole_symbol(self):
        for rows in (
            [],
            [BAR, BAR],
            [{}],
            *(
                [dict(BAR, date="2010-04-12"), dict(BAR, **change)]
                for change in [
                    dict(date="2005-04-07"),
                    dict(date="2017-12-30"),
                    dict(date="2017-02-29"),
                    dict(date="2017-12-28", high=9),
                    dict(low=0),
                    dict(close="NaN"),
                    dict(open=None),
                    dict(volume=-1),
                    dict(volume=0),
                    dict(volume=1.5),
                    dict(volume=True),
                    dict(high=float("inf")),
                    dict(code="000001"),
                ]
            ),
        ):
            with self.subTest(rows=rows):
                self.fetch.return_value = Frame(*rows)
                self.assertEqual(self.invoke(), 1)
                self.assertFalse(self.csv.exists())
                self.assertFalse(self.meta.exists())

    def test_racing_sidecar_is_preserved_and_new_csv_rolled_back(self):
        def competing_writer(**params):
            self.meta.write_bytes(b"other writer")
            return Frame(BAR)

        self.fetch.side_effect = competing_writer
        self.assertEqual(self.invoke(), 1)
        self.assertFalse(self.csv.exists())
        self.assertEqual(self.meta.read_bytes(), b"other writer")

    def test_interrupted_cache_transaction_is_recovered_before_retry(self):
        self.cache.mkdir(parents=True)
        transaction_id = "a" * 32
        pending = self.cache / "600000.csv.pending"
        temp_csv = self.cache / f".600000.{transaction_id}.csv.tmp"
        temp_meta = self.cache / f".600000.{transaction_id}.json.tmp"
        pending.write_text(
            json.dumps({
                "transaction_id": transaction_id,
                "csv_sha256": sha256(b"complete csv").hexdigest(),
                "sidecar_sha256": sha256(b"complete sidecar").hexdigest(),
            }),
            encoding="utf-8",
        )
        # Simulate a crash after CSV publication and before sidecar publication.
        self.csv.write_bytes(b"complete csv")
        temp_csv.write_bytes(b"partial csv")
        temp_meta.write_bytes(b"partial sidecar")

        self.assertEqual(self.invoke(), 0)

        self.assertTrue(self.csv.exists())
        self.assertTrue(self.meta.exists())
        self.assertFalse(pending.exists())
        self.assertFalse(temp_csv.exists())
        self.assertFalse(temp_meta.exists())
        self.assertEqual(self.csv.read_bytes(), history.encode("600000", [BAR]))
        self.fetch.assert_called_once_with(**PARAMS)

    def test_pending_transaction_symlink_fails_closed(self):
        self.cache.mkdir(parents=True)
        external = self.cache.parent / "external.csv"
        external.write_bytes(b"preserve")
        (self.cache / "600000.csv.pending").symlink_to(external)

        self.assertEqual(self.invoke(), 1)

        self.assertEqual(external.read_bytes(), b"preserve")
        self.fetch.assert_not_called()

    def test_pending_transaction_mismatched_final_file_preserves_everything(self):
        self.cache.mkdir(parents=True)
        transaction_id = "b" * 32
        pending = self.cache / "600000.csv.pending"
        temp_csv = self.cache / f".600000.{transaction_id}.csv.tmp"
        marker = json.dumps({
            "transaction_id": transaction_id,
            "csv_sha256": sha256(b"complete csv").hexdigest(),
            "sidecar_sha256": sha256(b"complete sidecar").hexdigest(),
        }).encode()
        pending.write_bytes(marker)
        self.csv.write_bytes(b"unowned replacement")
        temp_csv.write_bytes(b"partial csv")

        self.assertEqual(self.invoke(), 1)

        self.assertEqual(pending.read_bytes(), marker)
        self.assertEqual(self.csv.read_bytes(), b"unowned replacement")
        self.assertEqual(temp_csv.read_bytes(), b"partial csv")
        self.fetch.assert_not_called()

    def test_pending_transaction_temp_symlink_fails_closed(self):
        self.cache.mkdir(parents=True)
        transaction_id = "c" * 32
        pending = self.cache / "600000.csv.pending"
        marker = json.dumps({
            "transaction_id": transaction_id,
            "csv_sha256": sha256(b"complete csv").hexdigest(),
            "sidecar_sha256": sha256(b"complete sidecar").hexdigest(),
        }).encode()
        pending.write_bytes(marker)
        external = self.cache.parent / "external-temp.csv"
        external.write_bytes(b"preserve")
        temp_csv = self.cache / f".600000.{transaction_id}.csv.tmp"
        temp_csv.symlink_to(external)

        self.assertEqual(self.invoke(), 1)

        self.assertEqual(external.read_bytes(), b"preserve")
        self.assertEqual(pending.read_bytes(), marker)
        self.fetch.assert_not_called()

    def test_symbol_lock_symlink_fails_closed(self):
        self.cache.mkdir(parents=True)
        external = self.cache.parent / "external.lock"
        external.write_bytes(b"preserve")
        (self.cache / "600000.csv.lock").symlink_to(external)

        self.assertEqual(self.invoke(), 1)

        self.assertEqual(external.read_bytes(), b"preserve")
        self.fetch.assert_not_called()

    def test_second_process_waits_then_reuses_first_process_cache(self):
        context = multiprocessing.get_context("spawn")
        calls = context.Value("i", 0)
        first_entered = context.Event()
        release_first = context.Event()
        second_started = context.Event()
        first_started = context.Event()
        second_fetch_entered = context.Event()
        first_fetch = ProcessFetch(calls, first_entered, release_first)
        second_fetch = ProcessFetch(calls, second_fetch_entered)
        first = context.Process(
            target=_run_history_process,
            args=(str(SCRIPT), self.args, first_fetch, first_started),
        )
        second = context.Process(
            target=_run_history_process,
            args=(str(SCRIPT), self.args, second_fetch, second_started),
        )

        try:
            first.start()
            self.assertTrue(first_entered.wait(10), "first process never reached fetch")
            second.start()
            self.assertTrue(second_started.wait(10), "second process never started")
            self.assertFalse(
                second_fetch_entered.wait(0.5),
                "second process fetched while the first held the symbol lock",
            )
            self.assertTrue(second.is_alive(), "second process should wait for the symbol lock")
            with calls.get_lock():
                self.assertEqual(calls.value, 1, "second process must not fetch while first is active")
            release_first.set()
            first.join(10)
            second.join(10)
            self.assertFalse(first.is_alive(), "first process did not finish")
            self.assertFalse(second.is_alive(), "second process did not finish")
            self.assertEqual(first.exitcode, 0)
            self.assertEqual(second.exitcode, 0)
            with calls.get_lock():
                self.assertEqual(calls.value, 1, "second process should reuse the published cache")
            self.assertEqual(self.csv.read_bytes(), history.encode("600000", [BAR]))
            self.assertTrue(self.meta.exists())
        finally:
            release_first.set()
            for process in (first, second):
                if process.is_alive():
                    process.terminate()
                    process.join(5)

    def test_lock_file_left_by_crashed_process_is_reusable(self):
        self.cache.mkdir(parents=True)
        context = multiprocessing.get_context("spawn")
        acquired = context.Event()
        process = context.Process(
            target=_crash_while_holding_symbol_lock,
            args=(str(SCRIPT), str(self.csv), acquired),
        )
        process.start()
        self.assertTrue(acquired.wait(10), "child never acquired the symbol lock")
        process.join(10)
        self.assertFalse(process.is_alive())
        self.assertEqual(process.exitcode, 0)
        self.assertTrue((self.cache / "600000.csv.lock").exists())

        self.assertEqual(self.invoke(), 0)
        self.fetch.assert_called_once_with(**PARAMS)

    def test_unwritable_cache(self):
        self.cache.write_bytes(b"file, not directory")
        with self.assertRaises(SystemExit) as failure:
            self.invoke()
        self.assertEqual(failure.exception.code, 2)
        self.fetch.assert_not_called()
        self.assertEqual(self.cache.read_bytes(), b"file, not directory")

    def test_partial_failure_rate_limit_and_retry(self):
        self.symbols.write_text("000001\n600000\n000001\n", encoding="utf-8")
        self.fetch.side_effect = [TimeoutError(), Frame(BAR), Frame(BAR)]
        self.assertEqual(self.invoke(), 1)
        self.sleep.assert_called_once_with(1)
        self.assertTrue(self.csv.exists())
        self.assertIn("000001", self.errors.getvalue())
        self.assertIn("重试", self.errors.getvalue())
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(
            [c.kwargs["symbol"] for c in self.fetch.call_args_list],
            ["sz000001", "sh600000", "sz000001"],
        )
        self.assertIn(",000001,", (self.cache / "000001.csv").read_text())

    def test_corrupt_incomplete_or_mismatched_cache_never_overwritten(self):
        self.assertEqual(self.invoke(), 0)
        raw, sidecar = self.csv.read_bytes(), self.meta.read_bytes()
        wrong = raw.replace(b"600000", b"000001")
        forged = dict(json.loads(sidecar), sha256=sha256(wrong).hexdigest())
        for data, meta in [
            (raw, None),
            (None, sidecar),
            (raw, b"{"),
            (raw, b"[]"),
            (raw + b"x", sidecar),
            (raw, sidecar.replace(b"sh600000", b"sz000001")),
            (raw, sidecar.replace(b"akshare", b"unknown")),
            (raw, sidecar.replace(b"fetched_at_utc", b"invalid")),
            (wrong, json.dumps(forged).encode()),
        ]:
            with self.subTest(meta=meta):
                for path, content in [(self.csv, data), (self.meta, meta)]:
                    if content is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.write_bytes(content)
                self.assertEqual(self.invoke(), 1)
                for path, content in [(self.csv, data), (self.meta, meta)]:
                    self.assertEqual(path.read_bytes() if path.exists() else None, content)
        self.fetch.assert_called_once()


if __name__ == "__main__":
    unittest.main()


def test_offline_export_never_fetches_or_overwrites(tmp_path):
    import polars as pl
    import pytest

    codes = tmp_path / "codes"
    codes.write_text("000001\n")
    args = ["--symbols", str(codes), "--cache", str(tmp_path / "cache")]
    out = tmp_path / "bars.parquet"
    export = [*args, "--export", str(out)]
    fetch = Mock(return_value=Frame(BAR))
    assert history.main(export, fetch) == 1
    assert not out.exists()
    assert history.main(args, fetch) == 0
    assert history.main(export, fetch) == 0
    assert pl.read_parquet(out).select("code", "volume").row(0) == ("000001", 12345)
    with pytest.raises(SystemExit):
        history.main(export, fetch)
    fetch.assert_called_once()
