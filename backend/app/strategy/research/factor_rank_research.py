"""Fixed matrix-native strategy for controlled factor-rank research."""
from __future__ import annotations

import numpy as np

from app.backtest.matrix import (
    BaseFactorRankResearchMatrixStrategy,
    MarketDataMatrix,
    SignalMatrix,
    build_matrix_score,
    make_signal_matrix,
)

META = {
    "id": "factor_rank_research",
    "name": "因子排名研究",
    "description": "受控多因子截面评分、阈值与排名策略",
    "tags": ["因子", "研究", "截面排名"],
    "asset_types": ["stock", "etf"],
    "timeframes": ["1d"],
    "research_only": True,
    "params": [
        {
            "id": "entry_score",
            "label": "入场最低分",
            "type": "float",
            "default": 70.0,
            "min": 0.0,
            "max": 100.0,
            "step": 5.0,
        },
        {
            "id": "exit_score",
            "label": "离场最高分",
            "type": "float",
            "default": 40.0,
            "min": 0.0,
            "max": 100.0,
            "step": 5.0,
        },
        {
            "id": "top_rank",
            "label": "每日最多入选",
            "type": "int",
            "default": 20,
            "min": 1,
            "max": 100,
            "step": 1,
        },
    ],
    # Research-generated scoring is supplied in params. Keeping META scoring
    # empty prevents the framework pipeline from replacing the strategy score.
    "scoring": {},
    "order_by": "score",
    "descending": True,
    "limit": 100,
}

EXECUTION_BACKEND = "matrix_native"
ENTRY_SIGNALS = ["signal_factor_rank_entry"]
EXIT_SIGNALS = ["signal_factor_rank_exit"]
STOP_LOSS = -0.08
MAX_HOLD_DAYS = 30

_MAX_FACTORS = 8
_VALID_DIRECTIONS = {"high", "low"}


class FactorRankResearchMatrixStrategy(BaseFactorRankResearchMatrixStrategy):
    def __init__(
        self,
        scoring: dict[str, float] | None = None,
        directions: dict[str, str] | None = None,
    ) -> None:
        self._scoring = _validated_scoring(scoring) if scoring is not None else None
        self._directions = (
            _validated_directions(directions, self._scoring)
            if directions is not None and self._scoring is not None
            else None
        )

    def required_fields(self) -> frozenset[str]:
        return frozenset({
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
            "turnover_rate",
        })

    def required_warmup_bars(self, params: dict) -> int:
        del params
        return 60

    def required_fields_for_params(self, params: dict) -> frozenset[str]:
        if self._scoring is not None:
            return frozenset(self._scoring)
        dynamic = params.get("dynamic_scoring")
        if dynamic is not None:
            if not isinstance(dynamic, dict) or not dynamic:
                raise ValueError("dynamic_scoring must be a non-empty mapping")
            fields: set[str] = set()
            for entry in dynamic.values():
                if not isinstance(entry, dict):
                    raise ValueError("dynamic_scoring entries must be mappings")
                scoring = _validated_scoring(entry.get("scoring"))
                _validated_directions(entry.get("directions"), scoring)
                fields.update(scoring)
            return frozenset(fields)
        raw = params.get("scoring")
        if raw is None:
            return frozenset()
        return frozenset(_validated_scoring(raw))

    def compute_signals(self, market: MarketDataMatrix, params: dict) -> SignalMatrix:
        dynamic = params.get("dynamic_scoring")
        if dynamic is not None:
            return self._compute_dynamic_signals(market, params, dynamic)
        scoring = self._scoring or _validated_scoring(params.get("scoring"))
        directions = self._directions or _validated_directions(
            params.get("directions"), scoring
        )
        entry_score = _bounded_float(params.get("entry_score", 70.0), "entry_score")
        exit_score = _bounded_float(params.get("exit_score", 40.0), "exit_score")
        top_rank = int(params.get("top_rank", 20))
        if not 1 <= top_rank <= 100:
            raise ValueError("top_rank must be between 1 and 100")
        industry_by_symbol = _validated_industry_map(params.get("industry_by_symbol"))
        max_industry_positions = int(params.get("max_industry_positions", 0) or 0)
        if max_industry_positions < 0:
            raise ValueError("max_industry_positions must be non-negative")
        if exit_score > entry_score:
            raise ValueError("exit_score must not exceed entry_score")

        universe = np.isfinite(market.close)
        score = build_matrix_score(
            market,
            universe,
            scoring,
            "score",
            True,
            fallback=np.zeros(market.shape, dtype=np.float32),
            directions=directions,
        )
        entry = universe & (score >= np.float32(entry_score))
        entry = _limit_top_rank(entry, score, top_rank)
        if industry_by_symbol and max_industry_positions > 0:
            entry = _limit_industry_count(
                entry,
                score,
                market.symbols,
                industry_by_symbol,
                max_industry_positions,
            )
        exit_ = universe & (score <= np.float32(exit_score))
        return make_signal_matrix(
            market.shape,
            entry=entry.astype(np.uint8),
            exit=exit_.astype(np.uint8),
            score=score,
            entry_signal_code=np.where(entry, 0, -1).astype(np.int16),
            exit_signal_code=np.where(exit_, 0, -1).astype(np.int16),
            entry_signal_ids=("signal_factor_rank_entry",),
            exit_signal_ids=("signal_factor_rank_exit",),
        )


    def _compute_dynamic_signals(
        self,
        market: MarketDataMatrix,
        params: dict,
        dynamic: object,
    ) -> SignalMatrix:
        if self._scoring is not None or self._directions is not None:
            raise ValueError("dynamic_scoring cannot be combined with instance scoring")
        if not isinstance(dynamic, dict) or not dynamic:
            raise ValueError("dynamic_scoring must be a non-empty mapping")
        entry_score = _bounded_float(params.get("entry_score", 70.0), "entry_score")
        exit_score = _bounded_float(params.get("exit_score", 40.0), "exit_score")
        top_rank = int(params.get("top_rank", 20))
        if not 1 <= top_rank <= 100:
            raise ValueError("top_rank must be between 1 and 100")
        if exit_score > entry_score:
            raise ValueError("exit_score must not exceed entry_score")
        universe = np.isfinite(market.close)
        score = np.zeros(market.shape, dtype=np.float32)
        dates = tuple(str(label)[:10] for label in market.timestamp_labels)
        for time_id, day in enumerate(dates):
            raw = dynamic.get(day)
            if not isinstance(raw, dict):
                raise ValueError(f"dynamic scoring missing date: {day}")
            scoring = _validated_scoring(raw.get("scoring"))
            directions = _validated_directions(raw.get("directions"), scoring)
            day_market = _slice_market_row(market, time_id)
            day_universe = np.isfinite(day_market.close)
            day_score = build_matrix_score(
                day_market,
                day_universe,
                scoring,
                "score",
                True,
                fallback=np.zeros(day_market.shape, dtype=np.float32),
                directions=directions,
            )
            score[time_id] = day_score[0]
        entry = universe & (score >= np.float32(entry_score))
        entry = _limit_top_rank(entry, score, top_rank)
        exit_ = universe & (score <= np.float32(exit_score))
        return make_signal_matrix(
            market.shape,
            entry=entry.astype(np.uint8),
            exit=exit_.astype(np.uint8),
            score=score,
            entry_signal_code=np.where(entry, 0, -1).astype(np.int16),
            exit_signal_code=np.where(exit_, 0, -1).astype(np.int16),
            entry_signal_ids=("signal_factor_rank_entry",),
            exit_signal_ids=("signal_factor_rank_exit",),
        )


def _slice_market_row(market: MarketDataMatrix, time_id: int) -> MarketDataMatrix:
    start, stop = time_id, time_id + 1
    return MarketDataMatrix(
        timestamps=market.timestamps[start:stop],
        timestamp_labels=market.timestamp_labels[start:stop],
        session_ids=market.session_ids[start:stop],
        symbols=market.symbols,
        names=market.names,
        open=market.open[start:stop],
        high=market.high[start:stop],
        low=market.low[start:stop],
        close=market.close[start:stop],
        volume=market.volume[start:stop],
        tradable=market.tradable[start:stop],
        limit_up_locked=market.limit_up_locked[start:stop],
        limit_down_locked=market.limit_down_locked[start:stop],
        fields={name: values[start:stop] for name, values in market.fields.items()},
    )

def _validated_scoring(raw: object) -> dict[str, float]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("factor-rank research requires a non-empty scoring mapping")
    if len(raw) > _MAX_FACTORS:
        raise ValueError(f"factor-rank research supports at most {_MAX_FACTORS} factors")
    scoring: dict[str, float] = {}
    for name, value in raw.items():
        if not isinstance(name, str) or not name:
            raise ValueError("scoring factor names must be non-empty strings")
        try:
            weight = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"scoring weight for {name!r} must be numeric") from exc
        if not np.isfinite(weight) or weight <= 0.0:
            raise ValueError(f"scoring weight for {name!r} must be finite and positive")
        scoring[name] = weight
    return scoring


def _validated_directions(
    raw: object,
    scoring: dict[str, float],
) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("directions must be a mapping")
    unknown = sorted(set(raw) - set(scoring))
    if unknown:
        raise ValueError(f"directions contain factors absent from scoring: {unknown}")
    directions: dict[str, str] = {}
    for name, value in raw.items():
        if value not in _VALID_DIRECTIONS:
            raise ValueError(
                f"direction for {name!r} must be one of {sorted(_VALID_DIRECTIONS)}"
            )
        directions[str(name)] = str(value)
    return directions


def _bounded_float(value: object, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not np.isfinite(number) or not 0.0 <= number <= 100.0:
        raise ValueError(f"{name} must be between 0 and 100")
    return number


def _validated_industry_map(raw: object) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("industry_by_symbol must be a mapping")
    output: dict[str, str] = {}
    for symbol, industry in raw.items():
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("industry_by_symbol keys must be non-empty strings")
        if not isinstance(industry, str) or not industry:
            raise ValueError(
                f"industry_by_symbol[{symbol!r}] must be a non-empty string"
            )
        output[symbol] = industry
    return output


def _limit_industry_count(
    eligible: np.ndarray,
    score: np.ndarray,
    symbols: tuple[str, ...],
    industry_by_symbol: dict[str, str],
    maximum: int,
) -> np.ndarray:
    capped = np.zeros(eligible.shape, dtype=bool)
    for time_id in range(eligible.shape[0]):
        asset_ids = np.flatnonzero(eligible[time_id])
        order = asset_ids[np.argsort(-score[time_id, asset_ids], kind="stable")]
        counts: dict[str, int] = {}
        for asset_id in order:
            symbol = symbols[int(asset_id)]
            industry = industry_by_symbol.get(symbol, "unclassified")
            if counts.get(industry, 0) >= maximum:
                continue
            counts[industry] = counts.get(industry, 0) + 1
            capped[time_id, asset_id] = True
    return capped


def _limit_top_rank(
    eligible: np.ndarray,
    score: np.ndarray,
    top_rank: int,
) -> np.ndarray:
    result = np.zeros(eligible.shape, dtype=bool)
    for time_id in range(eligible.shape[0]):
        asset_ids = np.flatnonzero(eligible[time_id])
        if asset_ids.size <= top_rank:
            result[time_id, asset_ids] = True
            continue
        # mergesort preserves asset-axis order for equal scores.
        order = np.argsort(-score[time_id, asset_ids], kind="stable")[:top_rank]
        result[time_id, asset_ids[order]] = True
    return result


MATRIX_STRATEGY = FactorRankResearchMatrixStrategy()
