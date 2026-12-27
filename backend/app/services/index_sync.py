"""指数 / ETF 数据同步服务。

标的列表优先用免费的 exchanges.get_instruments(type=index/etf) 拉取
(None/Free 档均可用,无需 quote.pool 权限);付费档可额外用
quotes.get_by_universes 作为补充来源。日K统一走 klines.batch。
"""
from __future__ import annotations

import gc
import hashlib
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

import polars as pl

from app.data_providers.capability_set import Cap, CapabilitySet, has_native_capability
from app.data_providers.rate_limits import chunked, min_batch, resolve_limit, sleep_between_batches
from app.indicators.pipeline import compute_enriched
from app.market_time import CN_TZ, cn_now
from app.parquet import date_partition_dirs, parquet_glob, partition_files, scan_daily_parquet
from app.repository import KlineRepository
from app.services import etf_adjustment, kline_sync, preferences
from app.services.instrument_sync import missing_instrument_markets
from app.tickflow.client import get_client

logger = logging.getLogger(__name__)

# exchanges.get_instruments 查询的交易所(沪深京)
_EXCHANGES = ["SH", "SZ", "BJ"]


def _instrument_rows(items, asset: str, *, market: str | None = None, supplement: bool = False) -> pl.DataFrame:
    """主表逐行校验，补充行情中的无效记录仅跳过。"""
    names: dict[str, str] = {}
    for item in items:
        row = item if isinstance(item, dict) else {}
        symbol = row.get("symbol", row.get("ts_code"))
        if (
            not isinstance(symbol, str) or not symbol.strip() or symbol.strip() != symbol
            or (market and (not symbol.endswith(f".{market}") or not symbol[:-3].isalnum()))
        ):
            if supplement:
                continue
            logger.warning("%s %s 维表代码缺失或市场不符，保留上次列表", market or "插件", asset)
            return pl.DataFrame()
        ext = row.get("ext")
        nested = ext.get("name") if isinstance(ext, dict) else None
        for name in (nested, row.get("name")):
            if isinstance(name, str) and name.strip() and name.strip() != symbol:
                names[symbol] = name.strip()
                break
        names.setdefault(symbol, symbol)
    if not names:
        return pl.DataFrame()
    return pl.DataFrame({"symbol": list(names), "name": list(names.values())}).with_columns(
        pl.col("symbol").str.split(".").list.first().alias("code"), pl.lit(asset).alias("asset_type"),
    ).sort("symbol")


def _quotes_to_index_instruments(resp) -> pl.DataFrame:
    """规范化 TickFlow 补充行情，兼容代码在索引、ts_code 或 symbol 中的响应。"""
    if isinstance(resp, pl.DataFrame):
        rows = resp.iter_rows(named=True)
    elif hasattr(resp, "columns"):
        if not {"symbol", "ts_code"}.intersection(resp.columns):
            resp = resp.reset_index()
        rows = resp.to_dict(orient="records")
    else:
        rows = resp or []
    return _instrument_rows(rows, "index", supplement=True)


def _fetch_instruments_by_type(
    instrument_type: str, asset_type_label: str, *, repo: KlineRepository | None = None,
) -> pl.DataFrame:
    frame = _fetch_instrument_snapshot(instrument_type, asset_type_label)
    if repo is not None and not frame.is_empty():
        previous = repo.get_index_symbol_set() if instrument_type == "index" else repo.get_etf_symbol_set()
        lost = missing_instrument_markets(previous, frame["symbol"])
        if lost:
            logger.warning("%s 维表缺少已有市场 %s，保留上次列表", instrument_type, lost)
            return pl.DataFrame()
    return frame


def _fetch_instrument_snapshot(instrument_type: str, asset_type_label: str) -> pl.DataFrame:
    """优先用日 K 提供者的标的表，缺少对应能力时按交易所拉取。"""
    from app.data_providers import custom as custom_sources

    provider_name = preferences.get_daily_data_provider()
    if provider_name != "tickflow" and custom_sources.provider_has_dataset(provider_name, "daily"):
        try:
            provider = custom_sources.get_provider(provider_name)
            supports_asset_type = getattr(provider, "supports_asset_type", None)
            if (
                callable(supports_asset_type)
                and supports_asset_type("daily", instrument_type)
                and callable(getattr(provider, "get_instruments", None))
            ):
                items = provider.get_instruments(instrument_type)
                if isinstance(items, pl.DataFrame):
                    return _instrument_rows(items.iter_rows(named=True), asset_type_label)
                return _instrument_rows(items or [], asset_type_label)
        except Exception as e:
            logger.warning(
                "provider %s get_instruments(%s) failed, falling back to TickFlow: %s",
                provider_name, instrument_type, e,
            )

    tf = get_client()
    parts: list[pl.DataFrame] = []
    for ex in _EXCHANGES:
        try:
            items = tf.exchanges.get_instruments(ex, instrument_type=instrument_type)
            frame = _instrument_rows(items or [], asset_type_label, market=ex)
        except Exception as e:
            logger.warning("get_instruments(%s, type=%s) failed: %s", ex, instrument_type, e)
            frame = pl.DataFrame()
        if frame.is_empty():
            # 部分源没有北交所指数或 ETF，稍后与本地已有市场统一比对。
            if ex == "BJ":
                continue
            logger.warning("%s %s 维表缺失，保留上次列表", ex, instrument_type)
            return pl.DataFrame()
        parts.append(frame)
    return pl.concat(parts).sort("symbol") if parts else pl.DataFrame()


def sync_index_instruments(
    repo: KlineRepository,
    pull_index: bool = True,
    pull_etf: bool = True,
) -> int:
    """同步指数 / ETF 标的维表,返回标的总数。

    新版物理分开保存: 指数写 instruments_index, ETF 写 instruments_etf。
    读取层仍兼容旧版 instruments_index 中 asset_type='etf' 的历史数据。
    """
    index_parts: list[pl.DataFrame] = []

    # 1) 免费通道:按开关分别拉 index / etf
    if pull_index:
        index_df = _fetch_instruments_by_type("index", "index", repo=repo)
        if not index_df.is_empty():
            index_parts.append(index_df)
    etf_df = _fetch_instruments_by_type("etf", "etf", repo=repo) if pull_etf else pl.DataFrame()

    # 补充源可能只覆盖部分指数，不能单独替代拉取失败的全量列表。
    if index_parts:
        supplement_client = None
        try:
            from app.tickflow import policy
            capset = policy.detect_capabilities(force=False)
            if capset is not None and capset.has(Cap.QUOTE_POOL):
                supplement_client = get_client()
        except Exception as exc:  # noqa: BLE001
            logger.debug("CN_Index supplement unavailable: %s", exc)
        if supplement_client is not None:
            for kwargs in (
                {"universes": ["CN_Index"]},
                {"universes": ["CN_Index"], "as_dataframe": False},
            ):
                try:
                    resp = supplement_client.quotes.get_by_universes(**kwargs)
                    if resp is not None and len(resp) > 0:
                        sup = _quotes_to_index_instruments(resp)
                        if not sup.is_empty():
                            index_parts.append(sup)
                        break
                except Exception as e:  # noqa: BLE001
                    logger.debug("CN_Index universe supplement failed: %s", e)

    total = 0
    if index_parts:
        index_inst = (
            pl.concat(index_parts, how="diagonal_relaxed")
            .sort(pl.col("name") == pl.col("symbol"), maintain_order=True)
            .unique(subset=["symbol"], keep="first").sort("symbol")
        )
        if not index_inst.is_empty():
            repo.save_index_instruments(index_inst)
            total += index_inst.height
    if not etf_df.is_empty():
        repo.save_etf_instruments(etf_df)
        total += etf_df.height

    if total == 0:
        logger.warning("指数/ETF 标的列表为空(pull_index=%s, pull_etf=%s)", pull_index, pull_etf)
        return 0
    repo.refresh_index_views()
    logger.info("指数/ETF 标的同步完成: %d 只", total)
    return total


def sync_etf_instruments(repo: KlineRepository) -> int:
    """单独同步 ETF 标的维表(返回 ETF 数量)。"""
    etf_df = _fetch_instruments_by_type("etf", "etf", repo=repo)
    if etf_df.is_empty():
        return 0
    repo.save_etf_instruments(etf_df)
    repo.refresh_index_views(etf_only=True)
    return etf_df.height


def _iter_custom_daily_frames(provider, symbols, asset_type, start_time, end_time, on_chunk_done):
    """自定义源日K帧迭代器: iter_daily 流式优先, 仅实现 get_daily 的源包装为单帧。

    asset_type 按内部契约传 "index"/"etf"; 只服务股票的源 (fuyao/amber
    对 asset_type≠stock 一律空手而归) 由此自然表达「不支持」, 由调用方回退。"""
    yield from kline_sync.iter_custom_daily_frames(
        provider, symbols, asset_type=asset_type, start_time=start_time,
        end_time=end_time, on_chunk_done=on_chunk_done,
    )


# 和盘后首次同步窗口一致。手动指定起点时只核对用户选择的区间。
_GAP_LOOKBACK = timedelta(days=365)


@contextmanager
def _daily_staging(root: Path, asset: str) -> Iterator[tuple[list[Path], Callable[[pl.DataFrame], int]]]:
    """分批暂存到磁盘，整轮取数成功后再发布。"""
    with TemporaryDirectory(dir=root, prefix=f".{asset}_daily_") as tmp:
        paths: list[Path] = []

        def stage(frame: pl.DataFrame) -> int:
            path = Path(tmp) / f"{len(paths)}.parquet"
            frame.write_parquet(path)
            paths.append(path)
            return frame.height

        yield paths, stage


def _daily_gaps(
    folder: Path, symbols: list[str], start: date, end: date,
) -> dict[date, set[str]]:
    """只读代码列。以同资产确实有行情的日期核对，上市前和全市场休市日不推断缺口。"""
    universe = set(symbols)
    seen: set[str] = set()
    gaps: dict[date, set[str]] = {}
    if start > end:
        return gaps
    # 起点前最后一份已发布行情可证明标的此前已存在。
    parts = date_partition_dirs(folder, end=end)
    before = [p for p in parts if p.name[5:] < start.isoformat()]
    for part in parts[max(0, len(before) - 1):]:
        day = date.fromisoformat(part.name[5:])
        # 旧分片中已有的标的也属于正式行情，不能被当作缺口覆盖。
        present: set[str] = set()
        for path in partition_files(part):
            present.update(universe.intersection(pl.read_parquet(path, columns=["symbol"], glob=False)["symbol"]))
        missing = seen - present
        if missing and day >= start:
            gaps[day] = missing
        seen.update(present)
    return gaps


def _report_daily_coverage(coverage: dict | None, symbols: list[str], received: set[str]) -> None:
    if coverage is None:
        return
    requested = set(symbols)
    missing = requested - received
    coverage.pop("missing_symbol_days", None)
    coverage.pop("earliest_gap", None)
    coverage.update(
        requested=len(requested), received=len(received), missing=len(missing),
        missing_examples=sorted(missing)[:10],
        status=("partial" if missing else "full") if received else "empty",
    )


def _report_daily_gaps(coverage: dict | None, gaps: dict[date, set[str]]) -> None:
    if coverage is None or not gaps:
        return
    coverage["status"] = "partial"
    coverage["missing_symbol_days"] = sum(map(len, gaps.values()))
    coverage["earliest_gap"] = min(gaps).isoformat()


def _retry_daily_gaps(
    gaps: dict[date, set[str]], *,
    fetch: Callable[[list[str], datetime, datetime], Iterator[pl.DataFrame]],
    stage: Callable[[pl.DataFrame], int],
) -> int:
    """补拉已确认日期上缺少的键。上游即使返回整个窗口也不覆盖其余历史。"""
    keys = pl.DataFrame(
        [(symbol, day) for day, missing in gaps.items() for symbol in sorted(missing)],
        schema={"symbol": pl.String, "date": pl.Date}, orient="row",
    )
    start = datetime.combine(min(gaps), datetime.min.time(), CN_TZ)
    end = datetime.combine(max(gaps), datetime.max.time(), CN_TZ)
    received = 0
    for frame in fetch(sorted(set(keys["symbol"])), start, end):
        if frame is None or frame.is_empty():
            continue
        frame = frame.with_columns(pl.col("date").cast(pl.Date)).join(keys, on=["symbol", "date"], how="semi")
        if frame.is_empty():
            continue
        from app.services import data_integrity

        if not data_integrity.invalid_daily_rows(frame).is_empty():
            raise kline_sync.ProviderRequestError("补拉日 K 校验失败，请检查数据源")
        received += stage(frame)
    return received


def _sync_custom_daily(
    symbols: list[str],
    *,
    asset_type: str,
    asset_label: str,
    start_time: datetime,
    end_time: datetime,
    on_chunk_done: Callable[[int, int], None] | None,
    persist_frame: Callable[[pl.DataFrame], int],
    folder: Path,
    retry_gaps: bool,
    coverage: dict | None = None,
) -> int:
    """日K源为自定义 provider 时接管指数日K同步 (#502)。

    与个股 sync_and_persist_daily_batch 同一路由语义, 路由判定在 TickFlow 能力
    检查之前 —— 纯自定义源部署 (未配置 TickFlow) 也能同步指数/ETF。

    返回 -1 表示「本次不由自定义源接管」, 调用方继续 TickFlow 原路径:
    - 日K源是 tickflow, 或该源未声明 daily 数据集;
    - 声明了 daily 但该资产类型没有返回数据时，告警后回退。

    persist_frame 暂存原始日 K，取得所有批次后才发布。
    """
    provider_name = preferences.get_daily_data_provider()
    if provider_name == "tickflow":
        return -1
    from app.data_providers import custom as custom_sources
    if not custom_sources.provider_has_dataset(provider_name, "daily"):
        return -1

    provider = custom_sources.get_provider(provider_name)
    total_rows = 0
    received: set[str] = set()
    for raw in _iter_custom_daily_frames(
        provider, symbols, asset_type, start_time, end_time, on_chunk_done,
    ):
        if raw is None or raw.is_empty():
            continue
        if not raw["symbol"].is_in(symbols).all():
            raise kline_sync.ProviderRequestError(f"日K源返回了未请求的{asset_label}标的")
        received.update(raw["symbol"].unique().to_list())
        total_rows += persist_frame(raw)
        logger.info("%s daily synced (custom %s): +%d rows", asset_label, provider_name, raw.height)
        del raw
        gc.collect()
    missing = set(symbols) - received
    _report_daily_coverage(coverage, symbols, received)
    if total_rows > 0:
        if retry_gaps:
            gaps = _daily_gaps(
                folder, symbols, end_time.date() - _GAP_LOOKBACK, start_time.date() - timedelta(days=1),
            )
            if gaps:
                total_rows += _retry_daily_gaps(
                    gaps, stage=persist_frame,
                    fetch=lambda codes, start, end: _iter_custom_daily_frames(
                        provider, codes, asset_type, start, end, on_chunk_done,
                    ),
                )
        if missing:
            logger.warning("自定义%s日K仅返回 %d/%d 只", asset_label, len(received), len(set(symbols)))
        return total_rows
    # 已声明资产参数的 HTTP 源收到空响应，不能当成未支持该资产而静默换源。
    dataset = getattr(getattr(provider, "config", None), "datasets", {}).get("daily")
    if getattr(dataset, "asset_type_param", None):
        raise kline_sync.ProviderRequestError(f"自定义{asset_label}日K未返回数据，请核对资产参数和日期范围")
    logger.warning(
        "自定义源 %s 未返回%s日K数据 (源仅服务股票时属预期), 本轮回退 TickFlow",
        provider_name, asset_label,
    )
    return -1


def _stage_native_index_daily(
    symbols: list[str], capset: CapabilitySet, *, start_time: datetime, end_time: datetime,
    count: int | None, on_chunk_done: Callable[[int, int], None] | None,
    folder: Path, retry_gaps: bool, stage: Callable[[pl.DataFrame], int],
) -> tuple[int, set[str]]:
    """先取本轮行情，再补实时分区曾经漏掉的指数，所有批次成功后才发布。"""
    from app.services import data_integrity

    limit = resolve_limit(capset, Cap.KLINE_DAILY_BATCH)
    batch_size = min_batch(preferences.get_index_daily_batch_size(), limit)
    batch_number = 0

    def fetch(
        codes: list[str], start: datetime, end: datetime, *, repair: dict[date, set[str]] | None = None,
    ) -> Iterator[pl.DataFrame]:
        nonlocal batch_number
        if repair:
            # 按首次缺失日聚集，少数旧缺口不应扩大整轮请求的日期范围。
            codes = list(dict.fromkeys(s for day in sorted(repair) for s in sorted(repair[day])))
        chunks = chunked(codes, batch_size)
        for i, chunk in enumerate(chunks, 1):
            if repair:
                dates = [day for day, missing in repair.items() if not missing.isdisjoint(chunk)]
                start = datetime.combine(min(dates), datetime.min.time(), CN_TZ)
                end = datetime.combine(max(dates), datetime.max.time(), CN_TZ)
            sleep_between_batches(batch_number, limit.rpm)
            batch_number += 1
            failures: list[str] = []
            raw = kline_sync.sync_daily_batch(
                chunk, count=count, batch_size=None, start_time=start, end_time=end,
                asset_type="index", provider_name="tickflow", failed_out=failures,
            )
            if failures:
                raise kline_sync.ProviderRequestError(f"指数日K获取失败，涉及 {len(failures)} 只标的")
            if not raw.is_empty():
                if not set(data_integrity.DAILY_REQUIRED).issubset(raw.columns):
                    raise kline_sync.ProviderRequestError("指数日K字段不完整")
                if repair:
                    raw = raw.filter(pl.col("symbol").is_in(chunk))
                elif (
                    not data_integrity.invalid_daily_rows(raw).is_empty()
                    or not raw["symbol"].is_in(chunk).all()
                    or not raw["date"].is_between(start.date(), end.date()).all()
                ):
                    raise kline_sync.ProviderRequestError("指数日K校验失败，请核对标的、日期和行情数据")
                yield raw
            if on_chunk_done:
                on_chunk_done(i, len(chunks))

    received: set[str] = set()
    rows = 0
    for raw in fetch(symbols, start_time, end_time):
        received.update(raw["symbol"].unique())
        rows += stage(raw)
    if retry_gaps:
        # 本轮即使空返回，前几天的指数日线也可能已经可用。
        gaps = _daily_gaps(folder, symbols, end_time.date() - _GAP_LOOKBACK, start_time.date() - timedelta(days=1))
        if gaps:
            rows += _retry_daily_gaps(gaps, fetch=partial(fetch, repair=gaps), stage=stage)
    return rows, received


def sync_and_persist_index_daily(
    repo: KlineRepository,
    capset: CapabilitySet,
    count: int | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    symbols_override: list[str] | None = None,
    on_chunk_done: Callable[[int, int], None] | None = None,
    coverage: dict | None = None,
    retry_gaps: bool = False,
) -> int:
    """同步指数日K到独立 parquet,并计算 enriched。

    symbols_override 非空时,只拉这些代码(跳过 instruments 表),用于自定义范围。
    否则取指数表全量，过滤旧版混存的 ETF。
    on_chunk_done(current, total) 每个批次完成后回调。
    """

    if symbols_override:
        symbols = sorted(set(s for s in symbols_override if s))
        if not symbols:
            return 0
    else:
        instruments = repo.get_index_instruments()
        if instruments.is_empty():
            sync_index_instruments(repo, pull_index=True, pull_etf=False)
            instruments = repo.get_index_instruments()
        if not instruments.is_empty() and "asset_type" in instruments.columns:
            instruments = instruments.filter(pl.col("asset_type") != "etf")
        if instruments.is_empty() or "symbol" not in instruments.columns:
            return 0
        symbols = sorted(set(instruments["symbol"].to_list()))

    end_time = end_date or cn_now()
    start_time = start_date or (end_time - timedelta(days=365))

    folder = repo.store.data_dir / "kline_index_daily"
    with _daily_staging(repo.store.data_dir, "index") as (paths, stage):
        custom_rows = _sync_custom_daily(
            symbols, asset_type="index", asset_label="指数", start_time=start_time, end_time=end_time,
            on_chunk_done=on_chunk_done, persist_frame=stage, coverage=coverage, folder=folder,
            retry_gaps=retry_gaps,
        )
        total_rows = custom_rows
        empty_native = False
        if custom_rows < 0:
            if not has_native_capability(capset, Cap.KLINE_DAILY_BATCH):
                kline_sync._log_cap_unavailable("daily", "指数日K同步")
                return 0
            total_rows, received = _stage_native_index_daily(
                symbols, capset, start_time=start_time, end_time=end_time, count=count,
                on_chunk_done=on_chunk_done, folder=folder, retry_gaps=retry_gaps, stage=stage,
            )
            if retry_gaps:
                empty_native = not received
                _report_daily_coverage(coverage, symbols, received)
        try:
            for path in paths:
                raw = pl.read_parquet(path, glob=False)
                enriched = compute_enriched(raw, factors=None, instruments=None)
                repo.append_index_daily(raw)
                repo.append_index_enriched(enriched)
        finally:
            repo.refresh_index_views()
        if retry_gaps or (custom_rows >= 0 and coverage is not None):
            since = end_time.date() - _GAP_LOOKBACK if retry_gaps else start_time.date()
            remaining = _daily_gaps(folder, symbols, since, end_time.date())
            _report_daily_gaps(coverage, remaining)
            if empty_native:
                # 空响应可能是休市。只有已有行情证明当日缺少曾发布过的指数时才报错。
                incomplete = [day for day in remaining if day >= start_time.date()]
                if incomplete:
                    raise kline_sync.ProviderRequestError(f"指数日K未返回数据，{min(incomplete)} 起仍有缺口")
        return total_rows


def _load_etf_factors(repo: KlineRepository) -> pl.DataFrame:
    return etf_adjustment.load_factors(repo.store.data_dir)


def etf_adj_factor_window_start(
    adj_path: Path, history_start: datetime, *, scope: str = "",
) -> datetime:
    """事件日期稀疏，不能由首末事件推断查询范围。旧文件按本地日K补查一次。"""
    if not adj_path.exists():
        return history_start
    meta = pl.read_parquet_metadata(adj_path)
    if meta.get("etf_scope") != scope:
        return history_start
    try:
        first = date.fromisoformat(meta["etf_from"])
        last = date.fromisoformat(meta["etf_through"])
    except (KeyError, ValueError):
        return history_start
    if not first <= history_start.date() <= last:
        return history_start
    # 保留与个股相同的 15 天重叠区间，容纳延迟发布的事件。
    overlap = max(history_start.date(), last - timedelta(days=15))
    return datetime.combine(overlap, datetime.min.time(), history_start.tzinfo)


def _load_local_etf_daily(repo: KlineRepository, symbols: list[str]) -> pl.DataFrame:
    """读本批 symbol 的完整本地 ETF 日K, 供前复权改写历史价。"""
    daily_dir = repo.store.data_dir / "kline_etf_daily"
    if not daily_dir.exists() or not any(daily_dir.glob("date=*")):
        return pl.DataFrame()
    return (
        scan_daily_parquet(parquet_glob(daily_dir))
        .filter(pl.col("symbol").is_in(symbols))
        .collect()
    )


def sync_etf_adj_factor(
    symbols: list[str],
    repo: KlineRepository,
    capset: CapabilitySet,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    on_chunk_done=None,
) -> tuple[int, list[str]]:
    """日K与本地历史共同决定因子范围；单独同步不传起点，重查完整本地历史。"""
    root = repo.store.data_dir
    end_time = end_time or cn_now()
    earliest = start_time.date() if start_time else end_time.date()
    tables = ["kline_etf_daily", "kline_etf_enriched"]
    if start_time is None:
        # 手动核对与升级补查也覆盖尚未从指数目录分出的 ETF。
        tables.extend(("kline_index_daily", "kline_index_enriched"))
    for table in tables:
        for part in (root / table).glob("date=*"):
            try:
                day = date.fromisoformat(part.name[5:])
            except ValueError:
                continue
            if day < earliest and part.is_dir():
                earliest = day
    # 范围与因子同文件原子发布。切换数据源或标的池后不能沿用旧范围。
    provider = preferences.get_adj_factor_provider()
    scope = hashlib.sha256("\n".join([
        "v2", provider, str(capset.has_native(Cap.ADJ_FACTOR)), *sorted(symbols),
    ]).encode()).hexdigest()
    history_start = datetime.combine(earliest, datetime.min.time(), CN_TZ)
    start = history_start
    path = root / "adj_factor_etf" / "all.parquet"
    last_full = date.min
    if start_time and path.exists():
        meta = pl.read_parquet_metadata(path)
        with suppress(KeyError, ValueError):
            last_full = date.fromisoformat(meta["etf_full"])
        # 稀疏结果无法区分“没有事件”和“源漏报”。定期从头核对，不让 15 天增量窗口永久遮住旧事件。
        if timedelta(0) <= end_time.date() - last_full < timedelta(days=7):
            window = etf_adj_factor_window_start(path, history_start, scope=scope)
            start = min(window, datetime.combine(start_time.date(), datetime.min.time(), CN_TZ))
    added, changed = kline_sync.sync_adj_factor(
        symbols,
        repo,
        capset,
        start_time=start,
        end_time=end_time,
        on_chunk_done=on_chunk_done,
        asset_type="etf",
        metadata={
            "etf_scope": scope,
            "etf_from": earliest.isoformat(),
            "etf_through": end_time.date().isoformat(),
            "etf_full": (end_time.date() if start == history_start else last_full).isoformat(),
        },
    )
    local_added, local_changed = etf_adjustment.supplement_local(repo, symbols, end_time.date())
    return added + local_added, sorted(set(changed).union(local_changed))


def _publish_etf_history(
    repo: KlineRepository, symbols: list[str], factors: pl.DataFrame, raw: pl.DataFrame | None = None,
) -> None:
    # 前复权会改写事件发生前的全部历史，不能只算本次日K窗口。
    hist = _load_local_etf_daily(repo, symbols)
    if hist.is_empty():
        if raw is None:
            return
        hist = raw
    if not factors.is_empty():
        factors = factors.filter(pl.col("symbol").is_in(symbols))
    # ETF 不套用个股涨跌停、连板和股本规则。
    enriched = compute_enriched(hist, factors=factors, instruments=None)
    repo.append_etf_enriched(etf_adjustment.retain_adjusted_prices(repo.store.data_dir, enriched, factors))


def recompute_etf_history(
    repo: KlineRepository, symbols: list[str], on_chunk_done: Callable[[int, int], None] | None = None,
) -> None:
    """仅因子变化、没有新行情时，用本地原始日K分批重算。"""
    etf_adjustment.reconcile(repo, symbols, on_chunk_done)


def sync_and_persist_etf_daily(
    repo: KlineRepository,
    capset: CapabilitySet,
    count: int | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    symbols_override: list[str] | None = None,
    on_chunk_done: Callable[[int, int], None] | None = None,
    affected_symbols: list[str] | None = None,
    coverage: dict | None = None,
    retry_gaps: bool = False,
) -> int:
    """同步 ETF 日K到独立 kline_etf_* parquet,并计算 ETF enriched。
    on_chunk_done(current, total) 每个批次完成后回调。
    """

    if symbols_override:
        symbols = sorted(set(s for s in symbols_override if s))
    else:
        instruments = repo.get_etf_instruments()
        if instruments.is_empty():
            sync_etf_instruments(repo)
            instruments = repo.get_etf_instruments()
        if instruments.is_empty() or "symbol" not in instruments.columns:
            return 0
        symbols = sorted(set(instruments["symbol"].to_list()))
    if not symbols:
        return 0

    end_time = end_date or cn_now()
    start_time = start_date or (end_time - timedelta(days=365))

    factors = _load_etf_factors(repo)
    pending = set(affected_symbols or ()).intersection(symbols)
    prices_changed = bool(pending)

    # 按所有批次中最新的日期做下次增量起点。先暂存整轮，避免部分成功后漏补失败批次。
    folder = repo.store.data_dir / "kline_etf_daily"

    def fetch(stage: Callable[[pl.DataFrame], int]) -> int:
        rows = _sync_custom_daily(
            symbols, asset_type="etf", asset_label="ETF", start_time=start_time, end_time=end_time,
            on_chunk_done=on_chunk_done, persist_frame=stage, coverage=coverage, folder=folder,
            retry_gaps=retry_gaps,
        )
        if rows >= 0:
            return rows
        if not capset.has(Cap.KLINE_DAILY_BATCH):
            kline_sync._log_cap_unavailable("daily", "ETF 日K同步")
            return 0

        limit = resolve_limit(capset, Cap.KLINE_DAILY_BATCH)
        chunks = chunked(symbols, min_batch(preferences.get_index_daily_batch_size(), limit))
        total = 0
        for i, chunk in enumerate(chunks):
            sleep_between_batches(i, limit.rpm)
            failures: list[str] = []
            raw = kline_sync.sync_daily_batch(
                chunk, count=count, batch_size=None, start_time=start_time, end_time=end_time,
                asset_type="etf", failed_out=failures,
            )
            if failures:
                raise kline_sync.ProviderRequestError(f"ETF 日K获取失败，涉及 {len(failures)} 只标的")
            if not raw.is_empty():
                total += stage(raw)
            if on_chunk_done:
                on_chunk_done(i + 1, len(chunks))
        return total

    with _daily_staging(repo.store.data_dir, "etf") as (paths, stage):
        try:
            rows = fetch(stage)
            # 上次可能在因子发布后、日K重算前退出。即使今天停牌，也需核对价格。
            pending.update(symbols)
            for i, path in enumerate(paths, 1):
                raw = pl.read_parquet(path, glob=False)
                frame_symbols = raw["symbol"].unique().to_list()
                repo.append_etf_daily(raw)
                # 本批可能刚补到分红登记日的原始收盘价。
                _, local_changed = etf_adjustment.supplement_local(repo, frame_symbols, end_time.date(), raw)
                if local_changed:
                    prices_changed = True
                    factors = _load_etf_factors(repo)
                _publish_etf_history(repo, frame_symbols, factors, raw)
                pending.difference_update(frame_symbols)
                if on_chunk_done:
                    on_chunk_done(i, len(paths))
        finally:
            # 因子先于日K拉取，失败、停牌或缺行情时也要重算已变更标的，避免下次增量漏掉。
            if pending:
                recompute_etf_history(repo, sorted(pending), on_chunk_done)
            if prices_changed:
                repo.invalidate_enriched_asset("etf")
            repo.refresh_index_views()
        if coverage and coverage.get("received"):
            since = end_time.date() - _GAP_LOOKBACK if retry_gaps else start_time.date()
            _report_daily_gaps(coverage, _daily_gaps(folder, symbols, since, end_time.date()))
        return rows
