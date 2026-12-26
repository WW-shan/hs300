"""日 K 同步服务(§7.7 Step 1)。

调度器在 capability 允许下,把符号集合的日 K 批量同步到本地 Parquet。
策略:
  - 日 K 仅使用 `kline.daily.batch`
  - 除权因子仅使用 `adj_factor`
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta
from datetime import time as clock_time
from pathlib import Path
from typing import NamedTuple

import polars as pl

from app import watchdog
from app.data_providers.base import AssetType, ProviderRequestError
from app.data_providers.capability_set import Cap, CapabilitySet, has_native_capability
from app.data_providers.minute_normalizer import (
    CANONICAL_MINUTE_COLS as CANONICAL_MINUTE_COLS,
)
from app.data_providers.minute_normalizer import (
    _compact_klines_to_df,
    _datetime_to_ms,
    _enforce_minute_beijing_wallclock,
    _normalize_minute,
    _timestamp_to_beijing_datetime,
)
from app.data_providers.minute_stream import iter_minute_frames
from app.data_providers.rate_limits import chunked, resolve_limit, sleep_between_batches
from app.factor_research.locking import FileLock, atomic_write_text
from app.indicators.pipeline import filter_halt_days
from app.market_time import CN_TZ, cn_now, cn_today
from app.parquet import parquet_glob
from app.repository import KlineRepository, replace_with_retry
from app.repository.minute_mixin import MINUTE_KEYS, merge_minute_rows
from app.repository.store import data_write_guard, reset_revision
from app.services import minute_adjust, preferences
from app.services.minute_coverage import MinuteAudit
from app.services.shared_work import SharedWork, WorkBusyError
from app.tickflow.client import get_client
from app.tickflow.request_guard import (
    SDKCallTimeoutError as SDKCallTimeoutError,
)
from app.tickflow.request_guard import (
    _sdk_call_with_deadline,
)

logger = logging.getLogger(__name__)

_single_minute_work = SharedWork("minute.single", max_pending=128, max_entries=512,
                               max_bytes=16 * 1024 * 1024, size_of=lambda frame: frame.estimated_size())


def _log_cap_unavailable(cap_id: str, action: str) -> None:
    """门禁未通过时记一条带生效源的日志。

    原实现是静默 return —— 切换数据源后「什么都没发生」且无迹可循。
    带源标签后可一眼看出是路由到不可用源, 还是 TickFlow 档位不足。
    """
    try:
        from app.data_providers.capabilities import capability_gate
        _, label = capability_gate(cap_id)
    except Exception:  # noqa: BLE001 — 仅日志, 失败不应影响主流程
        label = cap_id
    logger.info("%s 跳过: %s 不可用", action, label)

def _atomic_write_parquet(df: pl.DataFrame, out, *, metadata: dict[str, str] | None = None) -> None:
    """先写临时文件再原子替换, 避免进程中断留下损坏的 parquet。

    与 repository._atomic_write_parquet 同语义。adj_factor 的 all.parquet 是全市场
    单文件、每次「读→concat→原地写」, 直接 write_parquet(out) 在进程被 kill
    (dev.sh 清端口用 kill -9)、reap 超时或断电时会留下半截文件, 之后复权视图
    scan_parquet 整条链路报错、enriched 全市场重算不出。临时文件后缀 .tmp 不匹配
    *.parquet glob, 不会被扫描误读。Windows 下目标正被并发读取时由
    replace_with_retry 短退避穿过。
    """
    # 唯一后缀: 两个写入者共用固定名 tmp 并发写同一文件会交错损坏 (被 rename
    # 定版后分区报废)。崩溃残留的孤儿 tmp 不匹配 *.parquet glob, 读侧无影响。
    tmp = out.with_name(f"{out.name}.{uuid.uuid4().hex[:8]}.tmp")
    df.write_parquet(tmp, metadata=metadata)
    replace_with_retry(tmp, out)


# 标准列(无论 SDK 返回什么形状,我们把它规范成这套)
CANONICAL_DAILY_COLS = [
    "symbol", "date", "open", "high", "low", "close", "volume", "amount",
]


def _normalize_daily(df_in, default_symbol: str | None = None) -> pl.DataFrame:
    """把 SDK 返回的 pandas/任意 DataFrame 规范成 canonical 列。"""
    if df_in is None or len(df_in) == 0:
        return pl.DataFrame()

    if not isinstance(df_in, pl.DataFrame):
        df = pl.from_pandas(df_in.reset_index() if hasattr(df_in, "reset_index") else df_in)
    else:
        df = df_in

    # 兼容字段名差异
    rename_map = {
        "ts_code": "symbol",
        "trade_date": "date",
        "vol": "volume",
        "amt": "amount",
        "datetime": "date",
    }
    df = df.rename({k: v for k, v in rename_map.items() if k in df.columns})

    if "symbol" not in df.columns and default_symbol is not None:
        df = df.with_columns(pl.lit(default_symbol).alias("symbol"))

    # 类型规范
    if "date" in df.columns and df.schema["date"] != pl.Date:
        df = df.with_columns(pl.col("date").cast(pl.Date, strict=False))

    for col in ("open", "high", "low", "close"):
        if col in df.columns:
            df = df.with_columns(pl.col(col).cast(pl.Float64, strict=False))
    for col in ("volume", "amount"):
        if col in df.columns:
            df = df.with_columns(pl.col(col).cast(pl.Float64, strict=False))

    # 过滤停牌日 (open/high 为 0; close 可能被填充为前收盘价, 不能用全零判断)
    df = filter_halt_days(df)

    # 只保留 canonical 列
    keep = [c for c in CANONICAL_DAILY_COLS if c in df.columns]
    return df.select(keep)


def _instruments_symbol_index(data_dir) -> dict[str, list[str]] | None:
    """裸代码 → instruments 维表完整符号列表; 维表缺失/不可读返回 None。"""
    path = data_dir / "instruments" / "instruments.parquet"
    if not path.exists():
        return None
    try:
        symbols = pl.read_parquet(path, glob=False, columns=["symbol"])["symbol"].drop_nulls().to_list()
    except (OSError, pl.exceptions.PolarsError) as e:
        logger.warning("instruments 维表读取失败, 裸符号无法补全后缀: %s", e)
        return None
    index: dict[str, list[str]] = {}
    for s in symbols:
        code, _, _suffix = str(s).partition(".")
        if code:
            index.setdefault(code, []).append(str(s))
    return index


def _normalize_bare_symbols(
    symbols: list[str], data_dir,
) -> tuple[list[str], dict[str, str], list[str]]:
    """裸符号(无交易所后缀, 如 600000)按 instruments 维表补全为 600000.SH (#302)。

    返回 (规范化后的去重请求列表, {裸符号: 补全后符号}, 被跳过的裸符号)。
    上游对裸符号返回 200 空 payload, 本地静默写 0 行 — 补全失败时显式跳过并告警,
    不再带着已知无效的符号发请求。全部带后缀时不读维表, 行为与开销同旧版;
    带后缀符号原样透传, 由上游照常处理。
    """
    bare = [s for s in symbols if "." not in s]
    if not bare:
        return symbols, {}, []

    index = _instruments_symbol_index(data_dir)
    resolved: dict[str, str] = {}
    skipped: list[str] = []
    for s in bare:
        matches = (index or {}).get(s, [])
        if len(matches) == 1:
            resolved[s] = matches[0]
        else:
            skipped.append(s)

    if index is None:
        logger.warning(
            "日K同步: instruments 维表不可用, %d 个裸符号(无交易所后缀)将被跳过 — "
            "请先同步标的维表, 或改用带后缀符号 (如 600000.SH)", len(skipped))
    elif skipped:
        logger.warning(
            "日K同步: %d 个裸符号在维表中无唯一匹配(不支持或非股票), 已跳过: %s",
            len(skipped), skipped[:20])
    if resolved:
        logger.info("日K同步: 已按维表补全 %d 个裸符号后缀 (样例: %s)",
                    len(resolved), list(resolved.items())[:5])

    out: list[str] = []
    seen: set[str] = set()
    skipped_set = set(skipped)
    for s in symbols:
        if s in skipped_set:
            continue  # 无法补全的裸符号不发请求 (上游必然 200 空 payload)
        full = resolved.get(s, s)
        if full not in seen:
            seen.add(full)
            out.append(full)
    return out, resolved, skipped


def resolve_stock_universe(
    data_root: Path, watchlist: Iterable[str], *, repo: KlineRepository | None = None, include_etf: bool = False,
) -> list[str]:
    """盘后与手动历史扩展共用股票范围。仅分钟同步允许同时加入自选 ETF。"""
    base = set(watchlist)
    if os.environ.get("HS300_PIPELINE_UNIVERSE_ONLY") == "1":
        from app.hs300.current import load_current_members

        # 官方名单不可用时中止，避免受限部署意外同步全市场。
        members = load_current_members(
            cache_path=data_root / "hs300" / "current_members.json", background_refresh=False,
        )
        base.update(members.symbols)
    else:
        path = data_root / "instruments" / "instruments.parquet"
        if path.exists():
            try:
                inst = pl.read_parquet(path, glob=False, columns=["symbol"])
                base.update(inst["symbol"].drop_nulls().to_list())
            except (OSError, pl.exceptions.PolarsError) as exc:
                logger.warning("instruments 维表读取失败, 标的池仅剩自选: %s", exc)
        else:
            logger.warning("instruments 维表缺失, 标的池仅剩自选 %d 只", len(base))
    if repo is not None:
        base.difference_update(repo.get_index_symbol_set())
        if not include_etf:
            base.difference_update(repo.get_etf_symbol_set())
    return sorted(base)


def _daily_failure_kwargs(provider, failed_out: list[str] | None) -> dict:
    """只有声明支持逐标的失败明细的插件才接收出参，旧插件签名保持不变。"""
    if failed_out is not None and getattr(provider, "supports_daily_failed_out", False) is True:
        return {"failed_out": failed_out}
    return {}


def sync_daily_batch(symbols: list[str],
                     count: int | None = None,
                     batch_size: int | None = None,
                     rpm: int | None = None,
                     start_time: datetime | None = None,
                     end_time: datetime | None = None,
                     on_chunk_done: Callable[[int, int], None] | None = None,
                     failed_out: list[str] | None = None,
                     asset_type: str = "stock",
                     provider_name: str | None = None) -> pl.DataFrame:
    """批量拉取多股日 K。

    优先使用 start_time / end_time 区间 + count=10000,确保覆盖完整时间段。
    仅传 count 时按条数回溯。

    failed_out: 可选出参。拉取失败的分块标的会追加进该 list, 供上层判定「部分失败」
                而非静默当成功(某分块断网 → 这些标的本轮未更新, 保持旧数据)。
    """
    selected_provider = preferences.get_daily_data_provider() if provider_name is None else provider_name
    if selected_provider != "tickflow":
        provider = _selected_custom_daily_provider(selected_provider, asset_type, explicit=provider_name is not None)
        if provider is not None:
            end = end_time or cn_now().replace(tzinfo=None)
            start = start_time or (end - timedelta(days=count or 365))
            frame = provider.get_daily(
                symbols, start_time=start, end_time=end, asset_type=asset_type,
                on_chunk_done=on_chunk_done, **_daily_failure_kwargs(provider, failed_out),
            )
            return _normalize_daily(frame) if not frame.is_empty() else pl.DataFrame()

    tf = get_client()
    out: list[pl.DataFrame] = []
    chunks = chunked(symbols, batch_size)
    failed_syms: list[str] = []

    for i, chunk in enumerate(chunks):
        sleep_between_batches(i, rpm)
        try:
            if start_time and end_time:
                raw = _sdk_call_with_deadline(lambda chunk=chunk: tf.klines.batch(
                    chunk, period="1d", adjust="none",
                    start_time=_datetime_to_ms(_as_beijing(start_time)),
                    end_time=_datetime_to_ms(_as_beijing(end_time)),
                    count=10000,
                    as_dataframe=False, show_progress=False,
                ))
            else:
                raw = _sdk_call_with_deadline(lambda chunk=chunk: tf.klines.batch(
                    chunk, period="1d", count=count or 250, adjust="none",
                    as_dataframe=False, show_progress=False))
        except SDKCallTimeoutError as e:
            logger.warning("batch fetch timed out for %d symbols (chunk %d/%d): %s",
                           len(chunk), i + 1, len(chunks), e)
            failed_syms.extend(chunk)
            if on_chunk_done:
                # 心跳: 分块失败也推进进度/取消检查点, 防持续超时的同步
                # 长时间无上报(reap 误判)且协作取消无边界可退出。
                on_chunk_done(i + 1, len(chunks))
            continue
        except Exception as e:  # noqa: BLE001
            logger.warning("batch fetch failed for %d symbols (chunk %d/%d): %s",
                           len(chunk), i + 1, len(chunks), e)
            failed_syms.extend(chunk)
            continue

        # False 直转: timestamp(UTC 毫秒) → 北京墙钟 datetime 列,
        # _normalize_daily 将 datetime 映射为 date — 与 SDK True 路径的
        # trade_date 字符串列同口径 (fromtimestamp(ts/1000, Asia/Shanghai))。
        seg = _compact_klines_to_df(raw)
        if not seg.is_empty():
            seg = seg.with_columns(_timestamp_to_beijing_datetime(pl.col("timestamp")).alias("datetime")).drop("timestamp")
            out.append(_normalize_daily(seg))

        if on_chunk_done:
            on_chunk_done(i + 1, len(chunks))

    # 部分失败可见化: 聚合一条 WARNING(而非只有逐块 debug/warning), 并回传出参。
    if failed_syms:
        logger.warning("日K批量同步部分失败: %d/%d 标的未获取, 本轮保持旧数据 (样例: %s)",
                       len(failed_syms), len(symbols), failed_syms[:10])
        if failed_out is not None:
            failed_out.extend(failed_syms)

    if not out:
        return pl.DataFrame()
    return pl.concat(out, how="diagonal_relaxed")


def iter_custom_daily_frames(provider, symbols, *, asset_type="stock", **kwargs):
    """复用流式/单帧插件契约; 旧股票插件可继续省略 asset_type 参数。"""
    if asset_type != "stock":
        kwargs["asset_type"] = asset_type
    stream = getattr(provider, "iter_daily", None)
    if callable(stream):
        yield from stream(symbols, **kwargs)
    else:
        failures: list[str] = []
        frame = provider.get_daily(symbols, **kwargs, **_daily_failure_kwargs(provider, failures))
        if failures:
            raise ProviderRequestError(f"日K获取失败，涉及 {len(failures)} 只标的")
        if not frame.is_empty():
            yield frame


class DailySourceUnavailableError(ProviderRequestError):
    """有效日K路由没有可用数据能力。"""


def daily_batch_available(capset: CapabilitySet) -> bool:
    """日K路由与盘后任务共用同一能力判定，含纯自定义源部署。"""
    if has_native_capability(capset, Cap.KLINE_DAILY_BATCH):
        return True
    from app.data_providers import custom

    provider = preferences.get_daily_data_provider()
    return provider != "tickflow" and custom.provider_has_dataset(provider, "daily")


def _selected_custom_daily_provider(name: str, asset_type: str = "stock", *, explicit: bool = True):
    from app.data_providers import custom

    if custom.provider_has_dataset(name, "daily"):
        provider = custom.get_provider(name)
        supports = getattr(provider, "supports_asset_type", None)
        if supports("daily", asset_type) if callable(supports) else asset_type == "stock":
            return provider
    if not explicit and asset_type != "stock":
        logger.warning("日K源 %s 不支持 %s，回退 TickFlow", name, asset_type)
        return None
    raise DailySourceUnavailableError(f"日K数据源 {name} 未提供日线数据 ({asset_type})，请检查数据源配置")


def iter_daily_frames(
    symbols: list[str], capset: CapabilitySet, *,
    start_time: datetime, end_time: datetime, asset_type: str = "stock", on_chunk_done=None,
    history: bool = False, provider_name: str | None = None,
):
    """只取标准日K帧, 不写正式数据、不计算指标; 调用方决定校验和发布边界。"""
    if asset_type not in {"stock", "etf", "index"}:
        raise ValueError("不支持的日K资产类型")
    explicit = provider_name is not None
    if provider_name is None:
        provider_name = preferences.get_daily_data_provider()
    logger.info("日K修补取数: provider=%s asset=%s symbols=%d start=%s end=%s",
                provider_name, asset_type, len(symbols), start_time.isoformat(), end_time.isoformat())
    provider = None
    if provider_name != "tickflow":
        provider = _selected_custom_daily_provider(provider_name, asset_type, explicit=explicit)
    if provider is not None:
        found = False
        for frame in iter_custom_daily_frames(
            provider, symbols, asset_type=asset_type,
            start_time=start_time, end_time=end_time, on_chunk_done=on_chunk_done,
        ):
            if not frame.is_empty():
                found = True
                yield frame
        # 指定历史范围可能完全早于上市，不应因空区间而换源。
        if found or history or explicit or asset_type == "stock":
            return
        logger.warning("日K源 %s 未返回 %s 数据, 修补回退 TickFlow", provider_name, asset_type)
    if not has_native_capability(capset, Cap.KLINE_DAILY_BATCH):
        raise DailySourceUnavailableError("当前日K数据源不可用, 请检查数据源配置")
    limit = resolve_limit(capset, Cap.KLINE_DAILY_BATCH, default_batch=100)
    failures: list[str] = []
    groups = chunked(symbols, limit.batch) if history else [symbols]
    for number, group in enumerate(groups, 1):
        if history:
            sleep_between_batches(number - 1, limit.rpm)
        frame = sync_daily_batch(
            group, start_time=start_time, end_time=end_time, asset_type=asset_type, provider_name="tickflow",
            batch_size=limit.batch, rpm=None if history else limit.rpm,
            on_chunk_done=None if history else on_chunk_done, failed_out=failures,
        )
        if failures:
            raise RuntimeError(f"日K获取失败: {', '.join(failures[:10])}")
        if not frame.is_empty():
            yield frame
        if history and on_chunk_done:
            on_chunk_done(number, len(groups))


def sync_and_persist_daily_batch(
    symbols: list[str],
    repo: KlineRepository,
    capset: CapabilitySet,
    count: int | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    on_chunk_done: Callable[[int, int], None] | None = None,
    zero_row_out: list[str] | None = None,
    provider_name: str | None = None,
    failed_out: list[str] | None = None,
) -> int:
    """批量同步日 K 并落到 Parquet。返回写入的行数。

    start_date/end_date: 外部传入的时间范围(由 pipeline 根据已有数据计算)。
    未传入时默认拉最近 1 年。
    zero_row_out: 可选出参。本轮实际入库 0 行的标的(含无法识别被跳过的裸符号、
                  上游 200 空 payload 的静默 0 行)按调用方原始写法追加进该 list,
                  供上层 fail-loud 展示, 不再"显示成功实则全空" (#302)。
    provider_name: 可选的单次调用数据源覆盖, 不修改全局偏好; 未传入时沿用日 K 偏好。
    failed_out: 可选出参。分块拉取失败(超时/异常)的标的, 供上层把单票失败
                上浮为 stage_errors 而非静默当成功 (#514)。
    """
    seen: set[str] = set()
    failed_syms: list[str] = []
    skipped_bare: list[str] = []

    def _finalize(written: int) -> int:
        if failed_out is not None and failed_syms:
            # 单票失败上浮给调用方 (daily_pipeline 汇入 stage_errors, #514)
            failed_out.extend(failed_syms)
        zero_full = [s for s in requested if s not in seen and s not in failed_syms]
        if zero_full or skipped_bare:
            zero = [orig_by_full.get(s, s) for s in zero_full] + skipped_bare
            logger.warning(
                "日K批量同步: %d/%d 标的本轮入库 0 行 (符号无法识别/停牌/窗口内无数据; 样例: %s)",
                len(zero), len(requested) + len(skipped_bare), zero[:10])
            if zero_row_out is not None:
                zero_row_out.extend(zero)
        return written

    revision = reset_revision(repo.store.data_dir)
    original = list(symbols)
    symbols, resolved, skipped_bare = _normalize_bare_symbols(symbols, repo.store.data_dir)
    requested = symbols
    requested_set = set(requested)

    def _record_symbols(frame: pl.DataFrame) -> None:
        if frame.is_empty():
            return
        if "symbol" not in frame.columns:
            raise ProviderRequestError("日K数据源未返回标的代码")
        returned = set(frame["symbol"].cast(pl.Utf8).unique().to_list())
        if not returned <= requested_set:
            raise ProviderRequestError("日K数据源返回了未请求的股票标的")
        seen.update(returned)

    # 完整符号 → 调用方原始写法: 0 行回报用用户输入的形式, 裸符号也能对上
    orig_by_full: dict[str, str] = {}
    for orig in original:
        orig_by_full.setdefault(resolved.get(orig, orig), orig)

    if not symbols:
        return _finalize(0)

    selected_provider = preferences.get_daily_data_provider() if provider_name is None else provider_name
    if selected_provider != "tickflow":
        provider = _selected_custom_daily_provider(selected_provider)
        end_time = end_date or cn_now().replace(tzinfo=None)
        days = count or 365
        start_time = start_date or (end_time - timedelta(days=days))
        iter_daily = getattr(provider, "iter_daily", None)
        if callable(iter_daily):

            def _tracking_chunks(chunks):
                for df in chunks:
                    _record_symbols(df)
                    yield df

            return _finalize(_persist_daily_chunks(
                _tracking_chunks(iter_daily(
                    symbols,
                    start_time=start_time,
                    end_time=end_time,
                    on_chunk_done=on_chunk_done,
                )),
                repo, revision=revision,
            ))
        df = provider.get_daily(
            symbols,
            start_time=start_time,
            end_time=end_time,
            on_chunk_done=on_chunk_done,
            **_daily_failure_kwargs(provider, failed_syms if failed_out is not None else None),
        )
        if df.is_empty():
            return _finalize(0)
        _record_symbols(df)
        with data_write_guard(repo.store.data_dir, revision):
            repo.append_daily(df)
            d = repo.store.data_dir
            repo.refresh_view("kline_daily", parquet_glob(d / "kline_daily"))
        return _finalize(df.height)

    if not has_native_capability(capset, Cap.KLINE_DAILY_BATCH):
        _log_cap_unavailable("daily", "日K同步")
        return _finalize(0)

    limit = resolve_limit(capset, Cap.KLINE_DAILY_BATCH, default_batch=100)

    if start_date is None and end_date is None and count is not None:
        # Count-only callers (for example POST /api/kline/sync?days=10) must reach
        # TickFlow's count-based API instead of being widened to the 1-year default.
        start_time = end_time = None
    else:
        end_time = end_date or cn_now().replace(tzinfo=None)
        start_time = start_date or (end_time - timedelta(days=365))

    from app.services.memory_budget import is_low_memory_budget

    if is_low_memory_budget() and len(symbols) > 500:
        total_chunks = max(1, -(-len(symbols) // max(1, limit.batch)))
        done_chunks = 0

        def _iter_low_mem_batches():
            nonlocal done_chunks
            for offset in range(0, len(symbols), 500):
                sub = symbols[offset : offset + 500]
                sub_total = max(1, -(-len(sub) // max(1, limit.batch)))

                def _sub_progress(cur: int, _tot: int, base_done: int = done_chunks) -> None:
                    if on_chunk_done:
                        on_chunk_done(min(total_chunks, base_done + cur), total_chunks)

                part_df = sync_daily_batch(
                    sub, count=count, batch_size=limit.batch, rpm=limit.rpm,
                    provider_name=selected_provider, asset_type="stock",
                    start_time=start_time, end_time=end_time,
                    on_chunk_done=_sub_progress,
                    failed_out=failed_syms,
                )
                done_chunks += sub_total
                if not part_df.is_empty():
                    _record_symbols(part_df)
                    yield part_df

        return _finalize(_persist_daily_chunks(_iter_low_mem_batches(), repo, revision=revision))

    df = sync_daily_batch(
        symbols, count=count, batch_size=limit.batch, rpm=limit.rpm,
        provider_name=selected_provider, asset_type="stock",
        start_time=start_time, end_time=end_time,
        on_chunk_done=on_chunk_done,
        failed_out=failed_syms,
    )

    if df.is_empty():
        return _finalize(0)

    _record_symbols(df)
    with data_write_guard(repo.store.data_dir, revision):
        repo.append_daily(df)

        d = repo.store.data_dir
        repo.refresh_view("kline_daily", parquet_glob(d / "kline_daily"))

    return _finalize(df.height)


def _persist_daily_chunks(
    chunks, repo: KlineRepository, *, asset_type: str = "stock", revision: int | None = None,
    before_publish: Callable[[], None] | None = None,
    on_month_done: Callable[[int, int], None] | None = None,
) -> int:
    """先把流式 provider 结果写入私有 staging,完整取数后再提交正式分区。"""
    if revision is None:
        revision = reset_revision(repo.store.data_dir)
    staging_base = repo.store.data_dir / ".daily_sync_staging"
    _sweep_stale_daily_staging(staging_base)
    root = staging_base / uuid.uuid4().hex
    written = 0
    try:
        for index, df in enumerate(chunks):
            if df.is_empty():
                continue
            # Buffer one month per provider batch. Publishing still works a
            # month at a time and each day lands as one canonical partition.
            buffered = df.with_columns(pl.col("date").dt.strftime("%Y-%m").alias("_staging_month"))
            for month_df in buffered.partition_by("_staging_month"):
                month = month_df["_staging_month"][0]
                out = root / f"month={month}" / f"part-{index:08d}.parquet"
                out.parent.mkdir(parents=True, exist_ok=True)
                month_df.drop("_staging_month").write_parquet(out)
                written += month_df.height

        if written and before_publish:
            before_publish()
        months = sorted(root.glob("month=*"))
        for number, month_dir in enumerate(months, 1):
            files = sorted(month_dir.glob("*.parquet"))
            if not files:
                continue
            incoming_month = (
                pl.concat([pl.scan_parquet(path, glob=False) for path in files], how="diagonal_relaxed")
                .collect(engine="streaming")
                .sort("date", maintain_order=True)
            )
            with data_write_guard(repo.store.data_dir, revision):
                for incoming in incoming_month.partition_by("date"):
                    if asset_type != "stock":
                        # ETF 分区由仓库做原子合并，不触碰股票流式写入的临时文件。
                        repo.append_daily_asset(asset_type, incoming.unique(subset=["symbol", "date"], keep="last"))
                        continue
                    # 仓库在分区锁下核对版本后合并并清理旧分片。预读再回传会覆盖
                    # 并发更新的其他股票，内容未变时另行删分片还会丢失原数据。
                    repo.append_daily(incoming)
            if on_month_done:
                on_month_done(number, len(months))
            del incoming_month
            from app.services.memory_budget import is_low_memory_budget, trim_native_heap

            if is_low_memory_budget():
                trim_native_heap()
        if written and asset_type == "stock":
            with data_write_guard(repo.store.data_dir, revision):
                repo.refresh_view("kline_daily", parquet_glob(repo.store.data_dir / "kline_daily"))
    finally:
        shutil.rmtree(root, ignore_errors=True)
        with contextlib.suppress(OSError):
            root.parent.rmdir()

    return written


def _sweep_stale_daily_staging(staging_base, max_age_s: int = 24 * 60 * 60) -> None:
    """清理崩溃遗留的旧同步目录,不碰仍可能活跃的新目录。"""
    if not staging_base.exists():
        return
    cutoff = time.time() - max_age_s
    for run_dir in staging_base.iterdir():
        try:
            if run_dir.is_dir() and run_dir.stat().st_mtime < cutoff:
                shutil.rmtree(run_dir)
        except OSError:
            logger.warning("failed to clean stale daily staging: %s", run_dir)


def quotes_by_symbol(rows: Iterable[dict]) -> dict[str, dict]:
    """全量与补拉行情可能重叠。与仓库 upsert 一致，每个有效代码保留最后一行。"""
    quotes = {}
    for row in rows:
        symbol = row.get("symbol") if isinstance(row, Mapping) else None
        if isinstance(symbol, str) and symbol and symbol.strip() == symbol:
            quotes[symbol] = row
    return quotes


def daily_quotes_for_date(
    frame: pl.DataFrame, day: date, *, observed_at: datetime, final: bool = False,
) -> pl.DataFrame:
    """只用当日快照生成日 K。停牌股的最后一笔行情可能是旧日真实 OHLCV。"""
    if "quote_ts" in frame.columns:
        start = int(datetime.combine(day, clock_time.min, tzinfo=CN_TZ).timestamp() * 1000)
        # 先按北京日界排除跨日记录。同日未来时刻按未知处理，否则盘中误报的
        # 盘后时间在下次启动时会被当成完整历史，也不能让它通过收盘确认。
        frame = frame.filter(
            pl.col("quote_ts").is_null()
            | pl.col("quote_ts").is_between(start, start + 86_400_000, closed="left")
        ).with_columns(
            pl.when(pl.col("quote_ts") <= int(observed_at.timestamp() * 1000))
            .then(pl.col("quote_ts")).alias("quote_ts")
        )
    if "close" not in frame.columns:
        return pl.DataFrame()
    optional = [name for name in ("open", "high", "low", "volume", "amount") if name in frame.columns]
    frame = frame.with_columns(
        pl.lit(day).cast(pl.Date).alias("date"),
        pl.col("close", *optional).cast(pl.Float64, strict=False),
    )
    # 在用 close 填充零值前排除停牌或尚无集合竞价的记录。
    frame = filter_halt_days(frame)
    valid = frame.filter(
        pl.col("close").is_finite() & (pl.col("close") > 0),
        *(pl.col(c).is_null() | (pl.col(c).is_finite() & (pl.col(c) >= 0)) for c in optional),
    )
    # 盘中允许展示其他有效报价，定版不能用过滤后的残批覆盖整日分区。
    if final and valid.height != frame.height:
        return frame.clear()
    return valid.with_columns(
        pl.when((pl.col(c) == 0) | pl.col(c).is_null()).then(pl.col("close")).otherwise(pl.col(c)).alias(c)
        for c in ("open", "high", "low") if c in valid.columns
    )


def mark_live_partition(frame: pl.DataFrame) -> pl.DataFrame:
    """实时分区缺时戳时以当日北京零点标识未知，null 只留给批量历史。

    按日发布，标记只用于存储与来源判定，不能参与量比折算或充当真实成交时间。
    """
    if frame.is_empty() or ("quote_ts" in frame.columns and not frame["quote_ts"].null_count()):
        return frame
    start = int(datetime.combine(frame["date"][0], clock_time.min, tzinfo=CN_TZ).timestamp() * 1000)
    stamp = pl.lit(start, dtype=pl.Int64)
    if "quote_ts" in frame.columns:
        stamp = pl.col("quote_ts").fill_null(stamp)
    return frame.with_columns(stamp.alias("quote_ts"))


def sync_daily_by_quotes(repo: KlineRepository) -> int:
    """用实时行情接口拉全市场当日数据，按标的合并到 kline_daily 今天分区。

    一个请求覆盖 ~5500 只股票,比 batch K-line 快几个数量级。
    返回写入的行数。
    """
    from app.tickflow.client import get_client

    revision = reset_revision(repo.store.data_dir)
    tf = get_client()
    try:
        resp = tf.quotes.get_by_universes(universes=["CN_Equity_A"])
    except Exception as e:
        logger.warning("get_by_universes failed: %s", e, exc_info=True)
        return 0

    if not resp:
        logger.warning("get_by_universes returned empty")
        return 0

    records = []
    for q in quotes_by_symbol(resp).values():
        records.append({
            "symbol": q.get("symbol"),
            "open": q.get("open"),
            "high": q.get("high"),
            "low": q.get("low"),
            "close": q.get("last_price"),
            "volume": q.get("volume"),
            "amount": q.get("amount"),
            # 快照时刻标记: data_integrity 靠 quote_ts 区分盘中快照与盘后权威历史,
            # 缺失会让盘中覆写的分区在停机后被当成完整历史, 永远不进修复。
            "quote_ts": q.get("timestamp"),
        })

    df = pl.DataFrame(records, infer_schema_length=None)
    if df.is_empty():
        return 0
    df = df.with_columns(pl.col("quote_ts").cast(pl.Int64, strict=False))

    today = cn_today()
    daily_df = daily_quotes_for_date(df, today, observed_at=cn_now())
    if daily_df.is_empty():
        return 0

    with data_write_guard(repo.store.data_dir, revision):
        # 全市场接口可能只回一个交易所。不能让缺席或被过滤的报价删除已有日线。
        repo.merge_live_daily_asset("stock", mark_live_partition(daily_df))
    logger.info("sync_daily_by_quotes: %d symbols flushed for %s", daily_df.height, today)
    return daily_df.height


# 除权事件明细列 (可选, 缺省为 null): 等差显示投影 (原始价 - Σ未来每股分红,
# 分红按其后送转比例缩放) 与官方金额全精度因子链重建使用。
# 存量 all.parquet 只有规范三列, 合并用 how="diagonal" 自动补 null;
# 读取方 (_apply_adj_factor / minute_adjust) 只按规范三列消费, 不受影响。
ADJ_DETAIL_COLS = ("dividend", "bonus", "allot", "allot_price", "prev_close")


def _normalize_adj_factor(raw) -> pl.DataFrame:
    """Normalize SDK ex_factors response to symbol/trade_date/ex_factor."""
    if raw is None or len(raw) == 0:
        return pl.DataFrame()
    if isinstance(raw, dict):
        rows: list[dict] = []
        for sym, values in raw.items():
            for item in values or []:
                row = dict(item or {})
                row.setdefault("symbol", sym)
                rows.append(row)
        df = pl.DataFrame(rows) if rows else pl.DataFrame()
    elif isinstance(raw, pl.DataFrame):
        df = raw
    else:
        df = pl.from_pandas(raw.reset_index() if hasattr(raw, "reset_index") else raw)
    if df.is_empty():
        return df
    # rename: timestamp/date → trade_date, adj_factor → ex_factor
    # 注意: 新版 SDK 可能同时返回 timestamp 和 trade_date (或 adj_factor 和 ex_factor),
    # 直接 rename 会产生重复列报错。仅当目标列不存在时才 rename。
    rename_map: dict[str, str] = {}
    for src, dst in (("timestamp", "trade_date"), ("date", "trade_date"), ("adj_factor", "ex_factor")):
        if src in df.columns and dst not in df.columns:
            rename_map[src] = dst
    df = df.rename(rename_map)
    if "trade_date" in df.columns:
        if df.schema["trade_date"] in {pl.Int64, pl.Int32, pl.UInt64, pl.UInt32, pl.Float64, pl.Float32}:
            # 毫秒时间戳 → 北京墙钟日期。不能直接 from_epoch().dt.date():
            # 那是 UTC 日期, 除权事件时间戳为北京零点 (= UTC 前一日 16:00),
            # 会整体早一天 (与 SDK True 路径 fromtimestamp(ts/1000, Asia/Shanghai) 不一致)。
            df = df.with_columns(
                _timestamp_to_beijing_datetime(pl.col("trade_date")).dt.date().alias("trade_date")
            )
        elif df.schema["trade_date"] == pl.String:
            from app.data_quality.report_dates import report_day

            df = df.with_columns(report_day("trade_date").alias("trade_date"))
        else:
            df = df.with_columns(pl.col("trade_date").cast(pl.Date, strict=False))
    if "ex_factor" in df.columns:
        df = df.with_columns(pl.col("ex_factor").cast(pl.Float64, strict=False))
    required = ["symbol", "trade_date", "ex_factor"]
    if any(c not in df.columns or df[c].null_count() for c in required):
        raise ProviderRequestError("除权因子缺少有效的标的、日期或因子，已保留原数据")
    # 事件明细合法可为 null（如纯送转事件的 dividend）。
    df = df.with_columns([
        pl.col(c).cast(pl.Float64, strict=False)
        for c in ADJ_DETAIL_COLS if c in df.columns
    ])
    return df.select(required + [c for c in ADJ_DETAIL_COLS if c in df.columns])


def _align_adj_factor_frame(df: pl.DataFrame) -> pl.DataFrame:
    """除权因子帧对齐为统一 schema: 规范三列 + 明细列 (缺则补 null 列)。"""
    df = df.with_columns(
        pl.col("trade_date").cast(pl.Date, strict=False),
        pl.col("ex_factor").cast(pl.Float64, strict=False),
        *[pl.col(c).cast(pl.Float64, strict=False)
          for c in ADJ_DETAIL_COLS if c in df.columns],
    )
    df = df.with_columns([
        pl.lit(None, dtype=pl.Float64).alias(c)
        for c in ADJ_DETAIL_COLS if c not in df.columns
    ])
    return df.select(["symbol", "trade_date", "ex_factor", *ADJ_DETAIL_COLS])


_factor_write_lock = threading.Lock()


def _pending_adjustments(path: Path, metadata: dict[str, str]) -> tuple[str, list[str]]:
    batch = metadata.get("stock_adjustment_batch")
    if not batch:
        return "", []
    with contextlib.suppress(FileNotFoundError):
        if (path.parent / ".enriched-batch").read_text(encoding="utf-8") == batch:
            return "", []
    try:
        symbols = json.loads(metadata.get("stock_adjustment_symbols", "null"))
    except (ValueError, RecursionError):
        symbols = None
    if isinstance(symbols, list) and symbols and all(isinstance(s, str) and s.strip() for s in symbols):
        return batch, symbols

    # 批次已发布但清单损坏，不能跳过尚未复权的股票。只在此时从因子表恢复范围。
    logger.warning("除权待重算清单缺失或损坏，将重算本地因子表中的所有股票")
    stored = pl.read_parquet(path, columns=["symbol"], glob=False)["symbol"]
    return batch, stored.drop_nulls().unique().sort().to_list()


def pending_stock_adjustments(data_dir: Path) -> tuple[str, list[str]]:
    """正常批次只读因子表的文件尾。因子已发布、历史行情尚未刷新时，重试仍须重算。"""
    path = data_dir / "adj_factor" / "all.parquet"
    if not path.exists():
        return "", []
    return _pending_adjustments(path, pl.read_parquet_metadata(path))


def mark_stock_adjustments_rebuilt(data_dir: Path, batch: str) -> None:
    """确认已刷新视图的批次。并发补齐发布了更新批次时，留待下次处理。"""
    folder = data_dir / "adj_factor"
    with _factor_write_lock, FileLock(folder / ".write.lock"):
        current, _ = pending_stock_adjustments(data_dir)
        if current == batch:
            atomic_write_text(folder / ".enriched-batch", batch)


def _adjustment_metadata(
    out: Path, changed: list[str], metadata: dict[str, str] | None,
) -> dict[str, str] | None:
    """待重算股票和因子随同一个 Parquet 原子发布。仅回填明细时保留原批次。"""
    if out.parent.name != "adj_factor":
        return metadata
    stored = pl.read_parquet_metadata(out) if out.exists() else {}
    stored.pop("ARROW:schema", None)  # 由 Parquet writer 按最新列生成
    if changed:
        _, pending = _pending_adjustments(out, stored)
        stored["stock_adjustment_batch"] = uuid.uuid4().hex
        stored["stock_adjustment_symbols"] = json.dumps(sorted(set(pending).union(changed)))
    return {**stored, **(metadata or {})}


def _merge_adj_factor_store(
    out: Path, new_data: pl.DataFrame, *, metadata: dict[str, str] | None = None,
    missing_only: bool = False,
) -> tuple[int, list[str]]:
    if new_data.is_empty():
        return 0, []
    etf = out.parent.name == "adj_factor_etf"
    label = "ETF" if etf else "股票"
    if out.is_symlink() or out.parent.is_symlink():
        raise ValueError(f"{label} 因子路径不能是符号链接")
    new_data = _align_adj_factor_frame(new_data)
    keys = ["symbol", "trade_date"]
    invalid = (
        pl.col("trade_date").is_null() | pl.col("symbol").is_null()
        | ~pl.col("ex_factor").is_finite() | (pl.col("ex_factor") <= 0)
    )
    if new_data.filter(invalid.fill_null(True)).height:
        raise ProviderRequestError(f"{label} 除权因子无效，已保留原数据")
    if new_data.group_by(keys).agg(pl.col("ex_factor").n_unique()).filter(pl.col("ex_factor") > 1).height:
        raise ProviderRequestError(f"{label} 同日除权因子冲突，已保留原数据")
    new_data = new_data.unique(subset=keys, keep="last")
    # 单只按需补齐可并发。只串行化小因子表的读改写，不持锁取数或扫描日K。
    with _factor_write_lock, FileLock(out.parent / ".write.lock"):
        if out.exists():
            # 单只或离线补齐不能覆盖整批的增量范围，也不能替整批推进进度。
            if etf and metadata is None:
                metadata = {k: v for k, v in pl.read_parquet_metadata(out).items() if k.startswith("etf_")}
            if missing_only:
                stored = pl.read_parquet(out, columns=keys, glob=False).with_columns(pl.col("trade_date").cast(pl.Date))
                new_data = new_data.join(stored, on=keys, how="anti")
        if new_data.is_empty():
            return 0, []
        return _write_merged_factors(out, new_data, metadata=metadata)


def _write_merged_factors(
    out: Path, new_data: pl.DataFrame, *, metadata: dict[str, str] | None = None,
) -> tuple[int, list[str]]:
    """合并写入 adj_factor 的 all.parquet, 返回 (新增行数, 因子发生变化的 symbol 列表)。

    how="diagonal" 兼容存量三列 schema (旧行明细自动为 null);
    unique keep="last" → 重复 (symbol, trade_date) 以本次同步为准,
    重跑一次同步即完成存量数据的明细回填。

    变化判定只看 ex_factor (新键 + 因子值差异 > 1e-9): 仅明细列回填
    (dividend/prev_close 等补 null) 不改变复权价格 → 不计入变化列表,
    enriched 局部重算因此不会被明细回填触发全市场重算。
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        changed_symbols = sorted(new_data["symbol"].unique().to_list())
        metadata = _adjustment_metadata(out, changed_symbols, metadata)
        _atomic_write_parquet(new_data.sort(["symbol", "trade_date"]), out, metadata=metadata)
        return new_data.height, changed_symbols
    existing = pl.read_parquet(out, glob=False)
    if out.parent.name == "adj_factor_etf":
        existing = existing.with_columns(pl.col("trade_date").cast(pl.Date), pl.col("ex_factor").cast(pl.Float64))
    before = existing.height
    # ex_factor 变化判定 (明细回填不算): 与存量按 (symbol, trade_date) 对齐,
    # 旧值缺失 (新事件) 或值差超容差即视为变化。
    diffed = new_data.select(["symbol", "trade_date", "ex_factor"]).join(
        existing.select(["symbol", "trade_date", "ex_factor"]),
        on=["symbol", "trade_date"], how="left", suffix="_old",
    ).filter(
        pl.col("ex_factor_old").is_null()
        | ((pl.col("ex_factor") - pl.col("ex_factor_old")).abs() > 1e-9)
    )
    changed_symbols = sorted(set(diffed["symbol"].to_list()))
    merged = pl.concat([existing, new_data], how="diagonal").unique(
        subset=["symbol", "trade_date"], keep="last",
    ).sort(["symbol", "trade_date"])
    # 只有内容完全相同且没有新的覆盖元数据时才能省略写入。明细回填仍须发布。
    if metadata is None and not changed_symbols and existing.equals(merged):
        return 0, []
    metadata = _adjustment_metadata(out, changed_symbols, metadata)
    _atomic_write_parquet(merged, out, metadata=metadata)
    return merged.height - before, changed_symbols


def _check_factor_symbols(frame: pl.DataFrame, symbols: list[str], asset_type: str) -> None:
    if not frame.is_empty() and (
        "symbol" not in frame.columns or not frame["symbol"].is_in(symbols).fill_null(False).all()
    ):
        label = "ETF" if asset_type == "etf" else "股票"
        raise ProviderRequestError(f"除权因子源返回了未请求的 {label} 标的")


def sync_adj_factor(symbols: list[str], repo: KlineRepository,
                    capset: CapabilitySet,
                    start_time: datetime | None = None,
                    end_time: datetime | None = None,
                    on_chunk_done: Callable[[int, int], None] | None = None,
                    asset_type: str = "stock",
                    *, metadata: dict[str, str] | None = None) -> tuple[int, list[str]]:
    """同步除权因子(Starter+)。SDK 接口:`tf.klines.ex_factors(symbols=...)`。

    支持增量: 传 start_time/end_time 只拉取该时间范围内的新除权事件。
    返回 (写入行数, 受影响的 symbol 列表) — 供 enriched 局部重算使用。
    受影响 = 因子新增或值变化 (ex_factor diff) 的标的; 仅事件明细列
    (dividend 等) 回填不改变复权价, 不计入受影响列表。
    """
    if not symbols:
        return 0, []

    root = repo.store.data_dir
    revision = reset_revision(root)
    factor_dir = "adj_factor_etf" if asset_type == "etf" else "adj_factor"

    def publish(frame: pl.DataFrame) -> tuple[int, list[str]]:
        with data_write_guard(root, revision):
            return _merge_adj_factor_store(root / factor_dir / "all.parquet", frame, metadata=metadata)

    provider_name = preferences.get_adj_factor_provider()
    partial = pl.DataFrame()
    if provider_name != "tickflow":
        from app.data_providers import custom as custom_sources
        if custom_sources.provider_has_dataset(provider_name, "adj_factor"):
            provider = custom_sources.get_provider(provider_name)
            new_data = provider.get_adj_factors(
                symbols,
                start_time=start_time,
                end_time=end_time,
                asset_type=asset_type,
                on_chunk_done=on_chunk_done,
                **custom_sources.requested_scope_kwargs(provider),
            )
            if new_data.is_empty():
                # 扶摇等自定义源对 ETF 直接空返回, 与「该 ETF 无除权」无法区分;
                # 有 TickFlow 除权能力时回退, 否则 ETF 日K永远不复权。
                if asset_type == "etf":
                    logger.info(
                        "custom adj_factor provider %s returned no ETF rows, falling back to TickFlow",
                        provider_name,
                    )
                else:
                    return 0, []
            else:
                _check_factor_symbols(new_data, symbols, asset_type)
                missing = sorted(set(symbols) - set(new_data["symbol"])) if asset_type == "etf" else []
                if not missing or not capset.has_native(Cap.ADJ_FACTOR):
                    return publish(new_data)
                # 部分返回与整批为空同样处理。兜底失败时整批不发布。
                partial, symbols = new_data, missing
        # 自定义源未配置 adj_factor → 回退 TickFlow

    if not capset.has_native(Cap.ADJ_FACTOR):
        _log_cap_unavailable("adj_factor", "除权因子同步")
        return 0, []

    tf = get_client()
    limit = resolve_limit(
        capset,
        Cap.ADJ_FACTOR,
        default_batch=50,
        default_rpm=30,
        default_rpm_when_unset=False,
    )

    # 构建 SDK 参数 (False: _normalize_adj_factor 的 dict 分支原生支持)
    sdk_kwargs: dict = {"as_dataframe": False, "batch_size": limit.batch, "show_progress": False}
    if start_time:
        sdk_kwargs["start_time"] = _datetime_to_ms(_as_beijing(start_time))
    if end_time:
        sdk_kwargs["end_time"] = _datetime_to_ms(_as_beijing(end_time))

    chunks = chunked(symbols, limit.batch)
    all_dfs: list[pl.DataFrame] = [partial] if not partial.is_empty() else []
    failed_syms: list[str] = []

    for i, chunk in enumerate(chunks):
        sleep_between_batches(i, limit.rpm)
        try:
            raw = _sdk_call_with_deadline(lambda chunk=chunk: tf.klines.ex_factors(chunk, **sdk_kwargs))
            normalized = _normalize_adj_factor(raw)
            if not normalized.is_empty():
                _check_factor_symbols(normalized, chunk, asset_type)
                all_dfs.append(normalized)
            logger.debug("adj_factor chunk %d/%d: %d symbols", i + 1, len(chunks), len(chunk))
        except ProviderRequestError:
            raise
        except SDKCallTimeoutError as e:
            # on_chunk_done 在 try 外, 成败都会走到 → 心跳/取消检查点不缺
            logger.warning("adj_factor chunk %d/%d timed out: %s", i + 1, len(chunks), e)
            failed_syms.extend(chunk)
        except Exception as e:  # noqa: BLE001
            logger.warning("adj_factor chunk %d/%d failed: %s", i + 1, len(chunks), e)
            failed_syms.extend(chunk)

        if on_chunk_done:
            on_chunk_done(i + 1, len(chunks))

    # 批次失败不能发布部分因子或推进覆盖范围，否则漏掉的批次将不再补查。
    if failed_syms:
        label = "ETF" if asset_type == "etf" else "股票"
        logger.warning("%s 复权因子同步失败: %d/%d 标的未获取，已保留原数据 (样例: %s)",
                       label, len(failed_syms), len(symbols), failed_syms[:10])
        raise ProviderRequestError(f"{label} 复权因子获取失败，涉及 {len(failed_syms)} 只标的")

    if not all_dfs:
        return 0, []

    new_data = pl.concat(all_dfs, how="diagonal_relaxed") if len(all_dfs) > 1 else all_dfs[0]

    added, affected = publish(new_data)
    logger.info("adj_factor merged: +%d new rows, %d changed symbols, %d fetched / %d symbols",
                added, len(affected), new_data.height, len(symbols))
    return added, affected


# ===== 分钟 K 同步 =====

def _merge_minute_partition(existing: pl.DataFrame, incoming: pl.DataFrame) -> pl.DataFrame:
    """复用分区的排序，只对新增分钟排序。同键仍取最后一行。"""
    keys = MINUTE_KEYS
    old_symbols = existing["symbol"]
    symbol = pl.col("symbol")
    stamp = pl.col("datetime")
    if (
        existing.schema != incoming.schema
        or old_symbols.null_count()
        or not old_symbols.is_sorted()
        or existing.select(((symbol == symbol.shift()) & (stamp < stamp.shift())).any()).item()
    ):
        return merge_minute_rows(existing, incoming).sort(keys)

    added = incoming.sort(keys, maintain_order=True)
    merged = existing.merge_sorted(added, key=keys, maintain_order=True)
    # 同键旧行在新行前面。只清理本轮触及标的的重复键，保留其他旧行。
    repeated_key = (symbol == symbol.shift(-1)) & (stamp == stamp.shift(-1))
    touched = symbol.is_in(added["symbol"].unique().implode())
    return merged.filter(~(repeated_key & touched).fill_null(False))


def _write_minute_partition(
    df: pl.DataFrame, minute_dir: Path, *, missing_only: bool = False, audit: MinuteAudit | None = None,
    buffered: pl.DataFrame | None = None,
) -> int:
    """按日期原子合并。普通同步返回本批写入的不同分钟键数，定日修补与旧分区迁移只统计新增。"""
    if df.is_empty():
        return 0
    keys = MINUTE_KEYS
    df = df.drop_nulls(keys)
    if df.is_empty():
        return 0
    df = df.with_columns(pl.col("datetime").dt.date().alias("_trade_date"))
    written = 0
    for day_df in df.partition_by("_trade_date"):
        out = minute_dir / f"date={day_df['_trade_date'][0]}" / "part.parquet"
        received = incoming = day_df.drop("_trade_date")
        include_buffer = (
            buffered is not None and not buffered.is_empty()
            and buffered["datetime"][0].date() == day_df["_trade_date"][0]
        )
        if include_buffer:
            incoming = pl.concat([buffered, received], how="diagonal_relaxed")
        existing = None
        if missing_only:
            incoming = incoming.unique(subset=keys, keep="last")
        if out.exists():
            existing = pl.read_parquet(out, glob=False).filter(pl.col("datetime").is_not_null())
            if missing_only:
                # 老分区可能用毫秒，新数据用微秒。按北京墙钟对齐后仅插入缺失键。
                incoming = incoming.with_columns(pl.col("datetime").cast(pl.Datetime("us")))
                existing_keys = existing.select("symbol", pl.col("datetime").cast(pl.Datetime("us")))
                incoming = incoming.join(existing_keys, on=keys, how="anti")
                if incoming.is_empty():
                    continue
                merged = pl.concat([existing, incoming], how="diagonal_relaxed").sort(keys)
            else:
                merged = _merge_minute_partition(existing, incoming)
        else:
            merged = (incoming if missing_only else merge_minute_rows(pl.DataFrame(), incoming)).sort(keys)
        out.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_parquet(merged, out)
        watchdog.minute_partition_committed()
        if audit is not None:
            if include_buffer:
                # 盘中缓存在本地已可见，不算本轮返回或新增。
                existing = pl.concat([existing, buffered], how="diagonal_relaxed") if existing is not None else buffered
            audit.record(out, received, existing)
        written += incoming.height if missing_only else received.n_unique(subset=keys)
    return written


def _selected_minute_provider_name() -> str:
    """识别偏好 getter 静默回退的失效自定义分钟源。"""
    saved = str(preferences.load().get("minute_data_provider", "tickflow") or "tickflow").lower()
    selected = preferences.get_minute_data_provider()
    if saved != "tickflow" and selected == "tickflow":
        return f"unavailable:{saved}"
    return selected


class MinuteSourceStamp(NamedTuple):
    data_dir: Path
    provider: str
    fingerprint: bytes


def minute_source_stamp() -> MinuteSourceStamp:
    """分钟请求只随当前分钟源、该源的配置和凭据失效。"""
    from app import secrets_store
    from app.config import settings

    name = _selected_minute_provider_name()
    if name == "tickflow":
        from app.tickflow.client import PAID_ENDPOINT

        endpoint = secrets_store.load().get("tickflow_base_url") or PAID_ENDPOINT
        config = (endpoint, secrets_store.get_tickflow_key())
        fingerprint = hashlib.sha256(json.dumps(config).encode()).digest()
    else:
        from app.data_providers import custom

        fingerprint = custom.minute_config_fingerprint(name)
    return MinuteSourceStamp(settings.data_dir, name, fingerprint)


def _resolve_minute_provider(
    provider_name: str,
) -> tuple[object | None, bool, str | None]:
    """统一解析 custom minute provider, 把所有 resolver 调用纳入同一异常边界。

    供分钟拉取和落盘共用，解析失败统一返回错误，不跨源补数据。

    返回 (provider, should_fallback_to_tickflow, error_msg):
      - provider_name == "tickflow" → (None, True, None)
      - 自定义源未配置 minute dataset 或解析失败 → (None, False, error_msg)
      - 自定义源可用 → (provider, False, None)

    只有用户明确选择 TickFlow 时才请求 TickFlow,避免静默跨源。
    注意: provider.get_minute() 仍由调用方在自身 try 块内调用 (业务异常, 非解析异常)。
    """
    if provider_name == "tickflow":
        return (None, True, None)
    from app.data_providers import custom as custom_sources
    try:
        provider = custom_sources.get_provider(provider_name)
        datasets = provider.config.datasets
    except Exception as e:  # noqa: BLE001
        return (None, False, str(e))
    if "minute" not in datasets:
        return (None, False, f"provider {provider_name} does not configure minute data")
    return (provider, False, None)


def _try_custom_minute(
    symbols: list[str],
    start_time: datetime | None,
    end_time: datetime | None,
    asset_type: AssetType,
    freq: str = "1m",
    on_chunk_done: Callable[[int, int, str], None] | None = None,
    on_segment: Callable[[pl.DataFrame], None] | None = None,
) -> tuple[pl.DataFrame | None, bool]:
    """尝试从自定义分钟源拉取。返回 (df, should_fallback_to_tickflow)。

    返回契约:
      (None, True)   → 用户明确选择 TickFlow
      (df, False)    → 自定义源成功(含空 df)或失败 → 直接使用结果, 不回退

    用户明确选择了自定义分钟源后,其请求失败或解析异常均 fail-closed;
    避免自定义源增广的 batch 能力被误认为 TickFlow 原生权限,造成静默跨源请求。

    resolver 异常边界由 _resolve_minute_provider 统一兜底; 业务调用
    (provider.get_minute) 仍在本函数 try 块内, 与 resolver 异常分离
    便于日志区分 ("resolution failed" vs "call failed")。

    on_chunk_done 适配: 上层回调是 3 参 (cur, total, seg_label), provider
    实现内部以 2 参 (cur, total) 调用。这里包装一层, provider 调 2 参时补
    默认 seg_label="custom" 转发给上层, 保证进度展示不降级。
    """
    provider_name = _selected_minute_provider_name()
    if provider_name.startswith("unavailable:"):
        logger.warning("custom minute provider %s is unavailable; not falling back to TickFlow",
                       provider_name.removeprefix("unavailable:"))
        return (pl.DataFrame(), False)
    provider, fallback, err = _resolve_minute_provider(provider_name)
    if fallback:
        if err is not None:
            logger.warning(
                "custom minute provider %s unavailable; not falling back to TickFlow: %s",
                provider_name, err,
            )
            return (pl.DataFrame(), False)
        return (None, True)
    if err is not None or provider is None:
        logger.warning("custom minute provider %s has no usable minute dataset: %s", provider_name, err)
        return (pl.DataFrame(), False)

    # 包装 on_chunk_done: provider 调 2 参 → 补 seg_label="custom" → 转发上层 3 参
    wrapped_cb: Callable[[int, int], None] | None = None
    callback_failed = False
    if on_chunk_done is not None:
        def _wrapped_cb(cur: int, total: int) -> None:
            nonlocal callback_failed
            try:
                on_chunk_done(cur, total, "custom")
            except BaseException:
                callback_failed = True
                raise
        wrapped_cb = _wrapped_cb

    if on_segment is not None:
        stream = iter_minute_frames(
            provider, symbols, start_time=start_time, end_time=end_time,
            asset_type=asset_type, freq=freq, on_chunk_done=wrapped_cb,
        )
        try:
            while True:
                try:
                    incoming = next(stream)
                except StopIteration:
                    break
                except ProviderRequestError:
                    raise
                except Exception as exc:  # iterator errors happen on next()
                    if callback_failed:
                        raise
                    raise ProviderRequestError(f"分钟源 {provider_name} 取数失败: {type(exc).__name__}") from exc
                try:
                    if not isinstance(incoming, pl.DataFrame):
                        raise ValueError("分钟源未返回标准数据帧")
                    df = _normalize_minute(incoming, source=provider_name)
                    if not df.is_empty():
                        required = set(CANONICAL_MINUTE_COLS) - {"amount"}
                        if required - set(df.columns):
                            raise ValueError("分钟数据缺少必要字段")
                        if df["symbol"].null_count() or df["datetime"].null_count():
                            raise ValueError("分钟数据标的或时间为空")
                except Exception as exc:  # malformed frames must not be published
                    raise ProviderRequestError(f"分钟源 {provider_name} 数据校验失败") from exc
                if not df.is_empty():
                    on_segment(df)
        finally:
            stream.close()
        return (pl.DataFrame(), False)

    try:
        df = provider.get_minute(
            symbols, start_time=start_time, end_time=end_time,
            asset_type=asset_type, freq=freq, on_chunk_done=wrapped_cb,
        )
    except ProviderRequestError:
        raise
    except Exception as e:
        if callback_failed:
            raise
        logger.warning(
            "custom minute provider %s call failed; not falling back to TickFlow: %s",
            provider_name, e,
        )
        return (pl.DataFrame(), False)
    try:
        # 时区契约守卫: 插件/自定义源帧同样收口为北京墙钟 (CONTRIBUTING §3.3)
        df = _normalize_minute(df, source=provider_name)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "custom minute provider %s datetime 契约校验失败; not falling back to TickFlow: %s",
            provider_name, e,
        )
        return (pl.DataFrame(), False)
    return (df, False)


def sync_minute_batch(
    symbols: list[str],
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    count: int | None = None,
    batch_size: int | None = None,
    rpm: int | None = None,
    on_chunk_done: Callable[[int, int, str] | None] | None = None,
    segment_trading_days: int = 20,
    on_segment: Callable[[pl.DataFrame], None] | None = None,
    asset_type: AssetType = "stock",
    raw_basis: bool = False,
) -> pl.DataFrame:
    """向选中的分钟源交付完整标的列表和时间窗;消费源返回的标准帧。

    核心不拆网络请求。原生 iter_minute 由源管理标的分批、时间分段、限速、
    重试和有界输出;旧 get_minute 仍一次收到完整请求,返回一帧。
    batch_size / rpm / count / segment_trading_days / raw_basis 为旧 TickFlow
    调用兼容选项,仅交给 TickFlow Provider,不覆盖第三方源配置。
    on_chunk_done(cur,total,label) 转发源进度;回调异常原样透传以支持取消。
    on_segment 每收到一帧立即调用(并非固定时间段),用于有界流式落盘;
    不传时保持原返回契约,合并帧后返回 DataFrame。
    """
    if not symbols:
        return pl.DataFrame()
    df, fallback = _try_custom_minute(
        symbols, start_time=start_time, end_time=end_time,
        asset_type=asset_type, freq="1m", on_chunk_done=on_chunk_done, on_segment=on_segment,
    )
    if not fallback:
        if on_segment is not None:
            if df is not None and not df.is_empty():
                on_segment(df)
            return pl.DataFrame()
        return df if df is not None else pl.DataFrame()

    # 旧业务入口只转交选项;SDK 请求分批与时间分段由 TickFlow Provider 决定。
    from app.data_providers.tickflow_provider import TickFlowMinuteOptions, TickFlowProvider

    provider = TickFlowProvider(
        minute_options=TickFlowMinuteOptions(
            batch_size=batch_size, rpm=rpm, count=count,
            segment_trading_days=segment_trading_days, raw_basis=raw_basis,
        ),
        minute_call=_sdk_call_with_deadline,
        minute_progress=on_chunk_done,
    )
    stream = provider.iter_minute(symbols, start_time, end_time, asset_type=asset_type)
    try:
        if on_segment is not None:
            for frame in stream:
                on_segment(frame)
            return pl.DataFrame()
        parts = [frame for frame in stream if not frame.is_empty()]
        return pl.concat(parts, how="diagonal_relaxed") if parts else pl.DataFrame()
    finally:
        stream.close()


def intraday_monitor_support(capset: CapabilitySet | None) -> dict[str, object]:
    """返回分时信号监控可用的数据能力和单轮标的上限。"""
    provider_name = _selected_minute_provider_name()
    _, fallback, error = _resolve_minute_provider(provider_name)
    if error is not None:
        logger.warning("minute provider resolution failed while checking monitor support: %s", error)
        return {
            "available": False, "source": None, "max_symbols": 0,
            "reason": "当前分钟数据源不可用，请检查数据源配置",
        }
    if not fallback:
        return {
            "available": True, "source": "custom_minute", "max_symbols": 100,
            "reason": "使用已配置的分钟数据插件",
        }
    if capset is None:
        return {
            "available": False, "source": None, "max_symbols": 0,
            "reason": "需要分钟 K 或日内分时数据权限",
        }
    for cap, source in (
        (Cap.INTRADAY_BATCH, "intraday_batch"),
        (Cap.KLINE_MINUTE_BATCH, "minute_batch"),
    ):
        if capset.has_native(cap):
            limits = capset.limits(cap)
            return {
                "available": True, "source": source,
                "max_symbols": max(1, int(limits.batch or 100)) if limits else 100,
                "reason": "日内分时数据可用" if cap == Cap.INTRADAY_BATCH else "分钟 K 数据可用",
            }
    for cap, source in (
        (Cap.INTRADAY, "intraday_single"),
        (Cap.KLINE_MINUTE_BY_SYMBOL, "minute_single"),
    ):
        if capset.has_native(cap):
            return {
                "available": True, "source": source, "max_symbols": 1,
                "reason": "当前权限仅支持单标的分时监控",
            }
    return {
        "available": False, "source": None, "max_symbols": 0,
        "reason": "需要分钟 K 或日内分时数据权限",
    }


def fetch_intraday_monitor_batch(
    symbols: list[str], capset: CapabilitySet | None, *, now: datetime | None = None,
) -> pl.DataFrame:
    """按当前能力获取分时信号所需的当日分钟数据，不落盘。"""
    if not symbols:
        return pl.DataFrame()
    support = intraday_monitor_support(capset)
    if not support["available"] or len(symbols) > int(support["max_symbols"]):
        return pl.DataFrame()

    now = now or cn_now()
    start_time = now.replace(hour=9, minute=25, second=0, microsecond=0)
    source = support["source"]
    if source in {"custom_minute", "minute_batch"}:
        limits = resolve_limit(capset, Cap.KLINE_MINUTE_BATCH) if capset else None
        return sync_minute_batch(
            symbols, start_time=start_time, end_time=now,
            batch_size=limits.batch if limits else None,
            rpm=limits.rpm if limits else None,
        )

    tf = get_client()
    frames: list[pl.DataFrame] = []
    try:
        if source == "intraday_batch":
            limits = capset.limits(Cap.INTRADAY_BATCH) if capset else None
            raw = tf.klines.intraday_batch(
                symbols, count=300, as_dataframe=False, show_progress=False,
                batch_size=limits.batch if limits and limits.batch else 100,
            )
            df = _normalize_minute(_compact_klines_to_df(raw))
        elif source == "intraday_single":
            raw = tf.klines.intraday(symbols[0], count=300, as_dataframe=False)
            df = _normalize_minute(_compact_klines_to_df(raw, default_symbol=symbols[0]))
        elif source == "minute_single":
            raw = tf.klines.get(symbols[0], period="1m", count=300, as_dataframe=False)
            df = _normalize_minute(_compact_klines_to_df(raw, default_symbol=symbols[0]))
        else:
            df = pl.DataFrame()
        if not df.is_empty():
            frames.append(df)
    except Exception as e:  # noqa: BLE001
        logger.warning("intraday monitor fetch failed (%s, %d symbols): %s", source, len(symbols), e)
        return pl.DataFrame()
    return pl.concat(frames, how="diagonal_relaxed") if frames else pl.DataFrame()


def fetch_intraday_full_market_burst(
    symbols: list[str],
    capset: CapabilitySet | None,
    *,
    count: int = 300,
) -> tuple[pl.DataFrame, int]:
    """全市场当日分钟K并发脉冲拉取 (盘中增量刷新专用, 不落盘)。

    与 fetch_intraday_monitor_batch 的区别:
    - 监控路径每轮只拉少量标的 (≤ batch 上限, 单请求);
      本函数按 batch_size 把全市场切块后用线程池一次全部打出
      (5546/200 = 28 并发), 配合 >=60s 的固定轮节奏, 任何 60s
      滑动窗口至多一个脉冲 (28 < 48 安全 rpm)。
    - 单块失败不拖垮整轮: 成功块照常返回落盘; 失败块立即单独重试一次,
      仍失败则跳过该块 (本函数每轮拉全天, 下一轮天然自愈)。失败块过多
      (>4, 系统性故障/限流风暴) 时跳过重试, 避免向已过载的服务端加压。

    限流口径: 只用 intraday.batch 独立池 (Cap.INTRADAY_BATCH, Expert 专有),
    不与 kline.minute.batch (盘后分钟同步) 共享配额。
    返回 (当日全市场分钟K, 请求数)。
    """
    if not symbols:
        return (pl.DataFrame(), 0)
    if capset is not None and not capset.has_native(Cap.INTRADAY_BATCH):
        return (pl.DataFrame(), 0)
    limits = capset.limits(Cap.INTRADAY_BATCH) if capset else None
    batch_size = max(1, int(limits.batch) if limits and limits.batch else 200)
    chunks = list(chunked(symbols, batch_size))
    if not chunks:
        return (pl.DataFrame(), 0)

    from concurrent.futures import ThreadPoolExecutor

    tf = get_client()

    def _fetch(chunk: list[str]) -> tuple[list[pl.DataFrame], Exception | None]:
        # 单块独立容错: 异常作为返回值上交而不是抛出, 避免一个块把整轮
        # 已成功的数据一起拖垮 (pool.map 迭代中抛异常会废弃全部已收 frames)
        try:
            raw = tf.klines.intraday_batch(
                chunk, count=count, as_dataframe=False, show_progress=False,
                batch_size=len(chunk),
            )
            seg = _normalize_minute(_compact_klines_to_df(raw))
            return ([seg] if not seg.is_empty() else [], None)
        except Exception as e:
            logger.debug("分钟行情批量拉取失败，共 %s 只", len(chunk), exc_info=True)
            return ([], e)

    frames: list[pl.DataFrame] = []
    failed: list[list[str]] = []
    with ThreadPoolExecutor(max_workers=min(len(chunks), 32)) as pool:
        for chunk, (sub, err) in zip(chunks, pool.map(_fetch, chunks), strict=True):
            if err is not None:
                failed.append(chunk)
            else:
                frames.extend(sub)

    requests = len(chunks)
    if failed:
        if len(failed) > 4:
            missed = sum(len(chunk) for chunk in failed)
            logger.warning(
                "intraday burst: %d/%d chunks failed (%d symbols), systemic — skip retry, next round re-pulls full day",
                len(failed), len(chunks), missed,
            )
        else:
            logger.warning("intraday burst: %d/%d chunks failed, retrying once", len(failed), len(chunks))
            for chunk in failed:
                sub, err = _fetch(chunk)
                requests += 1
                if err is None:
                    frames.extend(sub)
                else:
                    logger.warning(
                        "intraday burst: chunk retry still failed, skip %d symbols this round: %s",
                        len(chunk), err,
                    )
    if not frames:
        return (pl.DataFrame(), requests)
    return (pl.concat(frames, how="diagonal_relaxed"), requests)


def fetch_intraday_universe_increment(
    universe: str = "CN_Equity_A",
    *,
    count: int = 3,
) -> tuple[pl.DataFrame, int]:
    """全市场当日分钟K增量拉取 (盘中稳态轮专用, 不落盘)。

    /v1/klines/intraday/universe: 传 universe ID 一次请求返回全市场每只标的
    最新 count 根分钟K (服务端实测上限 3 根/标的), 替代稳态场景下 28 块并发
    的 intraday.batch 脉冲 (请求量 28→1, 传输量 ~40 倍降)。缺口回补
    (冷启动/长时间断档/全天修复) 仍走 fetch_intraday_full_market_burst。
    返回 (增量分钟K, 请求数); 拉取失败返回空 df 由调用方按失败轮处理。

    as_dataframe=False: raw 的 CompactKlineData 已按列组织 (字段→数组),
    直接用列数组建 polars 帧 — 无 pandas 中转、无逐行转换、无 _resolve_names
    名称解析, 全市场单轮本地转换 ~1.1s → ~0.1s。时区/dtype/列序契约
    复用 _normalize_minute (timestamp→北京墙钟 datetime, 输出 canonical 8 列)。
    """
    tf = get_client()
    try:
        raw = tf.klines.intraday_universe(universe, count=count, as_dataframe=False)
    except Exception as e:
        logger.warning("intraday universe fetch failed (%s): %s", universe, e, exc_info=True)
        return (pl.DataFrame(), 0)
    seg = _compact_klines_to_df(raw)
    if seg.is_empty():
        return (pl.DataFrame(), 0)
    return (_normalize_minute(seg), 1)


def _resolve_full_minute_provider(
    provider_name: str,
) -> tuple[object | None, bool, str | None]:
    """解析全量分钟生效的自定义源。返回 (provider, should_use_tickflow, error_msg):
返回 (provider, should_use_tickflow, error_msg):

    - 明确选择 tickflow → (None, True, None)
    - 自定义源缺少 full_minute 或解析失败 → (None, False, error_msg)
    - 成功 → (provider, False, None)
    """
    if provider_name == "tickflow":
        return (None, True, None)
    from app.data_providers import custom as custom_sources
    try:
        provider = custom_sources.get_provider(provider_name)
        datasets = provider.config.datasets
    except Exception as e:  # noqa: BLE001
        return (None, False, str(e))
    if "full_minute" not in datasets:
        return (None, False, f"provider {provider_name} does not configure full_minute data")
    return (provider, False, None)


def fetch_intraday_custom_batch(
    provider: object,
    provider_name: str,
    symbols: list[str],
) -> tuple[pl.DataFrame, int]:
    """自定义源全量分钟修复轮: 当日窗口全市场批量拉取 (不落盘)。

    provider 契约 (见 docs/plugin-development.md):
    - get_intraday_batch(symbols, count, asset_type) 优先 — 源自管批量端点;
    - 未实现则回退 get_minute(symbols, 当日窗口) — 复用逐标的分钟K机制,
      请求数按 chunk 回调统计。
    帧统一过北京墙钟守卫 (与 _try_custom_minute 同纪律)。
    返回 (当日分钟K, 请求数); 失败返回空 df 由调用方按空轮处理。
    """
    try:
        method = getattr(provider, "get_intraday_batch", None)
        if callable(method):
            df = method(symbols)
            requests = 1
        else:
            counted = {"requests": 0}

            def _count_requests(cur: int, total: int) -> None:
                counted["requests"] = max(counted["requests"], int(total))

            end = cn_now()
            start = end.replace(hour=0, minute=0, second=0, microsecond=0)
            df = provider.get_minute(
                symbols, start_time=start, end_time=end,
                asset_type="stock", freq="1m", on_chunk_done=_count_requests,
            )
            requests = counted["requests"]
    except Exception as e:  # noqa: BLE001
        logger.warning("custom full_minute batch via %s failed: %s", provider_name, e)
        return (pl.DataFrame(), 0)
    try:
        df = _enforce_minute_beijing_wallclock(df, source=provider_name)
    except Exception as e:  # noqa: BLE001
        logger.warning("custom full_minute datetime 契约校验失败 (%s): %s", provider_name, e)
        return (pl.DataFrame(), 0)
    return (df, max(requests, 1))


def fetch_intraday_custom_latest(
    provider: object,
    provider_name: str,
    *,
    count: int = 3,
) -> tuple[pl.DataFrame, int] | None:
    """自定义源全量分钟稳态增量轮 (不落盘)。

    provider 可选实现 get_intraday_latest(symbols=None, count) → 每只标的最新
    count 根分钟K, 尽量单请求/低请求量 (TickFlow 的 intraday.universe 同义)。
    未实现返回 None — 调用方降级为仅修复轮模式。失败返回 (空 df, 0) 按空轮处理。
    """
    method = getattr(provider, "get_intraday_latest", None)
    if not callable(method):
        return None
    try:
        df = method(count=count)
    except Exception as e:  # noqa: BLE001
        logger.warning("custom full_minute latest via %s failed: %s", provider_name, e)
        return (pl.DataFrame(), 0)
    try:
        df = _enforce_minute_beijing_wallclock(df, source=provider_name)
    except Exception as e:  # noqa: BLE001
        logger.warning("custom full_minute datetime 契约校验失败 (%s): %s", provider_name, e)
        return (pl.DataFrame(), 0)
    return (df, 1)


def fetch_minute_single(
    symbol: str,
    trade_date: date,
    asset_type: AssetType = "stock",
    *,
    capset: CapabilitySet,
    raw_basis: bool = False,
) -> pl.DataFrame:
    source = minute_source_stamp()
    key = (source, capset, symbol, trade_date, asset_type, raw_basis)

    def fetch():
        frame = _fetch_minute_single(symbol, trade_date, asset_type, capset=capset, raw_basis=raw_basis)
        if source != minute_source_stamp():
            raise WorkBusyError("分钟数据源配置已变化，请重新加载")
        return frame

    return _single_minute_work.run(key, fetch, ttl_s=2)


def _fetch_minute_single(
    symbol: str, trade_date: date, asset_type: AssetType, *, capset: CapabilitySet, raw_basis: bool,
) -> pl.DataFrame:
    """实时拉取单股单日分钟 K(不写入本地)。

    优先使用当前自定义分钟源。只有明确选择 TickFlow 且具备原生权限时才请求 TickFlow；
    已选自定义源缺少能力或请求失败时 fail-closed，不混用来源。
    """
    from datetime import datetime
    # 北京时间窗口必须带时区: naive datetime 会被 .timestamp() 按服务器本地时区解释,
    # UTC 容器上窗口整体偏移 8 小时, 分时补拉必然为空。
    start_time = datetime(trade_date.year, trade_date.month, trade_date.day, 9, 25, 0, tzinfo=CN_TZ)
    end_time = datetime(trade_date.year, trade_date.month, trade_date.day, 15, 5, 0, tzinfo=CN_TZ)

    # 按用户当前选择的分钟数据源路由，避免无提示跨源。
    df, fallback = _try_custom_minute(
        [symbol], start_time=start_time, end_time=end_time,
        asset_type=asset_type, freq="1m",
    )
    if not fallback:
        # 见 sync_minute_batch 同分支注释: df 在此必非 None。
        return df if df is not None else pl.DataFrame()

    if not capset.has_native(Cap.KLINE_MINUTE_BY_SYMBOL):
        return pl.DataFrame()

    # 单股也使用分钟批量端点，和同步任务共用数据源的请求预算与历史窗口。
    from app.data_providers.tickflow_provider import TickFlowMinuteOptions, TickFlowProvider

    limit = resolve_limit(capset, Cap.KLINE_MINUTE_BATCH)
    provider = TickFlowProvider(
        minute_options=TickFlowMinuteOptions(batch_size=1, rpm=limit.rpm, raw_basis=raw_basis),
    )
    try:
        return provider.get_minute([symbol], start_time, end_time, asset_type=asset_type)
    except ProviderRequestError as e:
        logger.warning("fetch_minute_single(%s, %s) failed: %s", symbol, trade_date, e)
        return pl.DataFrame()


def fetch_adj_factor_single(
    symbol: str, *, asset_type: AssetType = "stock", capset: CapabilitySet | None = None, strict: bool = False,
    start_time: datetime | None = None,
) -> pl.DataFrame:
    """按已配置的数据源获取单标的除权因子，不写入本地。

    返回结构: symbol, trade_date, ex_factor (空 DataFrame 表示无除权事件或拉取失败)。
    与 _apply_adj_factor / compute_enriched 的 factors 参数格式一致。
    """
    provider_name = preferences.get_adj_factor_provider()
    if provider_name != "tickflow":
        from app.data_providers import custom

        if custom.provider_has_dataset(provider_name, "adj_factor"):
            provider = custom.get_provider(provider_name)
            frame = provider.get_adj_factors(
                [symbol], start_time=start_time, end_time=None, asset_type=asset_type,
                **custom.requested_scope_kwargs(provider),
            )
            if not frame.is_empty() or asset_type != "etf":
                _check_factor_symbols(frame, [symbol], asset_type)
                return frame
    if capset is not None and not capset.has_native(Cap.ADJ_FACTOR):
        return pl.DataFrame()
    tf = get_client()
    try:
        window = {"start_time": _datetime_to_ms(_as_beijing(start_time))} if start_time else {}
        raw = tf.klines.ex_factors([symbol], as_dataframe=False, show_progress=False, **window)
    except Exception as e:
        logger.warning("fetch_adj_factor_single(%s) failed: %s", symbol, e)
        if strict:
            raise ProviderRequestError("复权因子获取失败") from e
        return pl.DataFrame()
    frame = _normalize_adj_factor(raw)
    _check_factor_symbols(frame, [symbol], asset_type)
    return frame


def _as_beijing(d: datetime) -> datetime:
    """本地 K 线和除权窗口使用北京墙钟，向 SDK 传毫秒前先补时区。

    naive 值经 _datetime_to_ms 会被 .timestamp() 按服务器本地时区解释, 与同
    窗口另一端的服务器本地时间混用后整体错位 (UTC 容器上错 8 小时)。
    """
    return d if d.tzinfo is not None else d.replace(tzinfo=CN_TZ)


def _latest_minute_datetime(repo: KlineRepository, asset_type: AssetType = "stock") -> datetime | None:
    """本地分钟 K 数据的最新时间 (北京时区)。"""
    try:
        table = "kline_etf_minute" if asset_type == "etf" else "kline_minute"
        res = repo.execute_one(f"SELECT max(datetime) FROM {table}")
        if res and res[0]:
            d = res[0]
            if isinstance(d, datetime):
                return _as_beijing(d)
            return _as_beijing(datetime.fromisoformat(str(d)))
    except Exception:  # noqa: BLE001
        pass
    return None


def _earliest_minute_datetime(repo: KlineRepository, asset_type: AssetType = "stock") -> datetime | None:
    """本地分钟 K 数据的最早时间 (北京时区, 用于向前扩展的起点)。"""
    try:
        table = "kline_etf_minute" if asset_type == "etf" else "kline_minute"
        res = repo.execute_one(f"SELECT min(datetime) FROM {table}")
        if res and res[0]:
            d = res[0]
            if isinstance(d, datetime):
                return _as_beijing(d)
            return _as_beijing(datetime.fromisoformat(str(d)))
    except Exception:  # noqa: BLE001
        pass
    return None


def _cleanup_null_datetime_minute(repo: KlineRepository) -> None:
    """检测并清除 datetime 全为 null 的旧版分钟 K 数据(迁移用)。"""
    minute_dir = repo.store.data_dir / "kline_minute"
    if not minute_dir.exists():
        return
    try:
        row = repo.execute_one(
            "SELECT count(*) AS total, count(datetime) AS non_null FROM kline_minute"
        )
        if row and row[0] > 0 and (row[1] is None or row[1] == 0):
            # 视图可能滞后于刚写入的分区，在写锁内按实际文件确认再清理。
            with repo._write_lock:
                for part in minute_dir.rglob("*.parquet"):
                    times = pl.read_parquet(part, glob=False, columns=["datetime"])["datetime"]
                    if len(times) and times.null_count() == len(times):
                        part.unlink()
    except Exception as e:  # noqa: BLE001
        logger.debug("minute cleanup check failed: %s", e)


def _migrate_symbol_to_date_partition(repo: KlineRepository, minute_table: str = "kline_minute") -> bool:
    """将旧版 symbol= 分区迁移为 date= 分区。迁移完成后删除旧目录。"""
    minute_dir = repo.store.data_dir / minute_table
    if next(minute_dir.glob("symbol=*/*.parquet"), None) is None:
        return False
    with repo._write_lock:
        sources = sorted(minute_dir.glob("symbol=*/*.parquet"))
        frames = []
        for part in sources:
            df = pl.read_parquet(part, glob=False)
            if "datetime" not in df.columns:
                raise ValueError(f"旧分钟分区缺少 datetime: {part.name}")
            symbol = part.parent.name.removeprefix("symbol=")
            df = df.with_columns(
                (pl.col("symbol").fill_null(symbol) if "symbol" in df.columns else pl.lit(symbol)).alias("symbol")
            )
            frames.append(df)
        if not frames:
            return False
        # 全部读入且写入成功才删除源文件。中途失败可以安全重试。
        added = _write_minute_partition(pl.concat(frames, how="diagonal_relaxed"), minute_dir, missing_only=True)
        for part in sources:
            part.unlink()
        for folder in {part.parent for part in sources}:
            if not any(folder.iterdir()):
                folder.rmdir()
        logger.info("minute-K migration done: %d rows added", added)
        return True


def sync_and_persist_minute(
    symbols: list[str],
    repo: KlineRepository,
    capset: CapabilitySet,
    days: int = 5,
    on_chunk_done: Callable[[int, int, str], None] | None = None,
    extend_backward: bool = False,
    force_full_days: bool = False,
    *,
    asset_type: AssetType | None = None,
    repair_date: date | None = None,
    date_range: tuple[date, date] | None = None,
    expected_source: MinuteSourceStamp | None = None,
    on_updated: Callable[[str], None] | None = None,
    audit: MinuteAudit | None = None,
) -> int:
    """同步分钟 K 并存到 Parquet。返回写入行数。

    存储口径由基准标记决定 (services/minute_adjust): 存量未迁移 → SDK adjust=qfq
    前复权 (旧行为); 已迁移 → adjust='none' 原始价落盘, 复权读取时投影。
    使用 start_time / end_time 区间拉取, 确保所有标的覆盖同一时间段。
    on_chunk_done(current, total) 每个 chunk 完成后回调。
    force_full_days=True 时强制回溯 days 自然日 (不增量补, 用于个股补齐历史)。
    repair_date 指定北京时间的单日窗口，只补缺失记录，返回实际新增根数。
    date_range 按北京时间取指定起止日，过滤越界数据后分批合并。
    未指定资产类型时按维表拆分股票/ETF，分别取数、落盘与刷新视图。
    """
    if not symbols:
        return 0
    if date_range is not None and repair_date is not None:
        raise ValueError("指定日期范围与定日补缺须分别执行")
    source_stamp = minute_source_stamp()
    if expected_source is not None and source_stamp != expected_source:
        raise WorkBusyError("分钟数据源配置已变化，请重新补齐")
    if asset_type is None:
        etf_set = repo.get_etf_symbol_set()
        etf_symbols = [symbol for symbol in symbols if symbol in etf_set]
        if etf_symbols:
            stock_symbols = [symbol for symbol in symbols if symbol not in etf_set]
            written = 0
            for asset, group in (("stock", stock_symbols), ("etf", etf_symbols)):
                if group:
                    written += sync_and_persist_minute(
                        group, repo, capset, days=days, on_chunk_done=on_chunk_done,
                        extend_backward=extend_backward, force_full_days=force_full_days,
                        asset_type=asset, repair_date=repair_date, date_range=date_range,
                        expected_source=source_stamp, on_updated=on_updated, audit=audit,
                    )
            return written
        asset_type = "stock"
    if asset_type not in {"stock", "etf"}:
        raise ValueError("分钟落库同步仅支持股票和 ETF")

    minute_table = "kline_etf_minute" if asset_type == "etf" else "kline_minute"
    minute_dir = repo.store.data_dir / minute_table
    if audit is not None:
        audit.folders.add(minute_dir)
    minute_provider = source_stamp.provider
    # 自定义源的能力和请求失败时都 fail-closed；共享能力集可能包含第三方源增补。
    _, fallback, resolve_err = _resolve_minute_provider(minute_provider)
    if resolve_err is not None:
        logger.warning(
            "custom minute provider %s resolution failed at sync_and_persist_minute: %s",
            minute_provider, resolve_err,
        )
        return 0
    if fallback and not capset.has_native(Cap.KLINE_MINUTE_BATCH):
        return 0

    # 迁移:旧版 _normalize_minute 未转换 timestamp→datetime,导致全部 datetime 为 null
    # 检测到后直接清除(这些数据无法使用)
    if asset_type == "stock" and date_range is None:
        if repair_date is None:
            _cleanup_null_datetime_minute(repo)
        # 迁移:旧版按 symbol= 分区转为 date= 分区
        _migrate_symbol_to_date_partition(repo)

    # 窗口两端统一为北京时区: 起止点会与本地分钟 K 的北京墙钟混用, 用服务器
    # 本地时间会让窗口整体错位 (UTC 容器上起点晚于终点, 增量补拉一个请求都发不出)。
    now = cn_now()

    selected_days = (repair_date, repair_date) if repair_date is not None else date_range
    if selected_days is not None:
        start_time, end_time = _minute_date_window(*selected_days, now)
        if end_time <= start_time:
            return 0
    else:
        end_time = now
        calendar_days = days
        last_dt = None
        if extend_backward:
            end_time = _earliest_minute_datetime(repo, asset_type) or now
            calendar_days = int(days * 7 / 5) + (10 if days > 41 else 0)
        elif force_full_days:
            calendar_days = int(days * 7 / 5) + 5
        else:
            last_dt = _latest_minute_datetime(repo, asset_type)
        # 只有追尾增量沿用精确分钟。历史首日从开盘前取，避免继承点击时刻。
        start_time = last_dt or datetime.combine(
            end_time.date() - timedelta(days=calendar_days), clock_time(9, 25), CN_TZ,
        )

    limit = resolve_limit(
        capset,
        Cap.KLINE_MINUTE_BATCH,
        default_batch=100,
        default_rpm=30,
        default_rpm_when_unset=False,
    )

    # 原生流式源每帧立即写盘, 核心不再积累全量;旧源仍保留 get_minute 返回契约。
    # 全量攒内存曾导致 1 年全市场分钟 K OOM 卡死 (3 亿行 / 数十 GB)。
    raw_basis = minute_adjust.minute_basis_is_raw(repo.store.data_dir)
    written = 0
    range_write_started = False

    def check_write_context() -> None:
        if raw_basis != minute_adjust.minute_basis_is_raw(repo.store.data_dir):
            raise WorkBusyError("分钟价格基准已变化，请重新补齐")
        if source_stamp != minute_source_stamp():
            raise WorkBusyError("分钟数据源配置已变化，请重新补齐")

    def _persist(seg_df: pl.DataFrame) -> None:
        nonlocal written, range_write_started
        if date_range is not None or (
            repair_date is not None
            and (asset_type == "etf" or {"open", "high", "low", "close"}.issubset(seg_df.columns))
        ):
            supplied = seg_df.height
            seg_df = _valid_reload_minutes(seg_df, symbols, start_time, end_time)
            if audit is not None:
                audit.rejected += supplied - seg_df.height
            if seg_df.is_empty():
                return
            if date_range is not None and not range_write_started:
                check_write_context()
                range_write_started = True
                # 新建日期分区前迁移旧布局，保留旧分区中未重拉的记录。
                _migrate_symbol_to_date_partition(repo, minute_table)
        elif repair_date is not None:
            seg_df = seg_df.filter(
                pl.col("symbol").is_in(symbols)
                & pl.col("datetime").is_between(start_time.replace(tzinfo=None), end_time.replace(tzinfo=None))
            )
        # 单股自动补齐可能与另一个补齐请求同时写同一日期分区。Windows 不允许
        # 替换仍被另一写入占用的临时文件,因此读-改-写必须复用仓库写锁。
        with repo._write_lock, watchdog.minute_writer(repo._write_lock):
            check_write_context()
            if repair_date is not None:
                written += _write_minute_partition(seg_df, minute_dir, missing_only=True)
            else:
                pending = getattr(repo, "_pending_stock_minutes", None) if asset_type == "stock" else None
                flush_pending = pending is not None and not seg_df.is_empty() and seg_df.select(
                    (pl.col("datetime").dt.date() == pending.day).any(),
                ).item()
                kwargs = {"audit": audit} if audit is not None else {}
                if flush_pending and pending.raw_basis == raw_basis:
                    # 先并入未写盘分钟，再让补拉结果覆盖相同的键，避免延迟写盘回滚补拉。
                    kwargs["buffered"] = pending.bars
                written += _write_minute_partition(seg_df, minute_dir, **kwargs)
                if flush_pending:
                    repo.invalidate_live_minute_cache()

    segment_days = preferences.get_minute_sync_segment_days()
    try:
        sync_minute_batch(
            symbols, start_time=start_time, end_time=end_time,
            batch_size=limit.batch, rpm=limit.rpm,
            on_chunk_done=on_chunk_done,
            segment_trading_days=segment_days,
            on_segment=_persist,
            asset_type=asset_type,
            raw_basis=raw_basis,
        )
    finally:
        # 后续批次失败时，先前已落盘的股票/ETF 分区仍需可查询。
        if written or range_write_started:
            d = repo.store.data_dir
            repo.refresh_view(minute_table, parquet_glob(d / minute_table))
            if on_updated is not None:
                on_updated("minute")

    if written:
        logger.info("minute K synced: %d rows (%d symbols)", written, len(symbols))
    return written


def _minute_date_window(start_day: date, end_day: date, now: datetime) -> tuple[datetime, datetime]:
    start = datetime.combine(start_day, clock_time(9, 25), CN_TZ)
    end = min(datetime.combine(end_day, clock_time(15, 5), CN_TZ), now)
    return start, end


def _valid_reload_minutes(
    frame: pl.DataFrame, symbols: list[str], start: datetime, end: datetime,
) -> pl.DataFrame:
    if frame.is_empty():
        return frame
    required = set(CANONICAL_MINUTE_COLS) - {"amount"}
    if required - set(frame.columns):
        raise ProviderRequestError("分钟数据源缺少必要行情字段")
    timestamp = pl.col("datetime")
    time = timestamp.dt.time()
    # 源在单位/复权换算后可能有浮点尾差。只修正极小的越界，不对价格取整。
    tolerance = 1e-10
    upper = pl.max_horizontal("open", "close")
    lower = pl.min_horizontal("open", "close")
    return frame.filter(
        pl.col("symbol").is_in(symbols)
        & timestamp.is_between(start.replace(tzinfo=None), end.replace(tzinfo=None))
        & (timestamp == timestamp.dt.truncate("1m"))
        & (time.is_between(pl.time(9, 25), pl.time(11, 30)) | time.is_between(pl.time(13), pl.time(15)))
        & pl.all_horizontal(pl.col(c).is_finite() & (pl.col(c) > 0) for c in ("open", "high", "low", "close"))
        & (pl.col("high") + tolerance >= pl.max_horizontal(upper, "low"))
        & (pl.col("low") - tolerance <= lower)
        & pl.col("volume").is_finite()
        & (pl.col("volume") >= 0)
    ).with_columns(
        pl.max_horizontal("high", upper).alias("high"),
        pl.min_horizontal("low", lower).alias("low"),
    ).select(
        *(column for column in CANONICAL_MINUTE_COLS if column in frame.columns and column != "amount"),
        pl.when(pl.col("amount").is_finite() & (pl.col("amount") >= 0)).then(pl.col("amount")).alias("amount")
        if "amount" in frame.columns else pl.lit(None, dtype=pl.Float64).alias("amount"),
    )


def _merge_reloaded_minute_day(existing: pl.DataFrame, incoming: pl.DataFrame) -> tuple[pl.DataFrame, int, int]:
    """只更新源返回且确有变化的分钟，保留缺省成交额和已有扩展列。"""
    if incoming.is_empty():
        return existing, 0, 0
    keys = ["symbol", "datetime"]
    incoming = incoming.unique(subset=keys, keep="last")
    if existing.is_empty():
        return incoming, incoming.height, 0

    existing = existing.with_columns(pl.col("datetime").cast(pl.Datetime("us")))
    values = [column for column in incoming.columns if column not in keys]
    original = existing.join(incoming.select(keys), on=keys, how="semi").unique(subset=keys, keep="last")
    previous = original.select(
        *keys,
        pl.lit(True).alias("_found"),
        *(
            (pl.col(column) if column in original.columns else pl.lit(None)).alias(f"_previous_{column}")
            for column in values
        ),
        *(column for column in original.columns if column not in incoming.columns),
    )
    compared = incoming.join(previous, on=keys, how="left").with_columns(
        pl.coalesce("amount", "_previous_amount").alias("amount")
    )
    changed = compared.filter(
        pl.col("_found").is_null()
        | pl.any_horizontal(pl.col(column).ne_missing(pl.col(f"_previous_{column}")) for column in values)
    )
    if changed.is_empty():
        return existing, 0, 0
    added = changed["_found"].null_count()
    updates = changed.drop("_found", *(f"_previous_{column}" for column in values))
    merged = pl.concat([existing.join(updates.select(keys), on=keys, how="anti"), updates], how="diagonal_relaxed")
    return merged, added, updates.height - added


def reload_minute_day(
    repo: KlineRepository, capset: CapabilitySet, day: date, groups: dict[AssetType, list[str]], *,
    on_chunk_done: Callable[[int, int, str], None], before_write: Callable[[], None],
    on_updated: Callable[[str], None] | None = None,
) -> dict[str, int]:
    """在一次任务内获取指定交易日，完整接收响应后按标的及分钟合并。"""
    from app.services.minute_gaps import estimate_missing_bars

    source = minute_source_stamp()
    _, tickflow, error = _resolve_minute_provider(source.provider)
    if error is not None or (tickflow and not capset.has_native(Cap.KLINE_MINUTE_BATCH)):
        raise ProviderRequestError("当前分钟数据源不可用，请检查数据源配置")
    data_dir = repo.store.data_dir
    raw_basis = minute_adjust.minute_basis_is_raw(data_dir)
    now = cn_now()
    start, end = _minute_date_window(day, day, now)
    limit = resolve_limit(capset, Cap.KLINE_MINUTE_BATCH, default_batch=100, default_rpm=30,
                          default_rpm_when_unset=False)
    frames_by_table: dict[str, tuple[list[str], pl.DataFrame]] = {}
    rejected = 0

    for index, (asset_type, symbols) in enumerate(groups.items()):
        table = "kline_etf_minute" if asset_type == "etf" else "kline_minute"
        frames: list[pl.DataFrame] = []

        def collect(frame: pl.DataFrame, *, selected=symbols, collected=frames) -> None:
            nonlocal rejected
            valid = _valid_reload_minutes(frame, selected, start, end)
            rejected += frame.height - valid.height
            if not valid.is_empty():
                collected.append(valid)

        def progress(done: int, total: int, _label: str, *, group_index=index) -> None:
            percent = int((group_index + min(done / max(total, 1), 1)) / len(groups) * 100)
            on_chunk_done(percent, 100, day.isoformat())

        if end > start:
            sync_minute_batch(
                symbols, start_time=start, end_time=end, batch_size=limit.batch, rpm=limit.rpm,
                on_chunk_done=progress, on_segment=collect, asset_type=asset_type, raw_basis=raw_basis,
            )
        incoming = pl.concat(frames, how="diagonal_relaxed") if frames else pl.DataFrame()
        frames_by_table[table] = symbols, incoming

    added = updated = received = missing = 0
    touched_tables: set[str] = set()

    def check_context() -> None:
        if source != minute_source_stamp() or raw_basis != minute_adjust.minute_basis_is_raw(data_dir):
            raise WorkBusyError("分钟数据源或价格基准已变化，请重新拉取")

    try:
        for table, (_, incoming) in frames_by_table.items():
            # 新建日期分区前接入原有迁移，否则直读日期分区会遮住旧分区同日数据。
            if not incoming.is_empty() and next((data_dir / table).glob("symbol=*/*.parquet"), None) is not None:
                before_write()
                check_context()
                if _migrate_symbol_to_date_partition(repo, table):
                    touched_tables.add(table)
        with repo._write_lock:
            before_write()
            check_context()
            for table, (symbols, incoming) in frames_by_table.items():
                path = data_dir / table / f"date={day}" / "part.parquet"
                existing = pl.read_parquet(path, glob=False) if path.exists() else pl.DataFrame()
                merged, inserted, replaced = _merge_reloaded_minute_day(existing, incoming)
                if inserted or replaced:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    _atomic_write_parquet(merged.sort(["symbol", "datetime"]), path)
                    touched_tables.add(table)
                added += inserted
                updated += replaced
                if not incoming.is_empty():
                    received += incoming.n_unique(subset=["symbol", "datetime"])
                missing += estimate_missing_bars(merged, day, symbols, now)
    finally:
        for table in sorted(touched_tables):
            repo.refresh_view(table, parquet_glob(data_dir / table))
        if touched_tables and on_updated is not None:
            on_updated("minute")

    return {
        "minute_rows": added + updated, "minute_added": added, "minute_updated": updated,
        "minute_received": received, "minute_missing": missing,
        **({"minute_rejected": rejected} if rejected else {}),
    }
