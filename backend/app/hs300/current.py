"""当前沪深300成分识别 — 以中证指数官方接口为准。

每次筛选使用经校验的官方名单。六小时内可直接读取缓存，临近到期时在后台刷新。
缓存过期或无效时同步拉取，所有来源均不可用时拒绝返回名单。

来源顺序: 中证指数官网 (csindex, 权威) -> 东方财富 (em, 备用)。
东方财富接口可能返回重复代码, 解析时会按规范化 symbol 去重。
"""

from __future__ import annotations

import json
import logging
import re
import threading
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import polars as pl

from app.config import settings
from app.factor_research.locking import atomic_write_json
from app.market_time import CN_TZ, cn_today

logger = logging.getLogger(__name__)

# 成分每年 6/12 月调样; 6 小时缓存足以覆盖盘中反复筛选, refresh=true 可强制拉取。
CACHE_TTL_SECONDS = 6 * 60 * 60
HS300_MEMBER_COUNT = 300
# 官方/降级源都必须显式限时; 否则前端 HS300 查询会一直停留在 loading。
HS300_HTTP_TIMEOUT = 15.0
_EM_PAGE_SIZE = 100
_EM_MAX_PAGES = 5
_REFRESH_LOCK = threading.Lock()


class CurrentMembersError(ValueError):
    """当前沪深300成分无法识别 (官方接口失败且无可用缓存)。"""


@dataclass(frozen=True)
class CurrentMembers:
    as_of: str | None
    source: str  # "csindex" | "em"
    fetched_at: str
    members: tuple[dict[str, str], ...]

    @property
    def symbols(self) -> list[str]:
        return [member["symbol"] for member in self.members]

    def to_dict(self) -> dict:
        return {
            "as_of": self.as_of,
            "source": self.source,
            "fetched_at": self.fetched_at,
            "count": len(self.members),
            "members": list(self.members),
        }


_REFRESHING_PATHS: dict[Path, Future[CurrentMembers | None]] = {}


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def normalize_symbol(code: str, exchange: str | None = None) -> str:
    """把官方/东财的 6 位代码规范成本地 `.SH/.SZ/.BJ` 口径。"""
    text = str(code).strip()
    digits, _, suffix = text.partition(".")
    if not re.fullmatch(r"[0-9]{6}", digits):
        return text
    market = {"上海": "SH", "深圳": "SZ", "北京": "BJ"}.get((exchange or "").strip()[:2])
    if "." in text:
        suffix = "SH" if suffix.upper() == "SS" else suffix.upper()
        if market and suffix != market:
            raise CurrentMembersError("成分代码与交易所不匹配")
        return f"{digits}.{suffix}"
    if market:
        return f"{digits}.{market}"
    if digits.startswith(("4", "8", "92")):
        return f"{digits}.BJ"
    if digits[0] in {"6", "9"}:
        return f"{digits}.SH"
    if digits[0] in {"0", "2", "3"}:
        return f"{digits}.SZ"
    return digits


def _fetch_csindex_frame() -> pl.DataFrame:
    """直接读取中证指数官方 XLS, 显式设置网络超时。

    AkShare 对应函数的 requests.get 没有 timeout; 官方源偶发慢连接时会把
    `/api/hs300/current` 卡到浏览器一直 loading。这里保留同一官方 URL, 但由
    本模块控制超时和失败降级。
    """
    import pandas as pd

    url = (
        "https://oss-ch.csindex.com.cn/static/"
        "html/csindex/public/uploads/file/autofile/cons/000300cons.xls"
    )
    with urllib.request.urlopen(url, timeout=HS300_HTTP_TIMEOUT) as response:
        raw = response.read()
    frame = pd.read_excel(BytesIO(raw))
    # 官网使用中英混排列名，如「成份券代码Constituent Code」。避免列顺序变化时误读。
    frame.columns = [
        re.split("[a-zA-Z]", str(name), maxsplit=1)[0].strip().replace("成份", "成分")
        for name in frame.columns
    ]
    fields = ["日期", "指数代码", "成分券代码", "成分券名称", "交易所"]
    if any(list(frame.columns).count(field) != 1 for field in fields):
        raise CurrentMembersError("官方成分字段缺失或重复")
    frame = frame[fields].copy()
    frame["日期"] = pd.to_datetime(
        frame["日期"].astype(str), format="%Y%m%d", errors="coerce",
    ).dt.date
    frame["指数代码"] = frame["指数代码"].astype(str).str.zfill(6)
    frame["成分券代码"] = frame["成分券代码"].astype(str).str.zfill(6)
    return pl.from_pandas(frame)


def _fetch_em_frame() -> pl.DataFrame:
    """东方财富降级源: 分页读取, 每页请求都显式限时。

    当前 AkShare 的 `index_stock_cons` 实际走新浪分页, 在 HS300 上可能只
    返回 288 只; 这里改用东方财富的指数成分列表接口, 固定分页到 300 只。
    """
    base = "https://push2.eastmoney.com/api/qt/clist/get"
    rows: list[dict] = []
    expected = None
    for page in range(1, _EM_MAX_PAGES + 1):
        params = urllib.parse.urlencode({
            "pn": page,
            "pz": _EM_PAGE_SIZE,
            "po": 1,
            "np": 1,
            "fltt": 2,
            "invt": 2,
            "fid": "f12",  # 按代码分页，盘中涨跌幅变化不会导致跨页错位。
            "fs": "b:BK0500",
            "fields": "f12,f14",
        })
        with urllib.request.urlopen(f"{base}?{params}", timeout=HS300_HTTP_TIMEOUT) as response:
            payload = json.loads(response.read().decode("utf-8"))
        data = payload.get("data") or {}
        total = data.get("total")
        if not isinstance(total, int) or total <= 0 or (expected is not None and total != expected):
            raise CurrentMembersError("东方财富成分总数无效或分页不一致")
        expected = total
        diff = data.get("diff") or []
        if not diff:
            break
        rows.extend(diff)
        if len(rows) >= total:
            break
    if len(rows) != expected:
        raise CurrentMembersError(f"东方财富成分分页不完整，收到 {len(rows)} 条，预期 {expected} 条")
    return pl.DataFrame({
        "品种代码": [str(row.get("f12") or "") for row in rows],
        "品种名称": [str(row.get("f14") or "") for row in rows],
    })


def _members_from_frame(frame: pl.DataFrame, source: str) -> CurrentMembers:
    columns = set(frame.columns)
    if {"成分券代码", "成分券名称"} <= columns:
        code_col, name_col = "成分券代码", "成分券名称"
        exchange_col = "交易所" if "交易所" in columns else None
        as_of_col = "日期" if "日期" in columns else None
    elif {"品种代码", "品种名称"} <= columns:
        code_col, name_col = "品种代码", "品种名称"
        exchange_col = None
        as_of_col = None
    else:
        raise CurrentMembersError(f"未识别的成分字段: {sorted(columns)}")

    if "指数代码" in columns and set(frame.get_column("指数代码").to_list()) != {"000300"}:
        raise CurrentMembersError("官方成分表指数代码不匹配")
    codes = frame.get_column(code_col).to_list()
    names = frame.get_column(name_col).to_list()
    exchanges = frame.get_column(exchange_col).to_list() if exchange_col else [None] * len(codes)

    unique: dict[str, str] = {}
    for raw_code, raw_name, raw_exchange in zip(codes, names, exchanges, strict=True):
        symbol = normalize_symbol(raw_code, raw_exchange)
        if symbol and symbol not in unique:
            unique[symbol] = str(raw_name or "").strip()
    if not unique:
        raise CurrentMembersError("成分列表为空")

    as_of: str | None = None
    if as_of_col:
        dates = {str(value)[:10] if value is not None else None for value in frame[as_of_col]}
        if len(dates) != 1 or None in dates:
            raise CurrentMembersError("官方成分表日期缺失或不一致")
        as_of = dates.pop()
    return CurrentMembers(
        as_of=as_of,
        source=source,
        fetched_at=_now_iso(),
        members=tuple({"symbol": symbol, "name": name} for symbol, name in unique.items()),
    )


def fetch_current_members() -> CurrentMembers:
    """按优先级拉取当前成分; 全部失败抛 CurrentMembersError。"""
    errors: list[str] = []
    for label, loader in (("csindex", _fetch_csindex_frame), ("em", _fetch_em_frame)):
        try:
            result = _members_from_frame(loader(), label)
            result = _validated_members(CurrentMembers(
                as_of=result.as_of or cn_today().isoformat(), source=result.source,
                fetched_at=result.fetched_at, members=result.members,
            ))
        except Exception as exc:  # noqa: BLE001 — 逐个来源降级后统一汇总
            errors.append(f"{label}: {exc}")
            continue
        return result
    raise CurrentMembersError("; ".join(errors))


def default_cache_path() -> Path:
    return Path(settings.data_dir) / "hs300" / "current_members.json"


def _validated_members(result: CurrentMembers) -> CurrentMembers:
    if result.source not in {"csindex", "em"}:
        raise CurrentMembersError("成分来源无效")
    if len(result.members) != HS300_MEMBER_COUNT:
        raise CurrentMembersError(f"{result.source} 返回 {len(result.members)} 只, 预期 {HS300_MEMBER_COUNT} 只")
    try:
        stamp = datetime.fromisoformat(result.fetched_at)
        as_of = date.fromisoformat(result.as_of or "")
        if stamp.tzinfo is None or as_of > stamp.astimezone(CN_TZ).date():
            raise ValueError
    except (ValueError, TypeError, OverflowError) as exc:
        raise CurrentMembersError("成分时间无效") from exc
    symbols = set()
    for item in result.members:
        symbol = item.get("symbol") if isinstance(item, dict) else None
        if not isinstance(symbol, str) or not re.fullmatch(
            r"(?:6[0-9]{5}\.SH|[03][0-9]{5}\.SZ|(?:[48][0-9]{5}|92[0-9]{4})\.BJ)", symbol,
        ):
            raise CurrentMembersError("成分代码无效")
        if symbol in symbols:
            raise CurrentMembersError("成分代码重复")
        symbols.add(symbol)
    return result


def _read_cache(path: Path) -> CurrentMembers | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("members"), list):
            return None
        if raw.get("count", HS300_MEMBER_COUNT) != HS300_MEMBER_COUNT or raw.get("index_code", "000300") != "000300":
            return None
        return _validated_members(CurrentMembers(
            as_of=raw["as_of"], source=raw["source"], fetched_at=raw["fetched_at"],
            members=tuple({"symbol": item["symbol"], "name": str(item.get("name") or "")} for item in raw["members"]),
        ))
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return None


def _write_cache(path: Path, result: CurrentMembers) -> None:
    try:
        atomic_write_json(path, result.to_dict())
    except OSError as exc:
        logger.warning("HS300 成分缓存写入失败: %s", exc)


def _is_fresh(fetched_at: str, ttl_seconds: int, now: datetime | None = None) -> bool:
    try:
        stamp = datetime.fromisoformat(fetched_at)
        age = ((now or datetime.now(CN_TZ)) - stamp).total_seconds()
        return 0 <= age < min(CACHE_TTL_SECONDS, ttl_seconds)
    except (ValueError, TypeError, OverflowError):
        return False


def read_cached_members(
    path: Path, *, now: datetime | None = None, ttl_seconds: int = CACHE_TTL_SECONDS,
) -> CurrentMembers | None:
    """只读已验证、未过期的当前成分，不联网、不启动刷新。"""
    result = _read_cache(path)
    return result if result and _is_fresh(result.fetched_at, ttl_seconds, now) else None


def _fetch_validated(fetcher: Callable[[], CurrentMembers]) -> CurrentMembers:
    result = _validated_members(fetcher())
    if not _is_fresh(result.fetched_at, CACHE_TTL_SECONDS):
        raise CurrentMembersError("成分抓取时间已过期或在未来")
    return result


def _refresh_members(
    path: Path,
    fetcher: Callable[[], CurrentMembers],
    *,
    background: bool = False,
    recheck_ttl: int | None = None,
) -> Future[CurrentMembers | None]:
    """同一路径共用一次抓取。若登记期间缓存已更新，返回 None 让各调用者复核。"""
    key = path.resolve()
    with _REFRESH_LOCK:
        pending = _REFRESHING_PATHS.get(key)
        if pending is not None and not pending.done():
            return pending
        pending = Future()
        _REFRESHING_PATHS[key] = pending

    def release() -> None:
        with _REFRESH_LOCK:
            if _REFRESHING_PATHS.get(key) is pending:
                del _REFRESHING_PATHS[key]
        if not pending.done():  # 调用线程中断时也要唤醒等待者。
            pending.cancel()

    def fetch() -> CurrentMembers | None:
        if recheck_ttl is not None and read_cached_members(path, ttl_seconds=recheck_ttl) is not None:
            return None
        result = _fetch_validated(fetcher)
        # 其他进程也可能在本次网络调用期间更新缓存。
        latest = read_cached_members(path)
        if latest and datetime.fromisoformat(latest.fetched_at) > datetime.fromisoformat(result.fetched_at):
            return latest
        _write_cache(path, result)
        return result

    def run() -> None:
        try:
            pending.set_result(fetch())
        except Exception as exc:  # noqa: BLE001 — 将抓取失败传递给所有等待者
            pending.set_exception(exc)
            if background:
                logger.warning("HS300 当前成分后台刷新失败: %s", exc)
        finally:
            release()

    if background:
        try:
            threading.Thread(target=run, name="hs300-current-refresh", daemon=True).start()
        except RuntimeError as exc:
            pending.set_exception(exc)
            release()
            logger.warning("HS300 当前成分后台刷新未能启动: %s", exc)
        except BaseException:
            release()
            raise
    else:
        run()
    return pending


def load_current_members(
    *,
    refresh: bool = False,
    cache_path: Path | str | None = None,
    fetcher: Callable[[], CurrentMembers] = fetch_current_members,
    ttl_seconds: int = CACHE_TTL_SECONDS,
    background_refresh: bool = True,
) -> CurrentMembers:
    """优先使用六小时内的官方缓存。过期后同步刷新，不允许失败回退到过期名单。"""
    path = Path(cache_path) if cache_path else default_cache_path()
    cached = read_cached_members(path, ttl_seconds=ttl_seconds)
    if not refresh and cached is not None:
        if background_refresh and not _is_fresh(cached.fetched_at, ttl_seconds - min(300, ttl_seconds // 10)):
            _refresh_members(path, fetcher, background=True)
        return cached

    try:
        while True:
            result = _refresh_members(path, fetcher, recheck_ttl=None if refresh else ttl_seconds).result()
            if result is not None:
                return result
            if not refresh:
                cached = read_cached_members(path, ttl_seconds=ttl_seconds)
                if cached is not None:
                    return cached
    except Exception as exc:
        # 同一次抓取的调用者可有不同的 TTL，须分别判断是否仍可回退。
        cached = read_cached_members(path, ttl_seconds=ttl_seconds)
        if cached is not None:
            logger.warning("HS300 当前成分获取失败, 回退缓存 (%s): %s", cached.as_of, exc)
            return cached
        raise CurrentMembersError(f"HS300 当前成分不可用: {exc}") from exc


def intersect_members(symbols: list[str] | None, members: list[str]) -> list[str]:
    """None 表示动态全池。显式空交集不得触发加载器的全市场兜底。"""
    selected = set(members)
    if symbols is not None:
        selected.intersection_update(str(symbol).strip() for symbol in symbols)
    if not selected:
        raise CurrentMembersError("指定股票池与当前沪深300无交集")
    return sorted(selected)


def current_symbols() -> list[str]:
    """官方当前沪深300名单 (`.SH/.SZ/.BJ`), 供筛选/回测限定数据加载边界。"""
    return load_current_members().symbols
