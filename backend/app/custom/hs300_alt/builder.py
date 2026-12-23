"""HS300 另类因子 (v9 PIT) 增量构建与公共事件缓存更新引擎。

复用 ``scripts/build_alt_factor_data.py`` 的 109 个 PIT 字段定义与计算函数，
保持 ``scripts/build_alt_factor_data.py`` 原始字节与审计指纹不变，同时提供：
- 面向 ``ExtCollector`` 与 ``daily_pipeline`` 的按交易日增量构建（自动补齐缺失分区）；
- 历史 HS300 样本与官方最新 ``hs300/current_members.json`` 成分股的并集覆盖；
- 龙虎榜 (``r43_lhb``) 与两融明细 (``r50_margin``) 的安全增量公开缓存刷新（严格 ``< target_date``，外网异常软降级不阻断日线与既有缓存计算）。
"""
from __future__ import annotations

import calendar
import importlib.util
import logging
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from stat import S_ISREG
from typing import Any

import polars as pl

from app.config import _resource_root
from app.data_quality.kline_partitions import NON_TRADING_DAY_PARTITIONS
from app.factors import ext_factors
from app.hs300 import current
from app.parquet import scan_enriched_parquet
from app.services.ext_data import ExtConfig, ExtConfigStore, ExtField, PullConfig
from app.services.fs_utils import atomic_write_parquet

logger = logging.getLogger(__name__)

ALT_CONFIG_ID = "alt_hs300"
COLLECTOR_ID = "hs300_alt.daily_v9"
DEFAULT_LOOKBACK_BARS = 180

_BUILD_LOCK = threading.RLock()
_ALT_MODULE: Any = None


def _load_alt_script():
    global _ALT_MODULE
    with _BUILD_LOCK:
        if _ALT_MODULE is not None:
            return _ALT_MODULE
        # 源码、Docker 和 frozen 的只读资源根分别是仓库根、/ 和 _MEIPASS。
        path = _resource_root() / "scripts" / "build_alt_factor_data.py"
        spec = importlib.util.spec_from_file_location("_hs300_alt_v9_script", path)
        if not path.is_file() or spec is None or spec.loader is None:
            raise FileNotFoundError("未找到 scripts/build_alt_factor_data.py，无法构建 alt_hs300 因子")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _ALT_MODULE = mod
        return mod


_BUILTIN_FUNDAMENTAL_DUPLICATES = frozenset({"inventory_turnover_ttm", "receivable_turnover_ttm"})


def alt_fields() -> list[ExtField]:
    mod = _load_alt_script()
    return [
        ExtField(f.name, f.dtype, f.label)
        for f in mod.FIELDS
        if f.name not in _BUILTIN_FUNDAMENTAL_DUPLICATES
    ]


def build_default_alt_config() -> ExtConfig:
    return ExtConfig(
        id=ALT_CONFIG_ID,
        label="HS300另类因子",
        mode="timeseries",
        fields=alt_fields(),
        description=(
            "HS300 v9 PIT 另类与质量风险因子时序表：覆盖股息收益率、基金低拥挤、"
            "前十大流通股东变动、龙虎榜机构净买与活跃日频次、融券低拥挤(修复沪市历史流通股本除权分母)、"
            "特质波动率(20/40/60日)、波动率稳定性、Corwin-Schultz买卖价差、趋势效率、宏观利差与情绪等 109 项指标；"
            "随盘后日线管道与每日 15:45 扩展任务自动增量更新。"
        ),
        pull=PullConfig(
            url="",
            collector=COLLECTOR_ID,
            enabled=True,
            schedule_time="15:45",
            schedule_period="daily",
            schedule_trading_only=True,
            timeout_seconds=180,
        ),
    )


def ensure_hs300_alt_config(data_dir: Path) -> ExtConfig:
    """确保 alt_hs300 扩展配置已注册并绑定 hs300_alt.daily_v9 自动增量采集器。"""
    store = ExtConfigStore(data_dir)
    existing = store.get(ALT_CONFIG_ID)
    default_cfg = build_default_alt_config()
    if existing is None:
        store.upsert(default_cfg)
        ext_factors.ensure_synced(data_dir)
        return default_cfg
    updated = False
    has_frozen_audits = (Path(data_dir) / "factor_research" / "audits").is_dir()
    existing_names = [f.name for f in existing.fields]
    default_names = [f.name for f in default_cfg.fields]
    if existing_names != default_names and not has_frozen_audits:
        existing.fields = default_cfg.fields
        updated = True
    if existing.pull is None or not getattr(existing.pull, "collector", None):
        existing.pull = default_cfg.pull
        updated = True
    if updated:
        store.upsert(existing)
    ext_factors.ensure_synced(data_dir)
    return existing


@contextmanager
def _bypass_broken_local_proxy():
    """临时隔离失效的本地代理环境变量，避免 AkShare 直连东财/上交所时因死代理报错。"""
    keys = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
    saved = {k: os.environ.get(k) for k in keys if k in os.environ}
    has_loopback = any(
        v and ("127.0.0.1" in v or "localhost" in v)
        for v in saved.values()
    )
    if not has_loopback:
        yield
        return
    try:
        for k in saved:
            os.environ.pop(k, None)
        yield
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


def _normalize_margin_raw(
    raw_df: Any,
    snapshot_day: date,
    exchange: str,
    code_to_symbol: dict[str, str],
) -> pl.DataFrame:
    schema = {
        "symbol": pl.Utf8,
        "snapshot_date": pl.Date,
        "exchange": pl.Utf8,
        "margin_balance": pl.Float64,
        "financing_buy": pl.Float64,
        "financing_repay": pl.Float64,
        "short_qty": pl.Float64,
    }
    if raw_df is None or len(raw_df) == 0:
        return pl.DataFrame(schema=schema)
    if exchange == "sse":
        col_map = {
            "标的证券代码": "code",
            "融资余额": "margin_balance",
            "融资买入额": "financing_buy",
            "融资偿还额": "financing_repay",
            "融券余量": "short_qty",
        }
    else:
        col_map = {
            "证券代码": "code",
            "融资余额": "margin_balance",
            "融资买入额": "financing_buy",
            "融券余量": "short_qty",
        }
    available = {c: name for c, name in col_map.items() if c in raw_df.columns}
    if not {"code", "margin_balance", "short_qty"} <= set(available.values()):
        return pl.DataFrame(schema=schema)
    frame = pl.from_pandas(raw_df[list(available)].copy()).rename(available)
    code = frame["code"].cast(pl.Utf8).str.extract(r"(\d{6})", 1).str.zfill(6)
    frame = (
        frame.with_columns([
            code.alias("_code6"),
            pl.lit(snapshot_day).cast(pl.Date).alias("snapshot_date"),
            pl.lit(exchange).cast(pl.Utf8).alias("exchange"),
            *[
                pl.col(c).cast(pl.Float64, strict=False)
                for c in ("margin_balance", "financing_buy", "financing_repay", "short_qty")
                if c in frame.columns
            ],
        ])
        .with_columns(
            pl.col("_code6")
            .replace_strict(code_to_symbol, default=None, return_dtype=pl.Utf8)
            .alias("symbol")
        )
        .filter(pl.col("symbol").is_not_null())
    )
    for col, dtype in schema.items():
        if col not in frame.columns:
            frame = frame.with_columns(pl.lit(None, dtype=dtype).alias(col))
    return frame.select(list(schema)).unique(subset=["symbol", "snapshot_date"], keep="last").sort("symbol")


def _sanitize_existing_margin_dir(margin_dir: Path, code_to_symbol: dict[str, str]) -> None:
    """归一化可完整识别的历史转储。无法解析或映射不全时保留原文件。"""
    if not margin_dir.exists():
        return
    for path in sorted(margin_dir.glob("*.parquet")):
        if path.name.startswith("."):
            continue
        try:
            schema_names = set(pl.read_parquet(path, n_rows=0).columns)
        except Exception:  # noqa: BLE001
            continue
        if {"symbol", "snapshot_date", "margin_balance", "short_qty"} <= schema_names:
            continue
        stem = path.stem
        parts = stem.split("_", 1)
        if len(parts) != 2 or parts[0] not in {"sse", "szse"}:
            continue
        try:
            snap_day = date.fromisoformat(parts[1])
            raw_pd = pl.read_parquet(path).to_pandas()
            norm = _normalize_margin_raw(raw_pd, snap_day, parts[0], code_to_symbol)
            if not norm.is_empty() and norm.height == len(raw_pd):
                atomic_write_parquet(norm, path)
            else:
                logger.warning("r50_margin 字段或代码映射不完整，保留原文件 %s", path.name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("r50_margin 转换失败，保留原文件 %s: %s", path.name, exc)


def refresh_public_alt_caches(
    data_dir: Path,
    *,
    as_of: date,
    enriched_dates: list[date],
    symbols: list[str],
) -> list[str]:
    """增量刷新 r43_lhb 与 r50_margin 公开缓存（严格使用 < as_of 的历史公告日，保证 PIT 无未来泄漏）。"""
    partial_errors: list[str] = []
    cutoff = as_of - timedelta(days=1)
    prior_dates = [d for d in enriched_dates if d <= cutoff]
    if not prior_dates:
        return partial_errors

    code_to_symbol = {str(sym)[:6]: str(sym) for sym in symbols if len(str(sym)) >= 6}
    inst_path = data_dir / "instruments" / "instruments.parquet"
    if inst_path.exists():
        try:
            inst = pl.read_parquet(inst_path, columns=["symbol", "code"])
            for sym, code in zip(inst["symbol"].to_list(), inst["code"].to_list(), strict=False):
                if sym in symbols and code:
                    code_to_symbol[str(code).zfill(6)] = str(sym)
        except Exception:  # noqa: BLE001
            pass

    margin_dir = data_dir / "research" / "r50_margin"
    _sanitize_existing_margin_dir(margin_dir, code_to_symbol)

    try:
        import akshare as ak
    except Exception as exc:  # noqa: BLE001
        partial_errors.append(f"akshare unavailable: {exc}")
        return partial_errors

    with _bypass_broken_local_proxy():
        # 1. 增量更新龙虎榜 (r43_lhb): 仅拉取缺失月份或当月截至 cutoff 的记录
        lhb_dir = data_dir / "research" / "r43_lhb"
        if lhb_dir.exists():
            months_to_check: list[tuple[int, int]] = []
            prev_month = (cutoff.replace(day=1) - timedelta(days=1))
            for ym in {(prev_month.year, prev_month.month), (cutoff.year, cutoff.month)}:
                months_to_check.append(ym)
            for year, month in sorted(set(months_to_check)):
                start_s = f"{year:04d}{month:02d}01"
                last_dom = calendar.monthrange(year, month)[1]
                end_day = min(date(year, month, last_dom), cutoff)
                if end_day < date(year, month, 1):
                    continue
                end_s = end_day.strftime("%Y%m%d")
                is_current_month = (year, month) == (cutoff.year, cutoff.month)
                for prefix, fn in (
                    ("detail", lambda s=start_s, e=end_s: ak.stock_lhb_detail_em(start_date=s, end_date=e)),
                    ("jgmm", lambda s=start_s, e=end_s: ak.stock_lhb_jgmmtj_em(start_date=s, end_date=e)),
                ):
                    target = lhb_dir / f"{prefix}_{year:04d}-{month:02d}.parquet"
                    if target.exists() and target.stat().st_size > 0 and not is_current_month:
                        continue
                    if target.exists() and is_current_month:
                        try:
                            mtime_age_hours = (time.time() - target.stat().st_mtime) / 3600.0
                            date_col = "上榜日" if prefix == "detail" else "上榜日期"
                            existing_df = pl.read_parquet(target)
                            max_d = existing_df[date_col].cast(pl.Date, strict=False).max() if date_col in existing_df.columns else None
                            if (max_d is not None and max_d >= prior_dates[-1]) or mtime_age_hours < 6.0:
                                continue
                        except Exception:  # noqa: BLE001
                            pass
                    try:
                        pdf = fn()
                        if pdf is not None and len(pdf) > 0:
                            atomic_write_parquet(pl.from_pandas(pdf), target)
                    except Exception as exc:  # noqa: BLE001
                        partial_errors.append(f"lhb {prefix} {year}-{month:02d}: {type(exc).__name__}")

        # 2. 增量更新两融快照 (r50_margin): 确保最新有效快照距 as_of 不超过 20 天 (远小于 45 天过期锁)
        if margin_dir.exists():
            latest_snap: date | None = None
            for path in sorted(margin_dir.glob("*.parquet")):
                if path.name.startswith("."):
                    continue
                try:
                    s_max = pl.read_parquet(path, columns=["snapshot_date"])["snapshot_date"].max()
                    if isinstance(s_max, date) and (latest_snap is None or s_max > latest_snap):
                        latest_snap = s_max
                except Exception:  # noqa: BLE001
                    continue
            snap_target = prior_dates[-1]
            if latest_snap is None or (as_of - latest_snap).days > 14:
                for exchange, fn in (
                    ("sse", ak.stock_margin_detail_sse),
                    ("szse", ak.stock_margin_detail_szse),
                ):
                    out_path = margin_dir / f"{exchange}_{snap_target.isoformat()}.parquet"
                    if out_path.exists() and out_path.stat().st_size > 0:
                        continue
                    try:
                        raw_pd = fn(date=snap_target.strftime("%Y%m%d"))
                        norm = _normalize_margin_raw(raw_pd, snap_target, exchange, code_to_symbol)
                        if not norm.is_empty():
                            atomic_write_parquet(norm, out_path)
                    except Exception as exc:  # noqa: BLE001
                        partial_errors.append(f"margin {exchange} {snap_target}: {type(exc).__name__}")

    return partial_errors


def _alt_timeseries_dir(data_dir: Path) -> Path:
    # 与 ext_factors 的读取优先级一致，预览和正式采集都不混用两套分区。
    live = data_dir / "ext_data" / "alt_hs300_v9_live" / "timeseries"
    if live.is_dir() and any(live.glob("date=*/part.parquet")):
        return live
    return data_dir / "ext_data" / ALT_CONFIG_ID / "timeseries"


@lru_cache(maxsize=8192)
def _usable_partition(path: Path, _signature: tuple[int, int, int, int], enriched: bool) -> bool:
    # 仅缓存页脚检查结果。原子替换或就地重写会改变文件签名。
    import pyarrow.parquet as pq

    try:
        metadata = pq.read_metadata(path)
    except ValueError:
        return False
    columns = set(metadata.schema.names)
    if metadata.num_rows == 0 or "symbol" not in columns:
        return False
    return "close" in columns if enriched else bool(columns - {"symbol", "date"})


def _partition_dates(directory: Path, *, enriched: bool, up_to: date | None = None) -> set[date]:
    """忽略残缺分区及非交易日残留，避免抬高可用行情日期或扩展同步水位。"""
    excluded = {entry.date for entry in NON_TRADING_DAY_PARTITIONS}
    dates: set[date] = set()
    for path in directory.glob("date=*/part.parquet"):
        try:
            day = date.fromisoformat(path.parent.name[5:])
        except ValueError:
            continue
        if day.weekday() >= 5 or day in excluded or path.parent.name != f"date={day.isoformat()}":
            continue
        if up_to is not None and day > up_to:
            continue
        try:
            stat = path.stat()
            signature = (stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            if S_ISREG(stat.st_mode) and _usable_partition(path, signature, enriched):
                dates.add(day)
        except FileNotFoundError:
            continue
    return dates


def _resolve_enriched_dates(data_dir: Path, up_to: date | None = None) -> list[date]:
    return sorted(_partition_dates(data_dir / "kline_daily_enriched", enriched=True, up_to=up_to))


def _resolve_alt_symbols(data_dir: Path, *, coverage: dict[str, Any] | None = None) -> list[str]:
    members = current.load_current_members(cache_path=data_dir / "hs300" / "current_members.json")
    official = set(members.symbols)
    symbols: set[str] = set()
    r87_dir = data_dir / "research" / "r87_sina_holder_full"
    if r87_dir.exists():
        symbols.update(
            p.stem for p in r87_dir.glob("*.parquet")
            if p.is_file() and not p.name.startswith(".")
        )
    r163_dir = data_dir / "research" / "r163_holder_batch"
    if r163_dir.exists():
        for p in sorted(r163_dir.glob("*.parquet")):
            if p.name.startswith("."):
                continue
            try:
                symbols.update(pl.read_parquet(p, columns=["symbol"])["symbol"].drop_nulls().to_list())
            except Exception:  # noqa: BLE001
                continue
    extras = {
        s for s in symbols - official
        if isinstance(s, str) and re.fullmatch(r"[0-9]{6}\.(?:SH|SZ|BJ)", s)
    }
    if coverage is not None:
        coverage.update(
            members_as_of=members.as_of,
            members_source=members.source,
            research_extra_symbols=sorted(extras),
        )
    return sorted(official | extras)


def _safe_join_symbol_date(
    base: pl.DataFrame,
    label: str,
    fn,
    partial_errors: list[str],
) -> pl.DataFrame:
    try:
        frame = fn()
        if frame is not None and not frame.is_empty() and {"symbol", "date"} <= set(frame.columns):
            new_cols = [c for c in frame.columns if c not in base.columns or c in {"symbol", "date"}]
            if len(new_cols) > 2:
                return base.join(frame.select(new_cols), on=["symbol", "date"], how="left")
    except Exception as exc:  # noqa: BLE001
        logger.info("hs300_alt optional block %s skipped: %s", label, exc)
        partial_errors.append(f"{label}: {type(exc).__name__}")
    return base


def _safe_join_date(
    base: pl.DataFrame,
    label: str,
    fn,
    partial_errors: list[str],
) -> pl.DataFrame:
    try:
        frame = fn()
        if frame is not None and not frame.is_empty() and "date" in frame.columns:
            new_cols = [c for c in frame.columns if c not in base.columns or c == "date"]
            if len(new_cols) > 1:
                return base.join(frame.select(new_cols), on="date", how="left")
    except Exception as exc:  # noqa: BLE001
        logger.info("hs300_alt optional market block %s skipped: %s", label, exc)
        partial_errors.append(f"{label}: {type(exc).__name__}")
    return base


def compute_alt_hs300_window(
    data_dir: Path,
    *,
    all_dates: list[date],
    target_dates: list[date],
    symbols: list[str],
    lookback_bars: int = DEFAULT_LOOKBACK_BARS,
) -> tuple[pl.DataFrame, list[str]]:
    """在指定滚动窗口上计算 v9 PIT alt_hs300 面板，仅返回 target_dates 的行。"""
    mod = _load_alt_script()
    partial_errors: list[str] = []
    if not target_dates or not symbols:
        return pl.DataFrame(), partial_errors

    first_target = min(target_dates)
    try:
        first_idx = all_dates.index(first_target)
    except ValueError:
        first_idx = 0
    window_dates = all_dates[max(0, first_idx - lookback_bars) :]

    with _BUILD_LOCK:
        prev_data = mod.DATA
        mod.DATA = Path(data_dir)
        try:
            inst_path = Path(data_dir) / "instruments" / "instruments.parquet"
            instruments = (
                pl.read_parquet(inst_path)
                if inst_path.exists()
                else pl.DataFrame(
                    {"symbol": symbols, "code": [s[:6] for s in symbols], "float_shares": [None] * len(symbols)},
                    schema={"symbol": pl.String, "code": pl.String, "float_shares": pl.Float64},
                )
            )
            # 保持研究脚本 _prices 的投影和排序，只打开此次窗口内已校验的分区。
            price_paths = [
                mod.DATA / "kline_daily_enriched" / f"date={d.isoformat()}" / "part.parquet"
                for d in window_dates
            ]
            prices = (
                scan_enriched_parquet(price_paths, glob=False, hive_partitioning=False)
                .filter(pl.col("symbol").is_in(symbols) & pl.col("date").is_in(window_dates))
                .select(["symbol", "date", "close", "raw_close", "high", "low"])
                .collect()
                .sort(["symbol", "date"])
            )
            base = mod._calendar_frame(window_dates, symbols)

            symbol_blocks = [
                ("holder", lambda: mod._holder_daily(window_dates, symbols)),
                ("dividend", lambda: mod._dividend_daily(window_dates, symbols)),
                ("insider", lambda: mod._insider_daily(window_dates, symbols)),
                ("holder_trade", lambda: mod._holder_net_buy_daily(window_dates, symbols)),
                ("fund_holding", lambda: mod._fund_holding_daily(window_dates, symbols, instruments)),
                ("lhb", lambda: mod._lhb_daily(window_dates, symbols)),
                ("pledge", lambda: mod._pledge_daily(window_dates, symbols)),
                ("repurchase", lambda: mod._repurchase_daily(window_dates, symbols)),
                ("block_trade", lambda: mod._block_trade_daily(window_dates, symbols)),
                ("analyst", lambda: mod._analyst_daily(window_dates, symbols)),
                ("forecast", lambda: mod._forecast_daily(window_dates, symbols)),
                ("express", lambda: mod._express_daily(window_dates, symbols)),
                ("industry", lambda: mod._industry_daily(window_dates, symbols)),
                ("mainline", lambda: mod._mainline_daily(window_dates, symbols)),
                ("margin", lambda: mod._margin_daily(window_dates, symbols)),
                ("short_ratio", lambda: mod._short_ratio_daily(window_dates, symbols)),
                ("goodwill", lambda: mod._goodwill_daily(window_dates, symbols)),
                ("equity_supply", lambda: mod._equity_supply_daily(window_dates, symbols)),
                ("prices", lambda: prices),
                ("idio_vol", lambda: mod._idio_vol_daily(prices)),
                ("price_delay", lambda: mod._price_delay_daily(prices)),
                ("cs_spread", lambda: mod._corwin_schultz_spread_frame(prices)),
                ("vol_of_vol", lambda: mod._vol_of_vol_daily(prices)),
                ("market_down_beta", lambda: mod._market_down_beta_daily(prices)),
                ("beta_asymmetry", lambda: mod._beta_asymmetry_daily(prices)),
                ("trend_efficiency", lambda: mod._trend_efficiency_frame(prices)),
                ("risk_adjusted_momentum", lambda: mod._risk_adjusted_momentum_frame(prices)),
                ("financial_turnover", lambda: mod._financial_turnover_daily(window_dates, symbols)),
                ("cash_flow_stability", lambda: mod._cash_flow_stability_daily(window_dates, symbols)),
                ("ocf_margin", lambda: mod._ocf_margin_4q_daily(window_dates, symbols)),
                ("cash_to_assets", lambda: mod._cash_to_assets_daily(window_dates, symbols)),
                ("net_financing", lambda: mod._net_financing_4q_daily(window_dates, symbols)),
                ("sga_ratio", lambda: mod._sga_ratio_4q_daily(window_dates, symbols)),
                ("management_expense_ratio", lambda: mod._management_expense_ratio_4q_daily(window_dates, symbols)),
                ("gross_margin_stability", lambda: mod._gross_margin_stability_4q_daily(window_dates, symbols)),
                ("gross_margin_yoy_improvement", lambda: mod._gross_margin_yoy_improvement_q_daily(window_dates, symbols)),
                ("sga_stability", lambda: mod._sga_ratio_stability_4q_daily(window_dates, symbols)),
            ]
            for label, fn in symbol_blocks:
                base = _safe_join_symbol_date(base, label, fn, partial_errors)
            prices = None
            from app.services.memory_budget import is_low_memory_budget, trim_native_heap

            if is_low_memory_budget():
                trim_native_heap()

            try:
                from app.services.industry_map import load_industry_l1

                industry_snapshot = load_industry_l1(data_dir).select(["symbol", "industry_l1"])
                if "sga_ratio_4q_low" in base.columns:
                    sga_neutral = mod._sga_ratio_4q_industry_neutral_frame(
                        base.join(industry_snapshot, on="symbol", how="left")
                    )
                    base = _safe_join_symbol_date(base, "sga_industry_neutral", lambda: sga_neutral, partial_errors)
            except Exception as exc:  # noqa: BLE001
                partial_errors.append(f"sga_industry_neutral: {type(exc).__name__}")

            # 市场级扩张 z-score 序列使用完整 all_dates 保证历史分位锚定一致，最后裁剪到 target_dates
            market_blocks = [
                ("erp", lambda: mod._erp_daily(all_dates)),
                ("macro", lambda: mod._macro_daily(all_dates)),
                ("emotion", lambda: mod._emotion_daily(all_dates)),
                ("etf_flow", lambda: mod._etf_flow_daily(all_dates)),
                ("qvix", lambda: mod._qvix_daily(all_dates)),
                ("macro_extra", lambda: mod._macro_extra_daily(all_dates)),
                ("regime_extra", lambda: mod._regime_extra_daily(all_dates)),
                ("northbound", lambda: mod._northbound_daily(all_dates)),
                ("if_position", lambda: mod._if_position_daily(all_dates)),
                ("bond_momentum", lambda: mod._bond_momentum_daily(all_dates)),
                ("ah_premium", lambda: mod._ah_premium_daily(all_dates)),
                ("hk_risk", lambda: mod._hk_risk_daily(all_dates)),
                ("margin_safety", lambda: mod._margin_safety_daily(all_dates)),
                ("breadth", lambda: mod._breadth_daily(all_dates)),
                ("shibor_tightness", lambda: mod._shibor_tightness_daily(all_dates)),
                ("concentration", lambda: mod._concentration_daily(all_dates)),
                ("turnover_level", lambda: mod._turnover_level_daily(all_dates)),
                ("turnover_extended", lambda: mod._turnover_extended_daily(all_dates)),
                ("market_skew", lambda: mod._market_skew_daily(all_dates)),
            ]
            for label, fn in market_blocks:
                base = _safe_join_date(base, label, fn, partial_errors)

            base = mod._fill_lhb_nulls_on_active_bars(base)
            if "raw_close" in base.columns and "dividend_ttm_cash" in base.columns:
                base = base.with_columns(
                    pl.when((pl.col("raw_close") > 0) & pl.col("dividend_ttm_cash").is_not_null())
                    .then(pl.col("dividend_ttm_cash") / pl.col("raw_close"))
                    .otherwise(None)
                    .alias("dividend_yield")
                )
            fill_zero_cols = [
                name
                for name in (
                    "repurchase_event_60d",
                    "block_trade_ratio_20d_low",
                    "block_premium_20d",
                    "forecast_surprise_60d",
                    "express_surprise_60d",
                    "mainline_top1_flag",
                    "mainline_strength",
                    "mainline_leader_flag",
                )
                if name in base.columns
            ]
            if fill_zero_cols:
                base = base.with_columns([pl.col(name).fill_null(0.0) for name in fill_zero_cols])

            all_script_fields = [f.name for f in mod.FIELDS]
            missing_fields = [
                pl.lit(None, dtype=pl.Float64).alias(name)
                for name in all_script_fields
                if name not in base.columns
            ]
            if missing_fields:
                base = base.with_columns(missing_fields)

            result = (
                base.filter(pl.col("date").is_in(target_dates))
                .select(["symbol", "date", *all_script_fields])
                .sort(["date", "symbol"])
                .rechunk()
            )
            del base
            if is_low_memory_budget():
                trim_native_heap()
            return result, partial_errors
        finally:
            mod.DATA = prev_data


def sync_hs300_alt_incremental(
    data_dir: Path,
    *,
    target_date: date | None = None,
    force_target_date: bool = False,
    refresh_online: bool = True,
    lookback_bars: int = DEFAULT_LOOKBACK_BARS,
) -> dict[str, Any]:
    """增量补齐 alt_hs300 缺失的交易日分区，并同步刷新扩展因子缓存。"""
    root = Path(data_dir)
    ensure_hs300_alt_config(root)
    primary_dir = _alt_timeseries_dir(root)
    existing_dates = _partition_dates(primary_dir, enriched=False)
    latest = max(existing_dates, default=None)
    enriched_dates = _resolve_enriched_dates(root, up_to=target_date)
    if not enriched_dates:
        return {
            "written_days": 0,
            "written_dates": [],
            "latest_date": latest.isoformat() if latest else None,
            "skipped_reason": "本地缺少 kline_daily_enriched 分区，请先同步日K数据",
            "partial_errors": [],
        }

    if existing_dates:
        # 以首次构建的覆盖起点为界，续建时同时补齐中间缺口和尾部新增日。
        start = min(existing_dates)
        missing_dates = [d for d in enriched_dates if d >= start and d not in existing_dates]
    else:
        # 空表首次增量默认构建最近 60 个交易日，避免无预置缓存时一次性扫描数年阻塞在线请求
        missing_dates = enriched_dates[-60:]

    if (
        target_date is not None
        and force_target_date
        and target_date in enriched_dates
        and target_date not in missing_dates
    ):
        missing_dates = sorted({*missing_dates, target_date})

    if not missing_dates:
        return {
            "written_days": 0,
            "written_dates": [],
            "latest_date": latest.isoformat() if latest else None,
            "skipped_reason": None,
            "partial_errors": [],
        }

    from app.services.heavy_job_limiter import shared_heavy_job_limiter
    from app.services.memory_budget import trim_native_heap

    written_dates: list[str] = []
    with shared_heavy_job_limiter.slot("normal"):
        try:
            coverage: dict[str, Any] = {}
            symbols = _resolve_alt_symbols(root, coverage=coverage)
            online_errors: list[str] = []
            if refresh_online and (latest is None or missing_dates[-1] >= latest):
                online_errors = refresh_public_alt_caches(
                    root,
                    as_of=max(missing_dates),
                    enriched_dates=enriched_dates,
                    symbols=symbols,
                )

            panel, calc_errors = compute_alt_hs300_window(
                root,
                all_dates=[d for d in enriched_dates if d <= missing_dates[-1]],
                target_dates=missing_dates,
                symbols=symbols,
                lookback_bars=lookback_bars,
            )
            target_cols = ["symbol", *[f.name for f in alt_fields()]]
            if existing_dates:
                sample_day = max(existing_dates)
                sample_path = primary_dir / f"date={sample_day.isoformat()}" / "part.parquet"
                try:
                    existing_cols = pl.read_parquet(sample_path, n_rows=0).columns
                    if existing_cols and "symbol" in existing_cols:
                        target_cols = [c for c in existing_cols if c != "date"]
                except Exception:  # noqa: BLE001
                    pass

            if not panel.is_empty():
                for part in panel.partition_by("date", maintain_order=True):
                    day: date = part["date"][0]
                    payload = part.drop("date")
                    extra_missing = [
                        pl.lit(None, dtype=pl.Float64).alias(c)
                        for c in target_cols
                        if c not in payload.columns
                    ]
                    if extra_missing:
                        payload = payload.with_columns(extra_missing)
                    payload = payload.select(target_cols)
                    out_file = primary_dir / f"date={day.isoformat()}" / "part.parquet"
                    out_file.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write_parquet(payload, out_file)
                    written_dates.append(day.isoformat())
                    latest = max(latest, day) if latest else day
            del panel
        finally:
            if written_dates:
                ext_factors.invalidate_ext_caches(root, keep_strategy_cache=True)
            trim_native_heap()

    ext_factors.ensure_synced(root)
    latest_final = latest.isoformat() if latest else None
    if latest_final:
        try:
            from app.custom.hs300_alt.seeds import refresh_seeded_candidate_end_dates

            refresh_seeded_candidate_end_dates(root, latest_final)
        except Exception as exc:  # noqa: BLE001
            logger.debug("候选方案日期推进跳过: %s", exc)
    return {
        "written_days": len(written_dates),
        "written_dates": written_dates,
        "latest_date": latest_final,
        "symbols": len(symbols),
        **coverage,
        "skipped_reason": None,
        "partial_errors": [*online_errors, *calc_errors],
    }
