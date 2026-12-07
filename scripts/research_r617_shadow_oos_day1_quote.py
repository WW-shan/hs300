#!/usr/bin/env python3
"""R617: build the 2026-12-07 daily K from the post-close Sina quote snapshot.

The regular daily history endpoints still lag the 2026-12-07 cash close.  R617
therefore uses the validated post-close Sina quote only for this one session,
marks every resulting artifact as ``provisional_quote``, appends the v7
2026-12-07 partition, scores the frozen R578 portfolio, and appends revision 3
to the R608 shadow ledger.

The runner is fail-closed: quote-date/time failures, missing current members,
daily-K construction failures or v7 gate failures produce a revision-3
``data_gap`` record instead of a target or return observation.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.indicators.pipeline import _select_storage_cols, compute_enriched  # noqa: E402
from app.market_time import cn_now  # noqa: E402
from app.share_capital import load_share_history  # noqa: E402

RESEARCH_TYPE = "non_return_research"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r617_shadow_oos_day1_quote_preregistration.json"
)

RESEARCH_ID = "R617"
RUNNER = "scripts/research_r617_shadow_oos_day1_quote.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r617_shadow_oos_day1_quote_result.json"
MARKDOWN = RESEARCH / "r617_shadow_oos_day1_quote_result.md"
DAILY_ARTIFACT = RESEARCH / "r617_shadow_oos_day1_quote_daily_build.json"
V7_ARTIFACT = RESEARCH / "r617_shadow_oos_day1_quote_v7_verification.json"
SNAPSHOT_DIR = RESEARCH / "r617_shadow_oos_day1_quote_snapshots"

OBSERVATION_DATE = date(2026, 12, 7)
FORMAL_FORWARD_OOS_START = date(2026, 12, 7)
EXPECTED_PARTITION_ROWS = 459
EXPECTED_PARTITION_COLUMNS = 112
EXPECTED_DAILY_FIELDS = 96
EXPECTED_SCAN_FIELDS = 15
SCAN_CAP_DAYS = 45
EXPECTED_EVER_MEMBERS = 460
EXPECTED_CURRENT_MEMBERS = 300

QUOTE_ROOT = DATA / "research" / "r617_close_quote"
QUOTE_STOCK = QUOTE_ROOT / "2026-12-07.parquet"
QUOTE_INDEX = QUOTE_ROOT / "index_000300_2026-12-07.parquet"
QUOTE_FAILURES = QUOTE_ROOT / "2026-12-07_failures.json"
QUOTE_MANIFEST = QUOTE_ROOT / "2026-12-07_manifest.json"
QUOTE_DAILY_MANIFEST = QUOTE_ROOT / "2026-12-07_daily_k_manifest.json"
QUOTE_COLLECTOR = ROOT / "scripts" / "repair_r617_fetch_close_quote.py"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"

KLINE_DAILY = DATA / "kline_daily"
KLINE_ENRICHED = DATA / "kline_daily_enriched"
INDEX_DAILY = DATA / "kline_index_daily"
INDEX_ENRICHED = DATA / "kline_index_enriched"

# Published upstream hashes.  These are all files that R617 reads and that must
# remain byte-identical while R617 is frozen and executed.
EXPECTED_R616_RUNNER_SHA256 = "5269fa5c0374a50d969512eeab01db3b78d786f920a51d710a4de5c8738c13bf"
EXPECTED_R616_PREREG_SHA256 = "ae53f41ee47ee5bc04fd5147121e7c13cf849d7cffbe49bf51fb2beeeb04ae0f"
EXPECTED_R616_RESULT_SHA256 = "9380af99a30f9cbec5f3cd96df261d960c5029e12a88a93e895ac8136db777e2"
EXPECTED_R615_RUNNER_SHA256 = "7572a09a660486b6700688168c70c05f5e73158f1c55b7c631606e02444e294a"
EXPECTED_R615_PREREG_SHA256 = "1a814cdd81cc70a6e3733eef08f5273b75844b28378a0f0669e36948e949f602"
EXPECTED_R615_RESULT_SHA256 = "80e8ac05ec39df2ab76b8ad046ff9456f7feab97e1fe2ccc9487a59e792f491b"
EXPECTED_R611_RUNNER_SHA256 = "1602be3b04752812edb495a64703a9a427db5d866e745b7fe1dfff9c50c50017"
EXPECTED_R611_PREREG_SHA256 = "63ae562de48588bf01078906c8574c7775ed8d1c3dc5f54257208e29f0652012"
EXPECTED_R611_RESULT_SHA256 = "4927ff7c43079b5302aea2b9bb88e9255e04becd6bd51d70e32d611f6bc0cce9"
EXPECTED_R608_RUNNER_SHA256 = "716e57e7421fbb7cd364b05ca4fef65bc2be09e9feeb645cf9b3cfab829e1e9b"
EXPECTED_R608_PREREG_SHA256 = "eeab3fb9a65fb6a0500b526a8dd94b0eed96a45e4300c1288d7291e27e478d67"
EXPECTED_R608_RESULT_SHA256 = "851bb1ec2e8da4c0129b74c9c18cb6e923699e2fe5db70072b66665cc2e7d163"
EXPECTED_R608_SPEC_SHA256 = "20a485fdb5a27c155527011108b2c030ac86c84dcb3fc3de28e774bae6270a50"
EXPECTED_R610_RUNNER_SHA256 = "8f5c62f0dd3a06ee21569da8d9f984bca6668af1fe91c2d790a655f31532a4b8"
EXPECTED_R610_PREREG_SHA256 = "0289dc3a7cf5f55fc1c60ef7df1f40489528cbd98bc1f0613347f1b04046f42e"
EXPECTED_R610_RESULT_SHA256 = "41bef3b6efbe8f139eb649da0b14b447a1a91569cdad13388c525c625b59b43c"
EXPECTED_R608_STOP_RULES_SHA256 = "a53f1ca46a26fa9ebaac9852ab74529da5fd50d4bff8f8b4083040cc3c37e999"
EXPECTED_V7_CONFIG_SHA256 = "cfb9b88b1ca7fea1ec72986431b8b164cea5483c82ae2507ed5000a93a5d2bc9"
EXPECTED_V7_TREE_BEFORE_SHA256 = "4a398d28ef4819f988ebc5bca01568b4bdd9e949414bead4c96ea3036ee7c408"
EXPECTED_V7_LAST_DATE_BEFORE = date(2026, 12, 4)
EXPECTED_V7_PARTITION_COUNT_BEFORE = 2164

EXPECTED_LEDGER_SHA256 = "78ece2c2f0bec280118ee5d8f93078dea82ad1a63a40f480f64cee924c307e00"
EXPECTED_LEDGER_HEAD_SHA256 = "7f179c18c790a364aa2298ad9a620119bcae350539aeaf97aaf80c5516482705"
EXPECTED_LEDGER_RECORD_COUNT = 6
EXPECTED_LEDGER_LAST_RECORD_SHA256 = "4d86ffbba4ef8ddb92e953ca73e65c1198f69221d8e82e68c9b37babc82bf728"
EXPECTED_R615_REVISION1_RECORD_SHA256 = "100c7ca00a16124385d46ca7e63f79d2e58ac17ec5222b97ee3904b53fbed508"
EXPECTED_R616_REVISION2_RECORD_SHA256 = "4d86ffbba4ef8ddb92e953ca73e65c1198f69221d8e82e68c9b37babc82bf728"


def _load_module(name: str, filename: str):
    path = ROOT / "scripts" / filename
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


R616 = _load_module(
    "research_r616_shadow_oos_day1_postclose",
    "research_r616_shadow_oos_day1_postclose.py",
)
R615 = R616.R615
R608 = R615.R608
R610 = R615.R610
R611 = R615.R611
QUOTE = _load_module(
    "repair_r617_fetch_close_quote", "repair_r617_fetch_close_quote.py"
)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _canonical_text(value: Any) -> str:
    return _canonical_bytes(value).decode("utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _write_immutable_or_same(path: Path, payload: Mapping[str, Any]) -> str:
    return R608._write_immutable_or_same(path, payload)


def _stable_input_hashes() -> dict[str, str]:
    return {
        "r616_result": sha256(R616.RESULT),
        "r616_preregistration": sha256(R616.PREREG),
        "r616_runner": sha256(R616.RUNNER),
        "r615_result": sha256(R615.RESULT),
        "r615_preregistration": sha256(R615.PREREG),
        "r615_runner": sha256(R615.RUNNER),
        "r611_result": sha256(R615.R611_RESULT),
        "r611_preregistration": sha256(R615.R611_PREREG),
        "r611_runner": sha256(R615.R611_RUNNER),
        "r608_result": sha256(R615.R608_RESULT),
        "r608_preregistration": sha256(R615.R608_PREREG),
        "r608_runner": sha256(R615.R608_RUNNER),
        "r608_spec": sha256(R615.R608_SPEC),
        "r610_result": sha256(R615.R610_RESULT),
        "r610_preregistration": sha256(R615.R610_PREREG),
        "r610_runner": sha256(R615.R610_RUNNER),
        "v7_config": sha256(R615.V7_CONFIG),
        "stop_rules": _hash_json(R608.frozen_stop_rules()),
        "frozen_membership_proxy": sha256(R615.FROZEN_MEMBERSHIP),
        "current_members": sha256(CURRENT_MEMBERS),
        "quote_collector": sha256(QUOTE_COLLECTOR),
        "quote_stock": sha256(QUOTE_STOCK),
        "quote_index": sha256(QUOTE_INDEX),
        "quote_failures": sha256(QUOTE_FAILURES),
        "quote_manifest": sha256(QUOTE_MANIFEST),
    }


def _verify_upstream_hashes() -> None:
    expected_files = {
        R616.RUNNER: EXPECTED_R616_RUNNER_SHA256,
        R616.PREREG: EXPECTED_R616_PREREG_SHA256,
        R616.RESULT: EXPECTED_R616_RESULT_SHA256,
        R615.RUNNER: EXPECTED_R615_RUNNER_SHA256,
        R615.PREREG: EXPECTED_R615_PREREG_SHA256,
        R615.RESULT: EXPECTED_R615_RESULT_SHA256,
        R615.R611_RUNNER: EXPECTED_R611_RUNNER_SHA256,
        R615.R611_PREREG: EXPECTED_R611_PREREG_SHA256,
        R615.R611_RESULT: EXPECTED_R611_RESULT_SHA256,
        R615.R608_RUNNER: EXPECTED_R608_RUNNER_SHA256,
        R615.R608_PREREG: EXPECTED_R608_PREREG_SHA256,
        R615.R608_RESULT: EXPECTED_R608_RESULT_SHA256,
        R615.R608_SPEC: EXPECTED_R608_SPEC_SHA256,
        R615.R610_RUNNER: EXPECTED_R610_RUNNER_SHA256,
        R615.R610_PREREG: EXPECTED_R610_PREREG_SHA256,
        R615.R610_RESULT: EXPECTED_R610_RESULT_SHA256,
        R615.V7_CONFIG: EXPECTED_V7_CONFIG_SHA256,
    }
    for path, expected in expected_files.items():
        if not Path(path).is_file():
            raise FileNotFoundError(path)
        if sha256(Path(path)) != expected:
            raise RuntimeError(f"R617 frozen upstream hash changed: {path}")
    if _hash_json(R608.frozen_stop_rules()) != EXPECTED_R608_STOP_RULES_SHA256:
        raise RuntimeError("R617 frozen R608 stop rules changed")


def _verify_initial_ledger() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ledger = R608.verify_shadow_ledger(ROOT)
    records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    if ledger["record_count"] != EXPECTED_LEDGER_RECORD_COUNT:
        raise RuntimeError("R617 must start from the six-record R608 ledger")
    if ledger["ledger_sha256"] != EXPECTED_LEDGER_SHA256:
        raise RuntimeError("R617 start ledger sidecar changed")
    if ledger["head_sha256"] != EXPECTED_LEDGER_HEAD_SHA256:
        raise RuntimeError("R617 start ledger head changed")
    if ledger["last_record_hash"] != EXPECTED_LEDGER_LAST_RECORD_SHA256:
        raise RuntimeError("R617 start ledger tail changed")
    if len(records) != EXPECTED_LEDGER_RECORD_COUNT:
        raise RuntimeError("R617 start ledger record length changed")
    revision1, revision2 = records[-2], records[-1]
    if (
        str(revision1.get("date")) != OBSERVATION_DATE.isoformat()
        or revision1.get("research_id") != "R615"
        or int(revision1.get("revision") or 0) != 1
        or revision1.get("status") != "data_gap"
        or revision1.get("record_sha256") != EXPECTED_R615_REVISION1_RECORD_SHA256
    ):
        raise RuntimeError("R617 expected the R615 2026-12-07 revision-1 data_gap")
    if (
        str(revision2.get("date")) != OBSERVATION_DATE.isoformat()
        or revision2.get("research_id") != "R616"
        or int(revision2.get("revision") or 0) != 2
        or revision2.get("status") != "data_gap"
        or revision2.get("record_sha256") != EXPECTED_R616_REVISION2_RECORD_SHA256
    ):
        raise RuntimeError("R617 expected the R616 2026-12-07 revision-2 data_gap")
    return ledger, records


def _membership_gate() -> dict[str, Any]:
    payload = json.loads(R615.FROZEN_MEMBERSHIP.read_text(encoding="utf-8"))
    if int(payload.get("count") or 0) != EXPECTED_CURRENT_MEMBERS:
        raise RuntimeError("R617 frozen membership proxy must contain 300 names")
    gate = R615.membership_proxy_gate(payload, now=cn_now())
    if not gate["proxy_acceptable"]:
        raise RuntimeError(f"R617 membership proxy is not acceptable: {gate}")
    return gate


def _quote_evidence() -> dict[str, Any]:
    evidence = QUOTE.verify()
    if not evidence.get("valid"):
        raise RuntimeError(f"R617 quote verification failed: {evidence.get('gates')}")
    manifest = evidence["manifest"]
    if not manifest.get("provisional"):
        raise RuntimeError("R617 quote manifest is not marked provisional")
    if str(manifest.get("observation_date")) != OBSERVATION_DATE.isoformat():
        raise RuntimeError("R617 quote manifest observation date changed")
    if int(manifest["stock_quote"].get("missing_current_members_count", -1)) != 0:
        raise RuntimeError("R617 quote snapshot misses current HS300 members")
    stock = pl.read_parquet(QUOTE_STOCK, columns=["symbol", "date", "close", "prev_close"])
    if stock.is_empty() or set(stock["date"].to_list()) != {OBSERVATION_DATE}:
        raise RuntimeError("R617 quote stock frame date gate failed")
    members = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))["members"]
    current = {str(item["symbol"]) for item in members}
    missing = sorted(current - set(stock["symbol"].to_list()))
    if missing:
        raise RuntimeError(f"R617 current members missing from quote: {missing}")
    return evidence


def _history_frame(directory: Path, *, symbols: Sequence[str], end: date) -> pl.DataFrame:
    paths = sorted(Path(directory).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(directory)
    frame = (
        pl.scan_parquet(
            [str(path) for path in paths],
            extra_columns="ignore",
            missing_columns="insert",
            cast_options=pl.ScanCastOptions(integer_cast="allow-float"),
        )
        .filter(
            pl.col("symbol").is_in(list(symbols))
            & (pl.col("date") <= pl.lit(end, dtype=pl.Date))
        )
        .select(["symbol", "date", "open", "high", "low", "close", "volume", "amount"])
        .collect()
        .sort(["symbol", "date"])
    )
    return frame.with_columns(pl.col("volume").cast(pl.Int64))


def _write_partition(path: Path, frame: pl.DataFrame) -> str:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        if not path.is_file():
            raise FileExistsError(f"partial partition: {path}")
        existing = pl.read_parquet(path)
        if not existing.equals(frame):
            raise ValueError(f"existing partition differs: {path}")
        return sha256(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    frame.write_parquet(tmp)
    os.link(tmp, path)
    tmp.unlink()
    return sha256(path)


def _partition_meta(path: Path) -> dict[str, Any]:
    frame = pl.read_parquet(path)
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "sha256": sha256(path),
        "rows": int(frame.height),
        "columns": int(frame.width),
        "schema": list(frame.columns),
    }


def _build_daily_from_quotes() -> tuple[dict[str, Any], dict[str, Any]]:
    quote_evidence = _quote_evidence()
    stock_quote = pl.read_parquet(QUOTE_STOCK)
    index_quote = pl.read_parquet(QUOTE_INDEX)
    if stock_quote.height != 450:
        raise RuntimeError(f"R617 quote success count changed: {stock_quote.height}")
    symbols = sorted(str(value) for value in stock_quote["symbol"].to_list())
    new_stock = stock_quote.select(
        [
            "symbol",
            "date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
        ]
    ).with_columns(pl.col("volume").cast(pl.Int64)).sort("symbol")
    history = _history_frame(KLINE_DAILY, symbols=symbols, end=date(2026, 12, 4))
    raw = pl.concat([history, new_stock], how="vertical_relaxed").sort(["symbol", "date"])
    factors = pl.read_parquet(DATA / "adj_factor" / "all.parquet")
    factors = factors.filter(pl.col("symbol").is_in(symbols))
    instruments = pl.read_parquet(DATA / "instruments" / "instruments.parquet")
    instruments = instruments.filter(pl.col("symbol").is_in(symbols))
    shares = load_share_history(DATA)
    if not shares.is_empty():
        shares = shares.filter(pl.col("symbol").is_in(symbols))
    enriched = compute_enriched(
        raw,
        factors=factors,
        instruments=instruments,
        historical_shares=shares,
    )
    stock_part = _select_storage_cols(
        enriched.filter(pl.col("date") == pl.lit(OBSERVATION_DATE, dtype=pl.Date))
    ).sort("symbol")
    if "quote_ts" not in stock_part.columns:
        stock_part = stock_part.with_columns(pl.lit(None, dtype=pl.Int64).alias("quote_ts"))
    stock_part = stock_part.with_columns(pl.col("volume").cast(pl.Float64))
    stock_part = stock_part.select(
        [
            "symbol",
            "date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "raw_close",
            "raw_high",
            "raw_low",
            "turnover_rate",
            "consecutive_limit_ups",
            "consecutive_limit_downs",
            "quote_ts",
        ]
    )
    if stock_part.height != new_stock.height:
        raise RuntimeError("R617 enriched daily row count differs from quote rows")
    if stock_part["close"].null_count() or stock_part["open"].null_count():
        raise RuntimeError("R617 enriched daily contains null close/open")
    current_payload, current_symbols = QUOTE._current_members()
    current_part = stock_part.filter(pl.col("symbol").is_in(current_symbols))
    missing_current = sorted(set(current_symbols) - set(current_part["symbol"].to_list()))
    if missing_current:
        raise RuntimeError(f"R617 daily K misses current members: {missing_current}")
    if current_part["close"].null_count() != 0:
        raise RuntimeError("R617 current-member close contains nulls")

    stock_path = KLINE_DAILY / f"date={OBSERVATION_DATE.isoformat()}" / "part.parquet"
    enriched_path = KLINE_ENRICHED / f"date={OBSERVATION_DATE.isoformat()}" / "part.parquet"
    stock_sha = _write_partition(stock_path, new_stock)
    enriched_sha = _write_partition(enriched_path, stock_part)

    index_row = index_quote.select(
        [
            "symbol",
            "date",
            "open",
            "high",
            "low",
            "close",
            pl.col("volume_source").cast(pl.Int64).alias("volume"),
            "amount",
        ]
    ).with_columns(pl.col("volume").cast(pl.Int64))
    if index_row.height != 1:
        raise RuntimeError("R617 index quote must contain exactly one row")
    index_history = _history_frame(
        INDEX_DAILY, symbols=["000300.SH"], end=date(2026, 12, 4)
    )
    index_raw = pl.concat([index_history, index_row], how="vertical_relaxed").sort("date")
    index_enriched = compute_enriched(index_raw, factors=None, instruments=None)
    index_part = _select_storage_cols(
        index_enriched.filter(pl.col("date") == pl.lit(OBSERVATION_DATE, dtype=pl.Date))
    ).sort("symbol")
    index_path = INDEX_DAILY / f"date={OBSERVATION_DATE.isoformat()}" / "part.parquet"
    index_enriched_path = (
        INDEX_ENRICHED / f"date={OBSERVATION_DATE.isoformat()}" / "part.parquet"
    )
    index_sha = _write_partition(index_path, index_row)
    index_enriched_sha = _write_partition(index_enriched_path, index_part)

    benchmark_close = float(index_row["close"][0])
    benchmark_prev = float(index_quote["prev_close"][0])
    benchmark_return = benchmark_close / benchmark_prev - 1.0
    if abs(benchmark_return) > 0.2:
        raise RuntimeError(f"R617 benchmark daily return is implausible: {benchmark_return}")

    v7_universe = set(QUOTE._v7_universe())
    missing_v7 = sorted(v7_universe - set(symbols))
    daily_manifest = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "observation_date": OBSERVATION_DATE.isoformat(),
        "source": "sina_realtime_close_quote_provisional",
        "provisional_quote": True,
        "requires_history_crosscheck": "R618",
        "quote_manifest_sha256": quote_evidence["manifest_sha256"],
        "quote_stock_sha256": quote_evidence["hashes"]["stock"],
        "quote_index_sha256": quote_evidence["hashes"]["index"],
        "quote_failures_sha256": quote_evidence["hashes"]["failures"],
        "quote_success": int(stock_quote.height),
        "quote_failure": int(quote_evidence["stock_failure"]),
        "current_members": {
            "count": len(current_symbols),
            "as_of": current_payload.get("as_of"),
            "covered": len(current_symbols),
            "missing": missing_current,
        },
        "v7_universe": {
            "count": len(v7_universe),
            "missing_quote_symbols": missing_v7,
        },
        "partitions": {
            "kline_daily": _partition_meta(stock_path),
            "kline_daily_enriched": _partition_meta(enriched_path),
            "kline_index_daily": _partition_meta(index_path),
            "kline_index_enriched": _partition_meta(index_enriched_path),
        },
        "build": {
            "method": "compute_enriched_full_history_select_2026-12-07",
            "history_source": KLINE_DAILY.relative_to(ROOT).as_posix(),
            "history_rows": int(history.height),
            "history_start": history["date"].min().isoformat(),
            "history_end": history["date"].max().isoformat(),
            "stock_volume_unit": "hands_floor_quote_shares_div_100",
            "index_volume_unit": "shares",
            "index_history_rows": int(index_history.height),
        },
        "benchmark": {
            "symbol": "000300.SH",
            "close": benchmark_close,
            "prev_close": benchmark_prev,
            "daily_return": round(benchmark_return, 12),
        },
        "gates": {
            "quote_verified": True,
            "current_members_complete": not missing_current,
            "kline_daily_rows_match_quote": stock_part.height == int(stock_quote.height),
            "kline_daily_enriched_rows_match": stock_part.height == int(stock_quote.height),
            "close_nonnull": int(stock_part["close"].null_count()) == 0,
            "index_present": index_part.height == 1,
        },
    }
    if not all(daily_manifest["gates"].values()):
        raise RuntimeError(f"R617 daily K gate failed: {daily_manifest['gates']}")
    _write_immutable_or_same(QUOTE_DAILY_MANIFEST, daily_manifest)

    local_gate = {
        "pass": True,
        "checks": {
            "daily_partition_exists": True,
            "enriched_partition_exists": True,
            "index_partition_exists": True,
            "current_members_complete": True,
            "daily_close_complete": True,
        },
        "daily_rows": int(stock_part.height),
        "daily_close_nonnull": int(stock_part["close"].drop_nulls().len()),
        "benchmark_present": True,
        "current_members_covered": int(current_part.height),
        "v7_missing_quote_symbols": len(missing_v7),
    }
    daily_probe = {
        "status": "quote_close_build",
        "summary": {
            "row_count": int(stock_part.height),
            "unique_symbols": int(stock_part["symbol"].n_unique()),
            "close_nonnull": int(stock_part["close"].drop_nulls().len()),
            "current_date_seen": True,
            "expected_symbol_count": len(current_symbols),
            "symbols_complete": True,
            "missing_symbols": [],
            "present_symbol_count": len(current_symbols),
        },
        "source": "sina_realtime_close_quote_provisional",
        "quote_success": int(stock_quote.height),
        "quote_failure": int(quote_evidence["stock_failure"]),
        "current_members_covered": len(current_part),
    }
    sync_evidence = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "observation_date": OBSERVATION_DATE.isoformat(),
        "requested_date": OBSERVATION_DATE.isoformat(),
        "resolved_observation_date": OBSERVATION_DATE.isoformat(),
        "status": "completed",
        "errors": [],
        "steps": {
            "quote_verify": {
                "status": "completed",
                "stock_success": int(stock_quote.height),
                "stock_failure": int(quote_evidence["stock_failure"]),
                "index_success": int(quote_evidence["index_success"]),
            },
            "kline_daily_append": {
                "status": "completed",
                "rows": int(stock_part.height),
                "sha256": stock_sha,
            },
            "compute_enriched": {
                "status": "completed",
                "rows": int(stock_part.height),
                "sha256": enriched_sha,
                "method": "compute_enriched_full_history_select_2026-12-07",
            },
            "kline_index_append": {
                "status": "completed",
                "rows": int(index_part.height),
                "daily_sha256": index_sha,
                "enriched_sha256": index_enriched_sha,
            },
        },
        "before": {
            "kline_daily": "2026-12-04",
            "kline_daily_enriched": "2026-12-04",
            "kline_index_daily": "2026-12-04",
            "kline_index_enriched": "2026-12-04",
        },
        "after": {
            "kline_daily": OBSERVATION_DATE.isoformat(),
            "kline_daily_enriched": OBSERVATION_DATE.isoformat(),
            "kline_index_daily": OBSERVATION_DATE.isoformat(),
            "kline_index_enriched": OBSERVATION_DATE.isoformat(),
        },
        "requested_date_available": True,
        "fallback_used": False,
        "fallback_reason": None,
        "daily_bar_availability": R615.evaluate_daily_bar_finality(
            cn_now(), OBSERVATION_DATE
        ),
        "daily_probe": daily_probe,
        "local_daily_gate": local_gate,
        "quote": {
            "manifest_sha256": quote_evidence["manifest_sha256"],
            "stock_sha256": quote_evidence["hashes"]["stock"],
            "index_sha256": quote_evidence["hashes"]["index"],
            "failures_sha256": quote_evidence["hashes"]["failures"],
            "source": "sina_realtime_close_quote_provisional",
            "success": int(stock_quote.height),
            "failure": int(quote_evidence["stock_failure"]),
            "current_members_complete": True,
        },
        "daily_k": daily_manifest,
        "provisional_quote": True,
        "requires_history_crosscheck": "R618",
        "completed_at": _now(),
    }
    return sync_evidence, daily_manifest


def _failed_daily_evidence(reason: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "observation_date": OBSERVATION_DATE.isoformat(),
        "requested_date": OBSERVATION_DATE.isoformat(),
        "resolved_observation_date": OBSERVATION_DATE.isoformat(),
        "status": "failed",
        "errors": [reason],
        "steps": {},
        "before": {
            "kline_daily": "2026-12-04",
            "kline_daily_enriched": "2026-12-04",
            "kline_index_daily": "2026-12-04",
            "kline_index_enriched": "2026-12-04",
        },
        "after": {},
        "requested_date_available": False,
        "fallback_used": False,
        "fallback_reason": reason,
        "daily_bar_availability": R615.evaluate_daily_bar_finality(
            cn_now(), OBSERVATION_DATE
        ),
        "daily_probe": {
            "status": "failed",
            "summary": {
                "row_count": 0,
                "unique_symbols": 0,
                "close_nonnull": 0,
                "current_date_seen": False,
                "expected_symbol_count": EXPECTED_CURRENT_MEMBERS,
                "symbols_complete": False,
                "missing_symbols": [],
                "present_symbol_count": 0,
            },
            "errors": [reason],
        },
        "local_daily_gate": {
            "pass": False,
            "checks": {},
            "daily_rows": 0,
            "daily_close_nonnull": 0,
            "benchmark_present": False,
            "current_members_covered": 0,
            "v7_missing_quote_symbols": None,
        },
        "provisional_quote": True,
        "requires_history_crosscheck": "R618",
        "completed_at": _now(),
    }


def _known_limits(status: str) -> list[str]:
    limits = [
        "2026-12-07 日K由新浪实时收盘 quote 构建，暂为 provisional_quote；必须由 R618 历史接口复核。",
        "AH premium 仍 blocked，沿用最后有效 scan 后不再捏造或前向填充。",
        "2026-12-07 成分使用当前官方 300 名单的非严格 PIT 当前快照代理。",
        "行业分类是冻结的当前映射，不是历史 PIT 行业版本。",
        "ETF 份额变化和北向日度因子在无 v7 源时可为 null。",
        "R617 是独立 OOS 第 1 日；单日记录不能确认收益、Sharpe 或可上线性。",
        "不生成订单、纸面目标、active version 或生产配置。",
    ]
    if status == "data_gap":
        limits.insert(
            0,
            "2026-12-07 revision 3 仍为 data_gap，不推进独立 OOS 有效窗口。",
        )
    return limits


def _standard_validation_receipt() -> dict[str, Any]:
    return R615._standard_validation_receipt()


def _freeze_data_readiness() -> dict[str, Any]:
    current = cn_now()
    finality = R615.evaluate_daily_bar_finality(current, OBSERVATION_DATE)
    quote = _quote_evidence()
    v7 = R616._v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    checks = {
        "market_closed": bool(finality["available"]),
        "quote_valid": bool(quote["valid"]),
        "quote_current_members_complete": int(
            quote["manifest"]["stock_quote"].get("missing_current_members_count", -1)
        )
        == 0,
        "v7_tree_matches": v7["tree_sha256"] == EXPECTED_V7_TREE_BEFORE_SHA256,
        "v7_last_date_matches": v7["last_date"] == EXPECTED_V7_LAST_DATE_BEFORE.isoformat(),
        "v7_partition_count_matches": int(v7["partition_count"])
        == EXPECTED_V7_PARTITION_COUNT_BEFORE,
    }
    return {
        "checked_at": current.isoformat(timespec="seconds"),
        "daily_bar_availability": finality,
        "quote": {
            "valid": bool(quote["valid"]),
            "manifest_sha256": quote["manifest_sha256"],
            "stock_sha256": quote["hashes"]["stock"],
            "index_sha256": quote["hashes"]["index"],
            "failures_sha256": quote["hashes"]["failures"],
            "stock_success": quote["stock_success"],
            "stock_failure": quote["stock_failure"],
            "index_success": quote["index_success"],
            "current_members_complete": checks["quote_current_members_complete"],
        },
        "v7_before": v7,
        "checks": checks,
        "ready": all(checks.values()),
        "policy": "freeze is read-only; run builds daily K and v7 partition",
    }


def freeze_preregistration() -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        verify_preregistration()
        return PREREG
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R617 result exists before preregistration")
    _verify_upstream_hashes()
    ledger, _records = _verify_initial_ledger()
    membership_gate = _membership_gate()
    readiness = _freeze_data_readiness()
    quote = readiness["quote"]
    standard_validation = {
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "Non-return quote-sourced shadow observation; no GBM return claim.",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "R578/R577A rules, cost axes and v7 fields are frozen.",
        },
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Can a post-close Sina realtime quote snapshot construct a provisional "
            "2026-12-07 daily K, extend v7 to 459 rows, and complete the first formal "
            "independent forward-OOS shadow observation when historical daily endpoints lag?"
        ),
        "hypothesis": (
            "If every current HS300 member has a quote dated 2026-12-07 with time >= "
            "15:00:00, the quote-built provisional daily K passes v7 row/field/scan gates, "
            "and the frozen R578 score selects ten industry-capped targets, then revision 3 "
            "is observed_provisional, counts toward the independent OOS window, and remains "
            "provisional pending R618 history cross-check."
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "sina_realtime_close_quote_provisional_reconstructed_daily_k",
        "input_hashes": _stable_input_hashes(),
        "parameters": {
            "classification": "independent_forward_oos_shadow_day1_quote_revision3",
            "source_research_id": "R616",
            "prior_revision": 2,
            "prior_revision_status": "data_gap",
            "prior_revision_record_sha256": EXPECTED_R616_REVISION2_RECORD_SHA256,
            "daily_append_runner": "R610",
            "incremental_data_runner": "R611",
            "observation_date": OBSERVATION_DATE.isoformat(),
            "formal_forward_oos_start": FORMAL_FORWARD_OOS_START.isoformat(),
            "daily_close": "15:00 Asia/Shanghai",
            "quote": {
                "source": "sina_realtime_close_quote_provisional",
                "endpoint": "https://hq.sinajs.cn/list=<up to 50 canonical sh/sz codes>",
                "referer": "https://finance.sina.com.cn",
                "user_agent": "Mozilla/5.0",
                "trust_env": False,
                "batch_size_max": 50,
                "required_date": OBSERVATION_DATE.isoformat(),
                "required_time_min": "15:00:00",
                "stock_fields": "parts[0]=name,1=open,2=prev_close,3=close,4=high,5=low,8=volume_shares,9=amount_yuan,30=date,31=time",
                "stock_volume_unit": "hands = floor(parts[8] / 100)",
                "index_code": "sh000300",
                "index_volume_unit": "shares = parts[8]",
                "critical_universe": "current 300 HS300 members must all pass",
                "ever_member_failures": "retained in failure list and excluded from daily K; must not intersect current members",
                "provisional": True,
                "history_crosscheck": "R618",
            },
            "quote_manifest_sha256": quote["manifest_sha256"],
            "quote_stock_sha256": quote["stock_sha256"],
            "quote_index_sha256": quote["index_sha256"],
            "quote_failures_sha256": quote["failures_sha256"],
            "quote_success": int(quote["stock_success"]),
            "quote_failure": int(quote["stock_failure"]),
            "quote_index_success": int(quote["index_success"]),
            "membership_policy": "frozen_current_official_snapshot_proxy_non_strict_pit",
            "membership_required_count": EXPECTED_CURRENT_MEMBERS,
            "membership_ttl_hours": 6,
            "membership_gate": membership_gate,
            "industry_cap": R608.INDUSTRY_CAP,
            "max_positions": R608.MAX_POSITIONS,
            "entry_score": R608.ENTRY_SCORE,
            "top_rank": R608.TOP_RANK,
            "v7_dataset_id": R615.V7_ID,
            "v7_tree_before_append": EXPECTED_V7_TREE_BEFORE_SHA256,
            "v7_tree_after_append": None,
            "v7_partition_sha256_expected": None,
            "v7_partition_count_before": EXPECTED_V7_PARTITION_COUNT_BEFORE,
            "v7_last_date_before": EXPECTED_V7_LAST_DATE_BEFORE.isoformat(),
            "expected_partition_rows": EXPECTED_PARTITION_ROWS,
            "expected_partition_columns": EXPECTED_PARTITION_COLUMNS,
            "expected_daily_fields": EXPECTED_DAILY_FIELDS,
            "expected_scan_fields": EXPECTED_SCAN_FIELDS,
            "scan_cap_days": SCAN_CAP_DAYS,
            "freeze_readiness": readiness,
            "r616_result_sha256": EXPECTED_R616_RESULT_SHA256,
            "r616_preregistration_sha256": EXPECTED_R616_PREREG_SHA256,
            "r616_runner_sha256": EXPECTED_R616_RUNNER_SHA256,
            "r615_result_sha256": EXPECTED_R615_RESULT_SHA256,
            "r615_preregistration_sha256": EXPECTED_R615_PREREG_SHA256,
            "r615_runner_sha256": EXPECTED_R615_RUNNER_SHA256,
            "r611_result_sha256": EXPECTED_R611_RESULT_SHA256,
            "r611_preregistration_sha256": EXPECTED_R611_PREREG_SHA256,
            "r611_runner_sha256": EXPECTED_R611_RUNNER_SHA256,
            "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
            "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
            "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
            "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
            "r610_result_sha256": EXPECTED_R610_RESULT_SHA256,
            "r610_preregistration_sha256": EXPECTED_R610_PREREG_SHA256,
            "r610_runner_sha256": EXPECTED_R610_RUNNER_SHA256,
            "stop_rules_sha256": EXPECTED_R608_STOP_RULES_SHA256,
            "stop_rules": R608.frozen_stop_rules(),
            "standard_validation": standard_validation,
            "ledger_start": {
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
                "head_sha256": ledger["head_sha256"],
            },
        },
        "sample": {
            "observation_date": OBSERVATION_DATE.isoformat(),
            "expected_rows_per_v7_partition": EXPECTED_PARTITION_ROWS,
            "expected_daily_field_count": EXPECTED_DAILY_FIELDS,
            "target_count": R608.MAX_POSITIONS,
            "industry_cap": R608.INDUSTRY_CAP,
            "minimum_confirmatory_sessions": 1900,
            "maximum_confirmatory_sessions": 4400,
            "revision_history_required": [1, 2, 3],
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "quote_date_equals_observation_date": True,
            "quote_time_at_or_after_15_00": True,
            "current_members_complete": True,
            "daily_k_from_quote": True,
            "v7_partition_459": True,
            "v7_daily_fields_96": True,
            "scan_cap_45d": True,
            "ledger_hash_chain_valid": True,
            "paper_path_unchanged": True,
            "independent_oos_start": str(FORMAL_FORWARD_OOS_START),
            "data_gap_is_fail_closed": True,
        },
        "falsification_checks": [
            "quote date != 2026-12-07 or time < 15:00:00 produces revision-3 data_gap",
            "any current HS300 member missing from the quote produces revision-3 data_gap",
            "ever-member quote failures are retained and excluded; a failure in the current 300 cannot be ignored",
            "daily K is built only from quote rows and local history; no historical endpoint value is invented",
            "the 2026-12-07 v7 partition must contain 459 rows, 112 columns and 96 daily fields",
            "v7 historical partitions are not rewritten; the 2026-12-04 prefix tree remains fixed",
            "expired monthly scan fields are null except the existing zero gate flag",
            "AH premium remains blocked and is never forward-filled",
            "observed_provisional requires counts_toward_forward_oos=true but never claims historical cross-check completion",
            "paper paths, orders, paper targets, active_version and production remain untouched",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": _now(),
    }
    ResearchPreregistration.model_validate(payload)
    _write_immutable_or_same(PREREG, payload)
    return PREREG


def _load_preregistration() -> tuple[dict[str, Any], str]:
    prereg_hash = R608.verify_sidecar(PREREG)
    payload = json.loads(PREREG.read_text(encoding="utf-8"))
    model = ResearchPreregistration.model_validate(payload)
    if model.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R617 runner hash no longer matches preregistration")
    expected_inputs = payload.get("input_hashes") or {}
    current = _stable_input_hashes()
    for name, digest in expected_inputs.items():
        if current.get(name) != digest:
            raise RuntimeError(f"R617 preregistration input hash mismatch: {name}")
    if payload["parameters"]["stop_rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R617 stop rules changed")
    if payload["parameters"]["quote_manifest_sha256"] != sha256(QUOTE_MANIFEST):
        raise RuntimeError("R617 preregistered quote manifest changed")
    return payload, prereg_hash


def verify_preregistration() -> dict[str, Any]:
    payload, digest = _load_preregistration()
    return {
        "research_id": payload["research_id"],
        "research_type": payload["research_type"],
        "preregistration_sha256": digest,
        "runner_sha256": payload["runner_sha256"],
        "v7_tree_before_append": payload["parameters"]["v7_tree_before_append"],
        "quote_manifest_sha256": payload["parameters"]["quote_manifest_sha256"],
        "r608_stop_rules_sha256": payload["parameters"]["stop_rules_sha256"],
        "ledger_start": payload["parameters"]["ledger_start"],
    }


def _normalize_v7_verification(verification: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(verification)
    out["research_id"] = RESEARCH_ID
    out["generated_at"] = _now()
    return out


def _empty_v7_verification(reason: str, v7_before: Mapping[str, Any]) -> dict[str, Any]:
    return _normalize_v7_verification(
        {
            "schema_version": 1,
            "dataset_id": R615.V7_ID,
            "observation_date": OBSERVATION_DATE.isoformat(),
            "status": "not_attempted",
            "reason": reason,
            "before": dict(v7_before),
            "after": dict(v7_before),
            "new_partition": None,
            "daily_nonnull": None,
            "scan_cap": None,
            "gate": {
                "pass": False,
                "checks": {"daily_bar_final": False, "partition_written": False},
            },
        }
    )


def _v7_for_run() -> dict[str, Any]:
    target = R615.V7_TIMESERIES / f"date={OBSERVATION_DATE.isoformat()}" / "part.parquet"
    if target.is_file():
        verification = R616._verify_existing_v7_partition(
            {
                "parameters": {
                    "v7_tree_after_append": None,
                    "v7_partition_sha256_expected": None,
                }
            }
        )
        return _normalize_v7_verification(verification)
    before = R616._v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    if before["tree_sha256"] != EXPECTED_V7_TREE_BEFORE_SHA256:
        raise RuntimeError("R617 v7 prefix tree changed before append")
    verification = R615._append_v7_partition(OBSERVATION_DATE)
    verification["status"] = "appended_and_verified"
    return _normalize_v7_verification(verification)


def _data_gap_record(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    daily_evidence: Mapping[str, Any],
    v7_verification: Mapping[str, Any],
    existing_records: Sequence[Mapping[str, Any]],
    reasons: Sequence[str],
) -> dict[str, Any]:
    finality = daily_evidence.get("daily_bar_availability") or R615.evaluate_daily_bar_finality(
        cn_now(), OBSERVATION_DATE
    )
    probe = daily_evidence.get("daily_probe") or {
        "status": "failed",
        "summary": {"symbols_complete": False},
    }
    v7_meta = v7_verification.get("after") or v7_verification.get("before") or {
        "dataset_id": R615.V7_ID,
        "last_date": EXPECTED_V7_LAST_DATE_BEFORE.isoformat(),
        "tree_sha256": EXPECTED_V7_TREE_BEFORE_SHA256,
        "config_sha256": EXPECTED_V7_CONFIG_SHA256,
    }
    record = R615.build_data_gap_observation(
        observation_date=OBSERVATION_DATE,
        reasons=reasons,
        finality=finality,
        probe=probe,
        membership=R615._membership_from_frozen(),
        v7_meta=v7_meta,
        existing_records=existing_records,
        preregistration_sha256=prereg_hash,
        spec_sha256=spec_hash,
        runner_sha256=sha256(Path(__file__).resolve()),
    )
    record["research_id"] = RESEARCH_ID
    record["observation_basis"] = "v7_daily_independent_oos_quote_revision3"
    record["runner_sha256"] = sha256(Path(__file__).resolve())
    record["counts_toward_forward_oos"] = False
    record["revision"] = 3
    record["prior_revision"] = 2
    record["prior_revision_status"] = "data_gap"
    record["prior_record_sha256"] = EXPECTED_R616_REVISION2_RECORD_SHA256
    record["data_integrity"]["checks"]["prior_revision_data_gap"] = True
    record["data_integrity"]["checks"]["revision3_required"] = True
    record["data_integrity"]["checks"]["quote_provisional"] = True
    record["v7_incremental"] = {
        "dataset_id": R615.V7_ID,
        "status": str(v7_verification.get("status") or "not_attempted"),
        "reason": str(v7_verification.get("reason") or ""),
        "partition_verified": bool((v7_verification.get("gate") or {}).get("pass")),
        "tree_before": (v7_verification.get("before") or {}).get("tree_sha256"),
        "tree_after": (v7_verification.get("after") or {}).get("tree_sha256"),
        "new_partition": v7_verification.get("new_partition"),
        "daily_nonnull": v7_verification.get("daily_nonnull"),
        "scan_cap": v7_verification.get("scan_cap"),
    }
    record["daily_k_build"] = {
        "status": str(daily_evidence.get("status") or "failed"),
        "provisional_quote": True,
        "requires_history_crosscheck": "R618",
        "quote_manifest_sha256": (daily_evidence.get("quote") or {}).get("manifest_sha256"),
        "errors": list(daily_evidence.get("errors") or []),
    }
    record["known_limits"] = _known_limits("data_gap")
    record["created_at"] = _now()
    record["stop"] = R610.evaluate_stop_conditions(
        R610._latest_revision_records([*existing_records, record]), record
    )
    return record


def _observed_record(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    daily_evidence: Mapping[str, Any],
    v7_verification: Mapping[str, Any],
    existing_records: Sequence[Mapping[str, Any]],
    paper_before: Mapping[str, Any],
) -> dict[str, Any]:
    old_snapshot_dir = R615.SNAPSHOT_DIR
    old_r611_snapshot_dir = R611.SNAPSHOT_DIR
    R615.SNAPSHOT_DIR = SNAPSHOT_DIR
    R611.SNAPSHOT_DIR = SNAPSHOT_DIR
    try:
        v7_meta = {
            **v7_verification["after"],
            "verification_sha256": hashlib.sha256(
                (_canonical_text(v7_verification) + "\n").encode("utf-8")
            ).hexdigest(),
        }
        record = R615._build_observed_observation(
            prereg=prereg,
            prereg_hash=prereg_hash,
            spec_hash=spec_hash,
            sync_evidence=daily_evidence,
            v7_meta=v7_meta,
            v7_verification=v7_verification,
            existing_records=existing_records,
            paper_before=paper_before,
        )
    finally:
        R615.SNAPSHOT_DIR = old_snapshot_dir
        R611.SNAPSHOT_DIR = old_r611_snapshot_dir
    record["research_id"] = RESEARCH_ID
    record["observation_basis"] = "v7_daily_independent_oos_quote_revision3"
    record["revision"] = 3
    record["prior_revision"] = 2
    record["prior_revision_status"] = "data_gap"
    record["prior_record_sha256"] = EXPECTED_R616_REVISION2_RECORD_SHA256
    record["data_integrity"]["checks"]["prior_revision_data_gap"] = True
    record["data_integrity"]["checks"]["revision3_required"] = True
    record["data_integrity"]["checks"]["quote_provisional"] = True
    record["daily_k_build"] = {
        "status": "quote_provisional_observed",
        "provisional_quote": True,
        "requires_history_crosscheck": "R618",
        "manifest_sha256": sha256(QUOTE_DAILY_MANIFEST),
        "manifest_path": QUOTE_DAILY_MANIFEST.relative_to(ROOT).as_posix(),
        "quote_manifest_sha256": (daily_evidence.get("quote") or {}).get("manifest_sha256"),
        "quote_success": (daily_evidence.get("quote") or {}).get("success"),
        "quote_failure": (daily_evidence.get("quote") or {}).get("failure"),
        "daily_rows": (daily_evidence.get("local_daily_gate") or {}).get("daily_rows"),
        "current_members_covered": (daily_evidence.get("local_daily_gate") or {}).get(
            "current_members_covered"
        ),
        "partitions": (daily_evidence.get("daily_k") or {}).get("partitions"),
        "benchmark": (daily_evidence.get("daily_k") or {}).get("benchmark"),
    }
    if record["status"] != "observed" or record["data_integrity"].get("failed_checks"):
        record["status"] = "data_gap"
        record["counts_toward_forward_oos"] = False
        record["known_limits"] = _known_limits("data_gap")
        record["stop"] = R610.evaluate_stop_conditions(
            R610._latest_revision_records([*existing_records, record]), record
        )
        record["created_at"] = _now()
        return record
    # R615 treats an unappended record as revision 1.  R617 is revision 3, so
    # re-rank it explicitly and recompute revision-aware excess metrics after
    # assigning the real revision.
    R615._recompute_forward_metrics(record, existing_records)
    record["data_integrity"]["reasons"] = []
    record["status"] = "observed_provisional"
    record["counts_toward_forward_oos"] = True
    record["data_integrity"]["status"] = "observed_provisional"
    record["known_limits"] = _known_limits("observed_provisional")
    # Recompute stop conditions under the provisional status and the final daily
    # excess values embedded by _build_observed_observation.
    record["stop"] = R610.evaluate_stop_conditions(
        R610._latest_revision_records([*existing_records, record]), record
    )
    record["created_at"] = _now()
    return record


def _record_path(record: Mapping[str, Any]) -> str:
    return R615._record_path(record)


def _paper_hash(fingerprint: Mapping[str, Any]) -> str:
    return _hash_json(dict(fingerprint))


def _result_payload(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    record: Mapping[str, Any],
    ledger: Mapping[str, Any],
    daily_evidence: Mapping[str, Any],
    v7_verification: Mapping[str, Any],
    paper_before: Mapping[str, Any],
    paper_after: Mapping[str, Any],
) -> dict[str, Any]:
    finality = record.get("daily_bar_availability") or {}
    v7_meta = record.get("v7_incremental") or {}
    observation_status = str(record["status"])
    availability_pass = bool(finality.get("available")) and bool(
        (record.get("data_integrity") or {}).get("checks", {}).get("daily_bar_final")
    )
    daily_pass = bool(
        (daily_evidence.get("local_daily_gate") or {}).get("pass")
        and (record.get("daily_k_build") or {}).get("status")
        in {"quote_provisional_observed"}
    )
    v7_pass = bool((v7_verification.get("gate") or {}).get("pass"))
    oos_judgment_correct = (
        record.get("counts_toward_forward_oos") is True
        if observation_status in {"observed", "observed_provisional"}
        else record.get("counts_toward_forward_oos") is False
    )
    checks = {
        "daily_bar_availability_recorded": "daily_bar_availability" in record,
        "quote_artifacts_valid": bool((daily_evidence.get("quote") or {}).get("current_members_complete")),
        "daily_k_build_valid": daily_pass,
        "v7_gate_recorded": "gate" in v7_verification,
        "ledger_hash_chain_valid": bool(ledger["valid"]),
        "paper_path_unchanged": dict(paper_before) == dict(paper_after),
        "independent_oos_judgment_correct": oos_judgment_correct,
        "record_fields_complete": R615.observation_field_gate(record)["pass"],
        "stop_conditions_evaluated": bool(record["stop"].get("evaluations")),
        "standard_validation_explicit_not_applicable": True,
        "no_execution_outputs": True,
        "revision_history_preserved": int(record["revision"]) == 3,
        "target_count_10_if_observed": (
            observation_status not in {"observed", "observed_provisional"}
            or int((record.get("selection") or {}).get("target_count") or 0) == 10
        ),
        "quote_provisional_flagged": bool(
            (record.get("daily_k_build") or {}).get("provisional_quote")
        )
        and (record.get("daily_k_build") or {}).get("requires_history_crosscheck") == "R618",
        "v7_tree_bound": (
            v7_meta.get("tree_after") is not None
            and (v7_verification.get("after") or {}).get("tree_sha256")
            == v7_meta.get("tree_after")
        ),
        "daily_build_manifest_bound": bool(
            (record.get("daily_k_build") or {}).get("manifest_sha256")
        ),
    }
    process_pass = all(checks.values())
    gate_pass = process_pass and availability_pass and daily_pass and v7_pass
    observation = {
        "date": record["date"],
        "status": observation_status,
        "counts_toward_forward_oos": bool(record.get("counts_toward_forward_oos")),
        "revision": record.get("revision"),
        "prior_revision": 2,
        "prior_revision_status": "data_gap",
        "record_sha256": record["record_sha256"],
        "record_path": _record_path(record),
        "membership_as_of": (record.get("membership") or {}).get("as_of"),
        "membership_count": (record.get("membership") or {}).get("count"),
        "membership_is_pit": (record.get("membership") or {}).get("is_pit"),
        "membership_proxy_used": (record.get("membership") or {}).get("proxy_used"),
        "target_count": (record.get("selection") or {}).get("target_count"),
        "targets": (record.get("selection") or {}).get("targets", []),
        "benchmark": dict(record.get("benchmark") or {}),
        "execution_constraints": dict(record.get("execution_constraints") or {}),
        "portfolios": dict(record.get("portfolios") or {}),
        "2x": dict((record.get("metrics") or {}).get("2x") or {}),
        "3x": dict((record.get("metrics") or {}).get("3x") or {}),
        "failed_checks": list(
            (record.get("data_integrity") or {}).get("failed_checks") or []
        ),
        "daily_k_build": dict(record.get("daily_k_build") or {}),
    }
    daily_sha = hashlib.sha256((_canonical_text(daily_evidence) + "\n").encode()).hexdigest()
    v7_sha = hashlib.sha256((_canonical_text(v7_verification) + "\n").encode()).hexdigest()
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": prereg_hash,
        "generated_at": _now(),
        "conclusion": "watch_only",
        "gate_results": {
            "pass": gate_pass,
            "process_pass": process_pass,
            "availability_pass": availability_pass,
            "daily_k_pass": daily_pass,
            "v7_pass": v7_pass,
            "checks": checks,
            "blocked": observation_status == "data_gap",
            "blocked_reasons": list(
                (record.get("data_integrity") or {}).get("reasons") or []
            ),
            "observation_status": observation_status,
            "counts_toward_forward_oos": bool(
                record.get("counts_toward_forward_oos")
            ),
        },
        "metrics": {
            "standard_validation": _standard_validation_receipt(),
            "freeze": {
                "r616_result_sha256": EXPECTED_R616_RESULT_SHA256,
                "r616_preregistration_sha256": EXPECTED_R616_PREREG_SHA256,
                "r616_runner_sha256": EXPECTED_R616_RUNNER_SHA256,
                "r615_result_sha256": EXPECTED_R615_RESULT_SHA256,
                "r615_preregistration_sha256": EXPECTED_R615_PREREG_SHA256,
                "r615_runner_sha256": EXPECTED_R615_RUNNER_SHA256,
                "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
                "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
                "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
                "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
                "r611_result_sha256": EXPECTED_R611_RESULT_SHA256,
                "r611_preregistration_sha256": EXPECTED_R611_PREREG_SHA256,
                "r611_runner_sha256": EXPECTED_R611_RUNNER_SHA256,
                "v7_tree_before_append": prereg["parameters"]["v7_tree_before_append"],
                "v7_tree_after_append": v7_meta.get("tree_after"),
                "v7_config_sha256": EXPECTED_V7_CONFIG_SHA256,
                "stop_rules_sha256": EXPECTED_R608_STOP_RULES_SHA256,
                "preregistration_sha256": prereg_hash,
            },
            "quote": {
                "manifest_sha256": sha256(QUOTE_MANIFEST),
                "stock_sha256": sha256(QUOTE_STOCK),
                "index_sha256": sha256(QUOTE_INDEX),
                "failures_sha256": sha256(QUOTE_FAILURES),
                "source": "sina_realtime_close_quote_provisional",
                "stock_requested": EXPECTED_EVER_MEMBERS,
                "stock_success": (daily_evidence.get("quote") or {}).get("success"),
                "stock_failure": (daily_evidence.get("quote") or {}).get("failure"),
                "index_success": 1,
                "provisional": True,
                "requires_history_crosscheck": "R618",
            },
            "daily_k": dict(daily_evidence.get("daily_k") or {}),
            "daily_bar_availability": dict(finality),
            "daily_probe": dict(daily_evidence.get("daily_probe") or {}),
            "v7": {
                **dict(v7_verification),
                "attachment": V7_ARTIFACT.name,
                "attachment_sha256": v7_sha,
            },
            "observation": observation,
            "independent_oos": {
                "start": FORMAL_FORWARD_OOS_START.isoformat(),
                "effective_sessions": int(
                    (record.get("stop") or {}).get(
                        "effective_forward_oos_sessions"
                    )
                    or 0
                ),
                "cumulative_excess_2x": observation["2x"].get("cumulative_excess"),
                "cumulative_excess_3x": observation["3x"].get("cumulative_excess"),
                "rolling_60d_excess_2x": observation["2x"].get("rolling_60d_excess"),
                "rolling_60d_excess_3x": observation["3x"].get("rolling_60d_excess"),
            },
            "revision_history": {
                "revision_1": {
                    "research_id": "R615",
                    "status": "data_gap",
                    "counts_toward_forward_oos": False,
                    "record_sha256": EXPECTED_R615_REVISION1_RECORD_SHA256,
                },
                "revision_2": {
                    "research_id": "R616",
                    "status": "data_gap",
                    "counts_toward_forward_oos": False,
                    "record_sha256": EXPECTED_R616_REVISION2_RECORD_SHA256,
                },
                "revision_3": {
                    "research_id": RESEARCH_ID,
                    "status": observation_status,
                    "counts_toward_forward_oos": bool(
                        record.get("counts_toward_forward_oos")
                    ),
                    "record_sha256": record["record_sha256"],
                },
                "latest_revision": 3,
            },
            "ledger": {
                "path": R608.SHADOW_LEDGER_RELATIVE,
                "head_path": R608.SHADOW_HEAD_RELATIVE,
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
                "head_sha256": ledger["head_sha256"],
                "append_only": True,
            },
            "stop_conditions": {
                "rules_sha256": record["stop"]["rules_sha256"],
                "state": record["stop"]["state"],
                "triggered": record["stop"]["triggered"],
                "trigger": record["stop"]["trigger"],
                "consecutive_data_gap_sessions": record["stop"][
                    "consecutive_data_gap_sessions"
                ],
                "effective_forward_oos_sessions": record["stop"][
                    "effective_forward_oos_sessions"
                ],
                "evaluations": record["stop"]["evaluations"],
            },
            "paper": {
                "before_sha256": _paper_hash(paper_before),
                "after_sha256": _paper_hash(paper_after),
                "unchanged": dict(paper_before) == dict(paper_after),
            },
            "daily_evidence_attachment": {
                "name": DAILY_ARTIFACT.name,
                "sha256": daily_sha,
            },
        },
        "source_result_hashes": [
            EXPECTED_R616_RESULT_SHA256,
            EXPECTED_R611_RESULT_SHA256,
            EXPECTED_R608_RESULT_SHA256,
            prereg["parameters"]["v7_tree_before_append"],
            str(v7_meta.get("tree_after") or prereg["parameters"]["v7_tree_before_append"]),
            sha256(QUOTE_MANIFEST),
            sha256(QUOTE_DAILY_MANIFEST) if QUOTE_DAILY_MANIFEST.is_file() else "",
            daily_sha,
            v7_sha,
        ],
        "formal_evidence": None,
        "known_limits": list(record.get("known_limits") or []),
        "negative_knowledge": [
            "The 2026-12-07 daily K is a quote-built provisional session; R618 must cross-check it against the historical daily interface.",
            "AH premium scan remains blocked and is never fabricated or forward-filled.",
            "2026-12-07 membership is the current official 300-name snapshot proxy, not a strict PIT vintage.",
            *(
                [
                    "The observation is data_gap and does not advance the effective OOS window."
                ]
                if observation_status == "data_gap"
                else []
            ),
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, float):
        return f"{value:.10f}".rstrip("0").rstrip(".")
    return str(value)


def _result_markdown(payload: Mapping[str, Any]) -> str:
    checks = payload["gate_results"]["checks"]
    observation = payload["metrics"]["observation"]
    quote = payload["metrics"]["quote"]
    daily = payload["metrics"]["daily_k"]
    v7 = payload["metrics"]["v7"]
    ledger = payload["metrics"]["ledger"]
    stop = payload["metrics"]["stop_conditions"]
    independent = payload["metrics"]["independent_oos"]
    targets = [row["symbol"] for row in observation.get("targets") or []]
    lines = [
        "# R617 新浪收盘 quote 构建日K与独立 OOS 首日观察（revision 3）",
        "",
        "## 结论",
        "",
        "- 研究合同结论：`watch_only`。",
        f"- 2026-12-07 最新观察状态：`{observation['status']}`；计入独立 OOS：`{observation['counts_toward_forward_oos']}`。",
        f"- quote 日K门禁：`{payload['gate_results']['daily_k_pass']}`；v7 门禁：`{payload['gate_results']['v7_pass']}`。",
        "- 未生成订单、纸面目标、active version 或生产配置。",
        "",
        "## 冻结哈希",
        "",
        f"- R616 runner / prereg / result：`{payload['metrics']['freeze']['r616_runner_sha256']}` / `{payload['metrics']['freeze']['r616_preregistration_sha256']}` / `{payload['metrics']['freeze']['r616_result_sha256']}`",
        f"- R611 runner / prereg / result：`{payload['metrics']['freeze']['r611_runner_sha256']}` / `{payload['metrics']['freeze']['r611_preregistration_sha256']}` / `{payload['metrics']['freeze']['r611_result_sha256']}`",
        f"- R608 runner / prereg / result / spec：`{payload['metrics']['freeze']['r608_runner_sha256']}` / `{payload['metrics']['freeze']['r608_preregistration_sha256']}` / `{payload['metrics']['freeze']['r608_result_sha256']}` / `{payload['metrics']['freeze']['r608_spec_sha256']}`",
        f"- v7 tree before / after：`{payload['metrics']['freeze']['v7_tree_before_append']}` / `{_fmt(payload['metrics']['freeze']['v7_tree_after_append'])}`",
        f"- R617 preregistration：`{payload['metrics']['freeze']['preregistration_sha256']}`",
        f"- stop rules：`{payload['metrics']['freeze']['stop_rules_sha256']}`",
        "",
        "## 新浪收盘 quote",
        "",
        f"- 来源：`{quote['source']}`；provisional：`{quote['provisional']}`；待 R618 历史复核。",
        f"- quote manifest sha256：`{quote['manifest_sha256']}`。",
        f"- 请求 / 成功 / 失败：{quote['stock_requested']} / {quote['stock_success']} / {quote['stock_failure']}；指数成功：{quote['index_success']}。",
        f"- quote stock / index / failures sha256：`{quote['stock_sha256']}` / `{quote['index_sha256']}` / `{quote['failures_sha256']}`。",
        "",
        "## 12-07 日K构建",
        "",
        f"- 日K构建状态：`{daily.get('source')}`；provisional_quote：`{daily.get('provisional_quote')}`。",
        f"- kline_daily：{((daily.get('partitions') or {}).get('kline_daily') or {}).get('rows')} 行 / {((daily.get('partitions') or {}).get('kline_daily') or {}).get('columns')} 列；sha256 `{((daily.get('partitions') or {}).get('kline_daily') or {}).get('sha256')}`。",
        f"- kline_daily_enriched：{((daily.get('partitions') or {}).get('kline_daily_enriched') or {}).get('rows')} 行 / {((daily.get('partitions') or {}).get('kline_daily_enriched') or {}).get('columns')} 列；sha256 `{((daily.get('partitions') or {}).get('kline_daily_enriched') or {}).get('sha256')}`。",
        f"- 当前 300 成分覆盖：`{((daily.get('current_members') or {}).get('covered'))}` / 300；缺失：`{', '.join((daily.get('current_members') or {}).get('missing') or []) or '无'}`。",
        f"- 000300.SH close / prev_close / 日收益：`{_fmt((daily.get('benchmark') or {}).get('close'))}` / `{_fmt((daily.get('benchmark') or {}).get('prev_close'))}` / `{_fmt((daily.get('benchmark') or {}).get('daily_return'))}`。",
        "",
        "## v7 分区验证",
        "",
        f"- 状态：`{v7.get('status')}`；gate：`{(v7.get('gate') or {}).get('pass')}`。",
    ]
    new_partition = v7.get("new_partition")
    if new_partition:
        lines.extend(
            [
                f"- 12-07 分区：{new_partition.get('rows')} 行 / {new_partition.get('columns')} 列；sha256 `{new_partition.get('sha256')}`。",
                f"- 日度字段非空：{v7['daily_nonnull']['nonnull_cells']} / {v7['daily_nonnull']['total_cells']}，比例 `{v7['daily_nonnull']['nonnull_ratio']}`。",
                f"- scan 45 天 cap：`{v7['scan_cap']['rule_correct']}`。",
            ]
        )
    else:
        lines.append(f"- {v7.get('reason') or '未尝试追加 12-07 分区'}。")
    lines.extend(
        [
            "",
            "## 观察结果",
            "",
            f"- record / revision：`{observation['record_sha256']}` / `{observation['revision']}`。",
            f"- 历史：revision 1=`data_gap`（R615），revision 2=`data_gap`（R616），最新 revision=`{observation['revision']}`。",
            f"- 成分：as_of `{observation['membership_as_of']}`，count=`{observation['membership_count']}`，is_pit=`{observation['membership_is_pit']}`，proxy=`{observation['membership_proxy_used']}`。",
            f"- 目标数：{observation['target_count']} / 10；行业 cap={R608.INDUSTRY_CAP}。",
            f"- 目标：{', '.join(targets) or '无（data_gap，未评分）'}。",
            f"- 官方 000300.SH 日收益：`{_fmt((observation['benchmark'] or {}).get('daily_return'))}`。",
            f"- 2x NAV / 日超额 / 累计 / 滚动60日：`{_fmt(((observation['portfolios'] or {}).get('2x') or {}).get('nav'))}` / `{_fmt(observation['2x'].get('daily_excess'))}` / `{_fmt(observation['2x'].get('cumulative_excess'))}` / `{_fmt(observation['2x'].get('rolling_60d_excess'))}`。",
            f"- 3x NAV / 日超额 / 累计 / 滚动60日：`{_fmt(((observation['portfolios'] or {}).get('3x') or {}).get('nav'))}` / `{_fmt(observation['3x'].get('daily_excess'))}` / `{_fmt(observation['3x'].get('cumulative_excess'))}` / `{_fmt(observation['3x'].get('rolling_60d_excess'))}`。",
            f"- 数据失败项：{', '.join(observation['failed_checks']) or '无'}。",
            "",
            "## 账本与停止条件",
            "",
            f"- 账本 records / head：{ledger['record_count']} / `{ledger['last_record_hash']}`。",
            f"- 停止状态：`{stop['state']}`；triggered={stop['triggered']}；连续 data_gap={stop['consecutive_data_gap_sessions']}。",
            f"- 有效独立 OOS 会话：{stop['effective_forward_oos_sessions']}。",
            "",
            "## 已知限制",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in payload.get("known_limits") or [])
    lines.extend(
        [
            "",
            "## 不能推出的结论",
            "",
            "- 不能把 provisional quote 日K当作已经由历史接口复核的最终日K。",
            "- 不能把首日 watch_only 当作策略超额有效或可上线证据。",
            "- 不能把 12-07 当前成分快照代理写成严格 PIT 成分。",
            "- 不能补齐、前向填充或伪造 AH premium 与缺失的日度字段。",
            "- 不能根据本轮生成订单或纸面目标。",
            "",
        ]
    )
    return "\n".join(lines)


def run_revision3(now: datetime | None = None) -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R617 result already published; use preflight")
    _verify_upstream_hashes()
    _, existing_records = _verify_initial_ledger()
    if any(
        str(row.get("date")) == OBSERVATION_DATE.isoformat()
        and row.get("research_id") == RESEARCH_ID
        for row in existing_records
    ):
        raise RuntimeError("R617 revision 3 already exists; use preflight")
    paper_before = R608._paper_fingerprint()
    current = now or cn_now()
    finality = R615.evaluate_daily_bar_finality(current, OBSERVATION_DATE)
    v7_before = R616._v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    if v7_before["tree_sha256"] != prereg["parameters"]["v7_tree_before_append"]:
        raise RuntimeError("R617 v7 tree before runtime differs from preregistration")
    print("R617: verifying the post-close Sina quote snapshot", file=sys.stderr, flush=True)
    daily_evidence: dict[str, Any]
    v7_verification: dict[str, Any]
    reasons: list[str] = []
    if not finality["available"]:
        daily_evidence = _failed_daily_evidence(str(finality["reason"]))
        v7_verification = _empty_v7_verification(str(finality["reason"]), v7_before)
        reasons = [str(finality["reason"]), "quote daily-K build and v7 append were not attempted"]
    else:
        print("R617: building the provisional 2026-12-07 daily K from quote", file=sys.stderr, flush=True)
        try:
            daily_evidence, _daily_manifest = _build_daily_from_quotes()
        except Exception as exc:  # noqa: BLE001
            daily_evidence = _failed_daily_evidence(f"quote daily-K build failed: {exc}")
            v7_verification = _empty_v7_verification(
                f"quote daily-K build failed: {exc}", v7_before
            )
            reasons = [f"quote daily-K build failed: {exc}"]
        else:
            print("R617: appending and verifying the 2026-12-07 v7 partition", file=sys.stderr, flush=True)
            try:
                v7_verification = _v7_for_run()
            except Exception as exc:  # noqa: BLE001
                v7_verification = _empty_v7_verification(
                    f"v7 append failed: {exc}", v7_before
                )
                reasons = [f"v7 append failed: {exc}"]
            else:
                if not (v7_verification.get("gate") or {}).get("pass"):
                    reasons = ["v7 partition verification failed after append"]
    if reasons:
        record = _data_gap_record(
            prereg=prereg,
            prereg_hash=prereg_hash,
            spec_hash=EXPECTED_R608_SPEC_SHA256,
            daily_evidence=daily_evidence,
            v7_verification=v7_verification,
            existing_records=existing_records,
            reasons=reasons,
        )
    else:
        print("R617: building the v7 panel and scoring the ten targets", file=sys.stderr, flush=True)
        try:
            record = _observed_record(
                prereg=prereg,
                prereg_hash=prereg_hash,
                spec_hash=EXPECTED_R608_SPEC_SHA256,
                daily_evidence=daily_evidence,
                v7_verification=v7_verification,
                existing_records=existing_records,
                paper_before=paper_before,
            )
        except Exception as exc:  # noqa: BLE001
            record = _data_gap_record(
                prereg=prereg,
                prereg_hash=prereg_hash,
                spec_hash=EXPECTED_R608_SPEC_SHA256,
                daily_evidence={
                    **daily_evidence,
                    "daily_probe": {
                        **(daily_evidence.get("daily_probe") or {}),
                        "observed_error": str(exc),
                    },
                },
                v7_verification=v7_verification,
                existing_records=existing_records,
                reasons=[f"quote-sourced observed scoring failed: {exc}"],
            )
    if record["side_effects"]["paper_path_unchanged"] is not True:
        raise RuntimeError("R617 detected a paper side effect before append")
    appended = R608.append_shadow_observation(ROOT, record)
    stored = appended["record"]
    if stored["date"] != OBSERVATION_DATE.isoformat():
        raise RuntimeError("R617 appended a different date")
    if int(stored.get("revision") or 0) != 3:
        raise RuntimeError(f"R617 expected revision 3, got {stored.get('revision')}")
    if stored.get("prev_record_sha256") != EXPECTED_R616_REVISION2_RECORD_SHA256:
        raise RuntimeError("R617 revision 3 does not chain to R616 revision 2")
    if stored["research_id"] != RESEARCH_ID:
        raise RuntimeError("R617 appended a differently identified record")
    field_gate = R615.observation_field_gate(stored)
    if not field_gate["pass"]:
        raise RuntimeError(f"R617 record fields incomplete: {field_gate['missing']}")
    if stored["stop"]["rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R617 stop rules changed after append")
    paper_after = R608._paper_fingerprint()
    if dict(paper_before) != dict(paper_after):
        raise RuntimeError("R617 detected a paper side effect")
    ledger = R608.verify_shadow_ledger(ROOT)
    if int(ledger["record_count"]) != EXPECTED_LEDGER_RECORD_COUNT + 1:
        raise RuntimeError("R617 append did not add exactly one ledger record")

    daily_bytes = (_canonical_text(daily_evidence) + "\n").encode("utf-8")
    v7_bytes = (_canonical_text(v7_verification) + "\n").encode("utf-8")
    payload = _result_payload(
        prereg=prereg,
        prereg_hash=prereg_hash,
        record=stored,
        ledger=ledger,
        daily_evidence=daily_evidence,
        v7_verification=v7_verification,
        paper_before=paper_before,
        paper_after=paper_after,
    )
    if not payload["gate_results"]["process_pass"]:
        failed = [
            name for name, passed in payload["gate_results"]["checks"].items() if not passed
        ]
        raise RuntimeError(f"R617 process gate failed: {failed}")
    envelope = ResearchResultEnvelope.model_validate(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=_result_markdown(payload),
        operation="r617_shadow_oos_day1_quote_published",
        attachments=[
            (DAILY_ARTIFACT.name, daily_bytes),
            (V7_ARTIFACT.name, v7_bytes),
        ],
    )
    return {
        **payload,
        "published": {
            "result_path": published.result_path.relative_to(ROOT).as_posix(),
            "markdown_path": published.markdown_path.relative_to(ROOT).as_posix(),
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def preflight() -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    ledger = R608.verify_shadow_ledger(ROOT)
    result_hash = R608.verify_sidecar(RESULT)
    markdown_hash = R608.verify_sidecar(MARKDOWN)
    daily_hash = R608.verify_sidecar(DAILY_ARTIFACT)
    v7_hash = R608.verify_sidecar(V7_ARTIFACT)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate(prereg),
        result,
        preregistration_sha256=prereg_hash,
    )
    observation = result.metrics["observation"]
    record_hash = str(observation["record_sha256"])
    records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    same_date = [
        row for row in records if str(row.get("date")) == OBSERVATION_DATE.isoformat()
    ]
    if len(same_date) != 3:
        raise RuntimeError("R617 preflight expects exactly three 2026-12-07 revisions")
    revision1, revision2, stored = same_date
    if int(revision1.get("revision") or 0) != 1 or revision1.get("research_id") != "R615":
        raise RuntimeError("R617 preflight revision-1 order changed")
    if int(revision2.get("revision") or 0) != 2 or revision2.get("research_id") != "R616":
        raise RuntimeError("R617 preflight revision-2 order changed")
    if int(stored.get("revision") or 0) != 3 or stored.get("research_id") != RESEARCH_ID:
        raise RuntimeError("R617 preflight revision-3 order changed")
    if stored.get("record_sha256") != record_hash:
        raise RuntimeError("R617 result observation is not the latest ledger revision")
    field_gate = R615.observation_field_gate(stored)
    current_v7 = R616._v7_meta_through(OBSERVATION_DATE)
    v7_now = R616._v7_meta_through(EXPECTED_V7_LAST_DATE_BEFORE)
    expected_tree = result.metrics["freeze"]["v7_tree_after_append"]
    target = R615.V7_TIMESERIES / f"date={OBSERVATION_DATE.isoformat()}" / "part.parquet"
    checks = {
        "preregistration_valid": not errors,
        "ledger_chain_valid": bool(ledger["valid"]),
        "result_sidecar_valid": result_hash == sha256(RESULT),
        "markdown_sidecar_valid": markdown_hash == sha256(MARKDOWN),
        "daily_attachment_sidecar_valid": daily_hash == sha256(DAILY_ARTIFACT),
        "v7_attachment_sidecar_valid": v7_hash == sha256(V7_ARTIFACT),
        "result_binds_preregistration": not errors,
        "observation_fields_complete": field_gate["pass"],
        "observation_revision_three": int(stored["revision"]) == 3,
        "revision_history_preserved": (
            int(revision1["revision"]) == 1
            and revision1["status"] == "data_gap"
            and int(revision2["revision"]) == 2
            and revision2["status"] == "data_gap"
        ),
        "revision_three_chains_to_revision_two": (
            stored["prev_record_sha256"] == revision2["record_sha256"]
        ),
        "stop_conditions_frozen": stored["stop"]["rules"] == R608.frozen_stop_rules(),
        "paper_path_unchanged": bool(stored["side_effects"]["paper_path_unchanged"]),
        "output_policy_disabled": (
            result.output_policy.active_version is None
            and result.output_policy.orders_generated is False
            and result.output_policy.paper_target_generated is False
            and result.output_policy.production_enabled is False
        ),
        "runner_hash_matches": prereg["runner_sha256"] == sha256(Path(__file__).resolve()),
        "source_hashes_match": prereg["input_hashes"] == _stable_input_hashes(),
        "v7_current_tree_matches_result": current_v7["tree_sha256"] == expected_tree,
        "v7_prefix_unchanged": v7_now["tree_sha256"] == EXPECTED_V7_TREE_BEFORE_SHA256,
        "v7_partition_exists": target.is_file(),
        "quote_manifest_bound": result.metrics["quote"]["manifest_sha256"] == sha256(QUOTE_MANIFEST),
        "daily_manifest_bound": (
            result.metrics["daily_k"].get("quote_manifest_sha256")
            == sha256(QUOTE_MANIFEST)
        ),
        "independent_oos_judgment_correct": (
            stored.get("counts_toward_forward_oos") is True
            if stored.get("status") == "observed_provisional"
            else stored.get("counts_toward_forward_oos") is False
        ),
        "result_observation_status_matches": result.gate_results.get(
            "observation_status"
        )
        == stored["status"],
        "target_count_ten_if_observed": (
            stored["status"] not in {"observed", "observed_provisional"}
            or int((stored.get("selection") or {}).get("target_count") or 0) == 10
        ),
        "quote_provisional_flagged": bool(
            (stored.get("daily_k_build") or {}).get("provisional_quote")
        ),
        "conclusion_watch_only": result.conclusion == "watch_only",
    }
    if stored["status"] == "data_gap" and result.metrics["daily_bar_availability"]["available"]:
        checks["data_gap_has_explicit_reason"] = bool(stored["data_integrity"]["reasons"])
    if not all(checks.values()):
        failed = [name for name, value in checks.items() if not value]
        raise RuntimeError(f"R617 preflight failed: {failed}")

    research_ledger = ResearchLedger(DATA)
    bindings = [
        row
        for row in research_ledger.records()
        if row.operation == "r617_shadow_oos_day1_quote_published"
        and (row.input_fingerprints or {}).get("research_id") == RESEARCH_ID
    ]
    if len(bindings) != 1:
        raise RuntimeError("R617 preflight expects one research-ledger binding")
    binding = bindings[0]
    result_ref = RESULT.relative_to(DATA).as_posix()
    markdown_ref = MARKDOWN.relative_to(DATA).as_posix()
    evidence_refs = {
        str(item.get("path")) if isinstance(item, Mapping) else str(item)
        for item in binding.evidence_refs
    }
    if result_ref not in evidence_refs or markdown_ref not in evidence_refs:
        raise RuntimeError("R617 research-ledger binding misses result or markdown")
    return {
        "valid": True,
        "process_pass": True,
        "checks": checks,
        "preregistration_sha256": prereg_hash,
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "daily_build_sha256": daily_hash,
        "v7_verification_sha256": v7_hash,
        "quote_manifest_sha256": sha256(QUOTE_MANIFEST),
        "daily_bar_available": bool(result.metrics["daily_bar_availability"]["available"]),
        "v7_gate_pass": bool(result.metrics["v7"]["gate"]["pass"]),
        "ledger": {
            "record_count": ledger["record_count"],
            "last_record_hash": ledger["last_record_hash"],
            "ledger_sha256": ledger["ledger_sha256"],
            "head_sha256": ledger["head_sha256"],
        },
        "research_ledger_record_id": binding.record_id,
        "observation": {
            "date": stored["date"],
            "revision": stored["revision"],
            "status": stored["status"],
            "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
            "record_sha256": stored["record_sha256"],
            "target_count": (stored.get("selection") or {}).get("target_count"),
            "targets": [
                row["symbol"] for row in (stored.get("selection") or {}).get("targets", [])
            ],
            "2x": stored["metrics"]["2x"],
            "3x": stored["metrics"]["3x"],
        },
        "v7_tree_sha256": current_v7["tree_sha256"],
        "v7_partition_exists": target.is_file(),
        "stop_conditions": stored["stop"],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("freeze", help="freeze R617 preregistration")
    subparsers.add_parser("run", help="build quote daily K and append revision 3")
    subparsers.add_parser("preflight", help="verify frozen R617 research, ledger and artifacts")
    args = parser.parse_args(argv)
    if args.command == "freeze":
        output = {
            "preregistration": freeze_preregistration().relative_to(ROOT).as_posix()
        }
        output.update(verify_preregistration())
    elif args.command == "run":
        output = run_revision3()
    else:
        output = preflight()
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
