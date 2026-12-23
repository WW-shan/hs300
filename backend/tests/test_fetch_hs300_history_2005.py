"""Offline tests for the standalone historical daily cache."""

import importlib.util
import io
import json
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
