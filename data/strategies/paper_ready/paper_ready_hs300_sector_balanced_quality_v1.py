"""Online sector-balanced quality HS300 paper-shadow strategy.

This is an orderless, forward paper-shadow contract rather than an alpha
conclusion. It performs no network or filesystem I/O. Every feature uses only
daily K-line history available through the normal enriched pipeline, and every
rolling value uses bars at or before the evaluated date.
"""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl

MEMBERSHIP_AS_OF = date.fromisoformat("2026-12-01")
MAX_MEMBERSHIP_AGE_DAYS = 30
MEMBERS = frozenset(
    {
        "000001.SZ",
        "000002.SZ",
        "000063.SZ",
        "000100.SZ",
        "000157.SZ",
        "000166.SZ",
        "000301.SZ",
        "000333.SZ",
        "000338.SZ",
        "000408.SZ",
        "000425.SZ",
        "000538.SZ",
        "000568.SZ",
        "000596.SZ",
        "000617.SZ",
        "000625.SZ",
        "000630.SZ",
        "000651.SZ",
        "000657.SZ",
        "000708.SZ",
        "000725.SZ",
        "000768.SZ",
        "000776.SZ",
        "000792.SZ",
        "000807.SZ",
        "000858.SZ",
        "000895.SZ",
        "000938.SZ",
        "000963.SZ",
        "000975.SZ",
        "000977.SZ",
        "000988.SZ",
        "000999.SZ",
        "001280.SZ",
        "001391.SZ",
        "001965.SZ",
        "001979.SZ",
        "002001.SZ",
        "002027.SZ",
        "002028.SZ",
        "002049.SZ",
        "002050.SZ",
        "002074.SZ",
        "002142.SZ",
        "002179.SZ",
        "002202.SZ",
        "002230.SZ",
        "002236.SZ",
        "002241.SZ",
        "002294.SZ",
        "002304.SZ",
        "002311.SZ",
        "002352.SZ",
        "002353.SZ",
        "002371.SZ",
        "002384.SZ",
        "002415.SZ",
        "002422.SZ",
        "002460.SZ",
        "002463.SZ",
        "002466.SZ",
        "002475.SZ",
        "002493.SZ",
        "002532.SZ",
        "002558.SZ",
        "002594.SZ",
        "002600.SZ",
        "002602.SZ",
        "002625.SZ",
        "002648.SZ",
        "002709.SZ",
        "002714.SZ",
        "002736.SZ",
        "002837.SZ",
        "002916.SZ",
        "002920.SZ",
        "002938.SZ",
        "003816.SZ",
        "300014.SZ",
        "300015.SZ",
        "300033.SZ",
        "300059.SZ",
        "300122.SZ",
        "300124.SZ",
        "300251.SZ",
        "300274.SZ",
        "300308.SZ",
        "300316.SZ",
        "300394.SZ",
        "300408.SZ",
        "300413.SZ",
        "300418.SZ",
        "300433.SZ",
        "300442.SZ",
        "300450.SZ",
        "300476.SZ",
        "300498.SZ",
        "300502.SZ",
        "300628.SZ",
        "300661.SZ",
        "300750.SZ",
        "300760.SZ",
        "300803.SZ",
        "300832.SZ",
        "300866.SZ",
        "300896.SZ",
        "300999.SZ",
        "301165.SZ",
        "301236.SZ",
        "301269.SZ",
        "301308.SZ",
        "302132.SZ",
        "600000.SH",
        "600009.SH",
        "600010.SH",
        "600011.SH",
        "600015.SH",
        "600016.SH",
        "600018.SH",
        "600019.SH",
        "600023.SH",
        "600025.SH",
        "600026.SH",
        "600027.SH",
        "600028.SH",
        "600029.SH",
        "600030.SH",
        "600031.SH",
        "600036.SH",
        "600039.SH",
        "600048.SH",
        "600050.SH",
        "600061.SH",
        "600066.SH",
        "600085.SH",
        "600089.SH",
        "600104.SH",
        "600111.SH",
        "600115.SH",
        "600118.SH",
        "600150.SH",
        "600160.SH",
        "600176.SH",
        "600183.SH",
        "600188.SH",
        "600196.SH",
        "600219.SH",
        "600221.SH",
        "600233.SH",
        "600276.SH",
        "600309.SH",
        "600346.SH",
        "600362.SH",
        "600372.SH",
        "600406.SH",
        "600415.SH",
        "600426.SH",
        "600436.SH",
        "600438.SH",
        "600460.SH",
        "600482.SH",
        "600489.SH",
        "600515.SH",
        "600519.SH",
        "600522.SH",
        "600547.SH",
        "600549.SH",
        "600570.SH",
        "600584.SH",
        "600585.SH",
        "600588.SH",
        "600600.SH",
        "600660.SH",
        "600674.SH",
        "600690.SH",
        "600741.SH",
        "600760.SH",
        "600795.SH",
        "600803.SH",
        "600809.SH",
        "600845.SH",
        "600875.SH",
        "600886.SH",
        "600887.SH",
        "600893.SH",
        "600900.SH",
        "600905.SH",
        "600918.SH",
        "600919.SH",
        "600926.SH",
        "600930.SH",
        "600938.SH",
        "600941.SH",
        "600958.SH",
        "600989.SH",
        "600999.SH",
        "601006.SH",
        "601009.SH",
        "601012.SH",
        "601018.SH",
        "601021.SH",
        "601058.SH",
        "601066.SH",
        "601077.SH",
        "601088.SH",
        "601100.SH",
        "601111.SH",
        "601117.SH",
        "601127.SH",
        "601136.SH",
        "601138.SH",
        "601166.SH",
        "601169.SH",
        "601186.SH",
        "601211.SH",
        "601225.SH",
        "601229.SH",
        "601238.SH",
        "601288.SH",
        "601318.SH",
        "601319.SH",
        "601328.SH",
        "601336.SH",
        "601360.SH",
        "601377.SH",
        "601390.SH",
        "601398.SH",
        "601456.SH",
        "601600.SH",
        "601601.SH",
        "601607.SH",
        "601618.SH",
        "601628.SH",
        "601633.SH",
        "601658.SH",
        "601668.SH",
        "601669.SH",
        "601688.SH",
        "601689.SH",
        "601698.SH",
        "601727.SH",
        "601728.SH",
        "601766.SH",
        "601788.SH",
        "601800.SH",
        "601816.SH",
        "601818.SH",
        "601825.SH",
        "601838.SH",
        "601857.SH",
        "601868.SH",
        "601872.SH",
        "601877.SH",
        "601878.SH",
        "601881.SH",
        "601888.SH",
        "601898.SH",
        "601899.SH",
        "601901.SH",
        "601916.SH",
        "601919.SH",
        "601939.SH",
        "601985.SH",
        "601988.SH",
        "601995.SH",
        "601998.SH",
        "603019.SH",
        "603259.SH",
        "603260.SH",
        "603288.SH",
        "603296.SH",
        "603369.SH",
        "603392.SH",
        "603501.SH",
        "603799.SH",
        "603893.SH",
        "603986.SH",
        "603993.SH",
        "605117.SH",
        "605499.SH",
        "688008.SH",
        "688009.SH",
        "688012.SH",
        "688036.SH",
        "688041.SH",
        "688047.SH",
        "688072.SH",
        "688082.SH",
        "688111.SH",
        "688126.SH",
        "688183.SH",
        "688223.SH",
        "688256.SH",
        "688271.SH",
        "688303.SH",
        "688396.SH",
        "688472.SH",
        "688506.SH",
        "688521.SH",
        "688981.SH",
    }
)
MEMBERSHIP_VALID_UNTIL = MEMBERSHIP_AS_OF + timedelta(days=MAX_MEMBERSHIP_AGE_DAYS)
_MEMBER_SYMBOLS = tuple(sorted(MEMBERS))
_ST_NAME_PATTERN = "(?i)ST|\\*ST|退"
_REQUIRED_COLUMNS = (
    "date",
    "symbol",
    "name",
    "open",
    "high",
    "low",
    "close",
    "raw_close",
    "volume",
    "amount",
    "turnover_rate",
    "total_shares",
)

META = {
    "id": "paper_ready_hs300_sector_balanced_quality_v1",
    "name": "HS300行业均衡低波效率无单影子策略",
    "description": (
        "低波动、路径效率与行业半中性 paper-shadow 策略，仅用于前向无单观测，"
        "不是已验证 alpha；使用 open_t+1、15 仓等权、止损 -0.12、最多持有 60 个交易日。"
    ),
    "research_only": False,
    "active_version": None,
    "hs300_paper_ready": True,
    "backtest_chunk_keys_only": True,
    "accepts_current_members_snapshot": True,
    "tags": ["模拟盘", "paper-shadow", "HS300", "行业均衡", "低波", "路径效率"],
    "asset_types": ["stock"],
    "timeframes": ["1d"],
    "basic_filter": {
        "price_min": 3.0,
        "price_max": 500.0,
        "amount_min": 5_000_000.0,
        "market_cap_min": 1_000_000_000.0,
        "exclude_st": True,
        "exclude_new_days": 60,
        "boards": ["沪主板", "深主板", "创业板", "科创板", "北交所"],
    },
    "params": [],
    "scoring": {},
    "order_by": "score",
    "descending": True,
    "limit": 15,
}

EXECUTION_BACKEND = "python_history_legacy"
ENTRY_SIGNALS = []
EXIT_SIGNALS = []
STOP_LOSS = -0.12
MAX_HOLD_DAYS = 60
LOOKBACK_DAYS = 65
REQUIRED_FEATURES = frozenset(_REQUIRED_COLUMNS)
AMOUNT_FLOOR = 5_000_000.0
MARKET_CAP_MIN = 1_000_000_000.0
MAX_INDUSTRY_POSITIONS = 2
# Bound the number of eligible output dates scored/ranked together. Rolling
# features are computed once over the complete ordered panel before this split.
# Kept module-local so focused tests can force small blocks without adding a
# user-facing strategy parameter.
_FILTER_HISTORY_CHUNK_DAYS = 64


def _members_from_params(params: dict) -> tuple[date, date, tuple[str, ...]]:
    if "current_members_snapshot" not in params:
        return MEMBERSHIP_AS_OF, MEMBERSHIP_VALID_UNTIL, _MEMBER_SYMBOLS
    snapshot = params.get("current_members_snapshot")
    if not isinstance(snapshot, dict):
        raise ValueError("current HS300 membership snapshot is invalid")
    try:
        member_as_of = date.fromisoformat(str(snapshot["as_of"]))
        raw_members = snapshot["members"]
        count = snapshot["count"]
        if not isinstance(raw_members, list):
            raise ValueError("members must be a list")
        symbols = [item["symbol"] for item in raw_members]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("current HS300 membership snapshot is incomplete") from exc
    if snapshot.get("source") not in {"csindex", "em"}:
        raise ValueError("current HS300 membership snapshot source is invalid")
    if any(
        not isinstance(symbol, str)
        or len(symbol) != 9
        or not symbol[:6].isascii()
        or not symbol[:6].isdigit()
        or symbol[6:] not in {".SH", ".SZ", ".BJ"}
        for symbol in symbols
    ):
        raise ValueError("member symbols must use normalized exchange suffixes")
    member_symbols = tuple(sorted(set(symbols)))
    if count != 300 or len(raw_members) != 300 or len(member_symbols) != 300:
        raise ValueError("current HS300 membership snapshot must contain 300 unique members")
    return member_as_of, member_as_of + timedelta(days=MAX_MEMBERSHIP_AGE_DAYS), member_symbols


def _finite(column: str) -> pl.Expr:
    return pl.col(column).is_not_null() & pl.col(column).is_finite()


def _low_rank_score(column: str, *over_columns: str) -> pl.Expr:
    grouping = list(over_columns) or ["date"]
    rank = pl.col(column).rank(method="average").over(grouping)
    count = pl.len().over(grouping)
    return pl.when(count > 1).then(1.0 - (rank - 1.0) / (count - 1.0)).otherwise(1.0)


def _high_rank_score(column: str, *over_columns: str) -> pl.Expr:
    grouping = list(over_columns) or ["date"]
    rank = pl.col(column).rank(method="average").over(grouping)
    count = pl.len().over(grouping)
    return pl.when(count > 1).then((rank - 1.0) / (count - 1.0)).otherwise(1.0)


def _industry_expr(df: pl.DataFrame, params: dict) -> pl.Expr:
    industry_by_symbol = params.get("industry_by_symbol")
    if industry_by_symbol:
        if not isinstance(industry_by_symbol, dict):
            raise ValueError("industry_by_symbol must be a dict")
        mapping = {
            str(symbol): value.strip()
            for symbol, value in industry_by_symbol.items()
            if isinstance(value, str) and value.strip()
        }
        if not mapping:
            return pl.lit(None, dtype=pl.Utf8).alias("_industry")
        return pl.col("symbol").replace_strict(mapping, default=None).alias("_industry")
    if "industry" not in df.columns:
        return pl.lit(None, dtype=pl.Utf8).alias("_industry")
    return (
        pl.col("industry")
        .cast(pl.Utf8, strict=False)
        .str.strip_chars()
        .replace("", None)
        .alias("_industry")
    )


def _prepare_history_features(df: pl.DataFrame) -> pl.DataFrame:
    """Compute the complete per-symbol rolling history in the original order."""
    return (
        df.with_columns(
            [
                pl.col("date").cast(pl.Date),
                pl.col("symbol").cast(pl.Utf8, strict=False).alias("symbol"),
                *[
                    pl.col(name).cast(pl.Float64, strict=False).alias(name)
                    for name in _REQUIRED_COLUMNS
                    if name not in {"date", "symbol", "name"}
                ],
            ]
        )
        .sort(["symbol", "date"])
        .with_columns(
            [
                (
                    pl.col("close") / pl.col("close").shift(1).over("symbol") - 1.0
                ).alias("_return"),
                ((pl.col("high") - pl.col("low")) / pl.col("close")).alias("_range"),
            ]
        )
        .with_columns(pl.col("_return").abs().alias("_abs_return"))
        .with_columns(
            [
                pl.col("_return")
                .rolling_std(20, min_samples=20)
                .over("symbol")
                .alias("idio_vol_20"),
                pl.col("_return")
                .rolling_std(60, min_samples=60)
                .over("symbol")
                .alias("idio_vol_60"),
                pl.col("_range")
                .rolling_mean(20, min_samples=20)
                .over("symbol")
                .alias("range_friction"),
                pl.col("turnover_rate")
                .rolling_std(20, min_samples=20)
                .over("symbol")
                .alias("turnover_stability"),
                pl.col("amount")
                .rolling_mean(20, min_samples=20)
                .over("symbol")
                .alias("amount_20"),
                (
                    (
                        pl.col("close") / pl.col("close").shift(60).over("symbol")
                        - 1.0
                    )
                    / (
                        pl.col("_abs_return")
                        .rolling_sum(60, min_samples=60)
                        .over("symbol")
                        + 1e-12
                    )
                )
                .clip(-1.0, 1.0)
                .alias("path_efficiency_60"),
                (pl.col("raw_close") * pl.col("total_shares")).alias("market_cap"),
            ]
        )
        .with_columns(
            pl.col("idio_vol_20")
            .rolling_std(20, min_samples=20)
            .over("symbol")
            .alias("volatility_of_volatility")
        )
    )


def _score_history_block(
    eligible_rows: pl.DataFrame, max_industry_positions: int
) -> pl.DataFrame:
    """Apply the cross-sectional scores and per-industry cap for whole dates."""
    if eligible_rows.is_empty():
        return eligible_rows
    scored = eligible_rows.with_columns(
        [
            _low_rank_score("idio_vol_20").alias("_score_vol20"),
            _low_rank_score("idio_vol_60").alias("_score_vol60"),
            _low_rank_score("volatility_of_volatility").alias("_score_volvol"),
            _low_rank_score("turnover_stability").alias("_score_turnover"),
            _low_rank_score("range_friction").alias("_score_range"),
            _high_rank_score("path_efficiency_60").alias("_score_efficiency"),
        ]
    )
    scored = scored.with_columns(
        pl.mean_horizontal(
            [
                pl.col("_score_vol20"),
                pl.col("_score_vol60"),
                pl.col("_score_volvol"),
                pl.col("_score_turnover"),
                pl.col("_score_range"),
                pl.col("_score_efficiency"),
            ]
        )
        .mul(100.0)
        .clip(0.0, 100.0)
        .alias("raw_composite")
    ).with_columns(
        (_high_rank_score("raw_composite") * 100.0)
        .clip(0.0, 100.0)
        .alias("global_pct")
    )
    industry_count = pl.len().over(["date", "_industry"])
    industry_pct = (
        _high_rank_score("raw_composite", "date", "_industry") * 100.0
    ).clip(0.0, 100.0)
    scored = scored.with_columns(
        pl.when(pl.col("_industry").is_not_null() & (industry_count >= 3))
        .then(industry_pct)
        .otherwise(pl.col("global_pct"))
        .alias("industry_pct")
    ).with_columns(
        (0.5 * pl.col("global_pct") + 0.5 * pl.col("industry_pct"))
        .clip(0.0, 100.0)
        .alias("score")
    )
    ranked = scored.sort(
        ["date", "_industry", "score", "symbol"],
        descending=[False, False, True, False],
        nulls_last=True,
    ).with_columns(
        pl.col("symbol").cum_count().over(["date", "_industry"]).alias("_industry_position")
    )
    return ranked.filter(
        pl.col("_industry").is_null()
        | (pl.col("_industry_position") <= max_industry_positions)
    )


def filter_history(df: pl.DataFrame, params: dict) -> pl.DataFrame:
    """Return eligible current-member rows with backward-looking quality scores.

    Rolling values are always computed over the complete panel first. Only the
    independent per-date cross-sectional ranking is chunked, so block boundaries
    cannot reset rolling state or change near-tie scores. Direct callers retain
    the full result columns; the backtest worker may request candidate keys with
    its private _backtest_candidate_keys_only runtime flag.
    """
    params = params or {}
    if not isinstance(df, pl.DataFrame):
        raise ValueError("paper-ready history must be a polars DataFrame")
    raw_max_industry_positions = params.get(
        "max_industry_positions", MAX_INDUSTRY_POSITIONS
    )
    try:
        if isinstance(raw_max_industry_positions, bool):
            raise ValueError
        max_industry_positions = int(raw_max_industry_positions)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("max_industry_positions must be an integer >= 1") from exc
    if max_industry_positions < 1:
        raise ValueError("max_industry_positions must be an integer >= 1")
    missing = [name for name in _REQUIRED_COLUMNS if name not in df.columns]
    if missing:
        raise ValueError(f"paper-ready history missing columns: {missing}")
    if df.is_empty():
        return df
    keys_only = bool(params.get("_backtest_candidate_keys_only"))
    if keys_only:
        # The backtest only needs membership keys after this filter. Keep the
        # rolling stage narrow without changing the public full-column result.
        history_columns = list(_REQUIRED_COLUMNS)
        if "industry" in df.columns:
            history_columns.append("industry")
        df = df.select(history_columns)
    try:
        # Keep temporal computation identical to a single full-panel evaluation;
        # only the smaller, eligible cross-section frames below are chunked.
        ordered = _prepare_history_features(df)
        latest = ordered.get_column("date").max()
        if latest is None:
            raise ValueError("paper-ready history has no valid visible date")
        has_live_snapshot = "current_members_snapshot" in params
        member_as_of, valid_until, member_symbols = _members_from_params(params)
        if has_live_snapshot:
            if latest < member_as_of:
                raise ValueError(
                    f"membership snapshot as_of {member_as_of.isoformat()} is newer than "
                    f"visible market history ({latest.isoformat()}); refusing future membership"
                )
            if latest > valid_until:
                raise ValueError(
                    f"membership snapshot as_of {member_as_of.isoformat()} exceeds freshness "
                    f"limit ({MAX_MEMBERSHIP_AGE_DAYS}d) for visible market history "
                    f"({latest.isoformat()})"
                )
        if has_live_snapshot:
            universe_guard = (
                (pl.col("date") >= member_as_of)
                & (pl.col("date") <= valid_until)
                & pl.col("symbol").cast(pl.Utf8).is_in(member_symbols)
            )
        elif ordered.get_column("symbol").n_unique() > 350:
            universe_guard = pl.col("symbol").cast(pl.Utf8).is_in(member_symbols)
        else:
            universe_guard = pl.lit(True)
        eligible = (
            universe_guard
            & pl.col("name").cast(pl.Utf8).is_not_null()
            & ~pl.col("name").cast(pl.Utf8).str.contains(_ST_NAME_PATTERN)
            & _finite("open")
            & (pl.col("open") > 0)
            & _finite("high")
            & (pl.col("high") > 0)
            & _finite("low")
            & (pl.col("low") > 0)
            & _finite("close")
            & (pl.col("close") > 0)
            & _finite("raw_close")
            & (pl.col("raw_close") > 0)
            & _finite("volume")
            & (pl.col("volume") > 0)
            & _finite("amount")
            & (pl.col("amount") > AMOUNT_FLOOR)
            & _finite("amount_20")
            & (pl.col("amount_20") > AMOUNT_FLOOR)
            & _finite("turnover_rate")
            & _finite("total_shares")
            & (pl.col("total_shares") > 0)
            & _finite("market_cap")
            & (pl.col("market_cap") > MARKET_CAP_MIN)
            & _finite("idio_vol_20")
            & _finite("idio_vol_60")
            & _finite("volatility_of_volatility")
            & _finite("turnover_stability")
            & _finite("range_friction")
            & _finite("path_efficiency_60")
        )
        eligible_rows = ordered.filter(eligible).with_columns(_industry_expr(ordered, params))
        del ordered

        if eligible_rows.is_empty():
            return eligible_rows.select(["symbol", "date"]) if keys_only else eligible_rows

        chunk_days = max(1, int(_FILTER_HISTORY_CHUNK_DAYS))
        visible_dates = (
            eligible_rows.get_column("date").drop_nulls().unique().sort().to_list()
        )
        results: list[pl.DataFrame] = []
        for offset in range(0, len(visible_dates), chunk_days):
            core_dates = visible_dates[offset : offset + chunk_days]
            core_rows = eligible_rows.filter(pl.col("date").is_in(core_dates))
            scored = _score_history_block(core_rows, max_industry_positions)
            results.append(scored.select(["symbol", "date"]) if keys_only else scored)
        null_rows = eligible_rows.filter(pl.col("date").is_null())
        if not null_rows.is_empty():
            scored_nulls = _score_history_block(null_rows, max_industry_positions)
            results.append(
                scored_nulls.select(["symbol", "date"]) if keys_only else scored_nulls
            )
        if not results:
            # A non-empty eligible frame can contain only null dates.
            empty_scores = _score_history_block(eligible_rows, max_industry_positions)
            return empty_scores.select(["symbol", "date"]) if keys_only else empty_scores
        return pl.concat(results, how="vertical")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"paper-ready history filter failed: {exc}") from exc


RULES = """
1. 仅使用标准日线和新鲜当前成分快照，不联网、不读取离线因子文件；嵌入快照仅供离线历史调用。
2. 原始复合分由 20/60 日收益波动、波动率波动、换手稳定性、高低价摩擦和 60 日路径效率的横截面排名组成，范围为 0 至 100。
3. 行业标签可来自历史列或参数映射；行业样本至少三行时采用全局与行业百分位各半的排名，并限制单行业最多两个候选。
4. 所有滚动窗口均包含当前行及其之前的完整交易日窗口，任何缺失窗口、流动性或市值不满足者 fail-closed。
5. 该策略是行业均衡低波 paper-shadow 策略，不构成已验证 alpha 或收益承诺。
"""
