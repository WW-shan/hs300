import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType

import numpy as np
import polars as pl

from app.backtest.matrix import make_signal_matrix
from app.backtest.strategy import StrategyBacktestConfig

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from r802_dynamic_inputs import (
    MEMBER_REMOVED_SIGNAL,
    DynamicInputs,
    apply_membership_to_signals,
    membership_mask,
    prepare_dynamic,
)


def test_membership_mask_fails_closed_for_absent_rows():
    dates = [date(2024, 1, 2), date(2024, 1, 3)]
    membership = pl.DataFrame(
        {"symbol": ["AAA"], "date": [date(2024, 1, 2)]},
        schema={"symbol": pl.String, "date": pl.Date},
    )
    np.testing.assert_array_equal(
        membership_mask(dates, ["AAA", "BBB"], membership),
        [[True, False], [False, False]],
    )


def test_membership_masks_entries_and_emits_removal_exit():
    dates = [date(2024, 1, day) for day in (2, 3, 4, 5)]
    symbols = ["AAA", "BBB"]
    membership = pl.DataFrame(
        {
            "symbol": ["AAA", "AAA", "AAA", "BBB", "BBB"],
            "date": [dates[0], dates[1], dates[2], dates[1], dates[2]],
        },
        schema={"symbol": pl.String, "date": pl.Date},
    )
    original = make_signal_matrix(
        (4, 2),
        entry=np.ones((4, 2), dtype=np.uint8),
        exit=np.zeros((4, 2), dtype=np.uint8),
        score=np.arange(8, dtype=np.float32).reshape(4, 2),
    )

    actual = apply_membership_to_signals(original, dates, symbols, membership)

    np.testing.assert_array_equal(actual.entry, [[1, 0], [1, 1], [1, 1], [0, 0]])
    # AAA leaves on the fourth date; BBB leaves on the fourth date too.
    np.testing.assert_array_equal(actual.exit, [[0, 0], [0, 0], [0, 0], [1, 1]])
    assert actual.exit_signal_ids == (MEMBER_REMOVED_SIGNAL,)
    np.testing.assert_array_equal(actual.score, original.score)


def test_membership_rejects_duplicate_keys():
    membership = pl.DataFrame(
        {"symbol": ["AAA", "AAA"], "date": [date(2024, 1, 2)] * 2}
    )
    try:
        membership_mask([date(2024, 1, 2)], ["AAA"], membership)
    except ValueError as exc:
        assert "duplicate" in str(exc)
    else:
        raise AssertionError("duplicate membership key was accepted")


def test_prepare_dynamic_reuses_market_and_attaches_both_score_fields(monkeypatch):
    from app.backtest.matrix import MarketDataMatrix

    symbols = ("AAA", "BBB")
    dates = [date(2024, 1, 2), date(2024, 1, 3)]
    shape = (2, 2)
    base_prices = np.arange(4, dtype=np.float32).reshape(shape) + 10
    market = MarketDataMatrix(
        timestamps=np.arange(2, dtype=np.int64),
        timestamp_labels=tuple(str(day) for day in dates),
        session_ids=np.arange(2, dtype=np.int32),
        symbols=symbols,
        names=("A", "B"),
        open=base_prices.copy(), high=base_prices.copy(), low=base_prices.copy(),
        close=base_prices.copy(), volume=base_prices.copy(),
        tradable=np.ones(shape, dtype=bool),
        limit_up_locked=np.zeros(shape, dtype=bool),
        limit_down_locked=np.zeros(shape, dtype=bool),
        fields=MappingProxyType({"industry_code": np.ones(shape, dtype=np.float32)}),
    )

    @dataclass(frozen=True)
    class Prepared:
        market_data: object
        load_start: date = dates[0]
        load_end: date = dates[-1]

    class Service:
        class Engine:
            class Repo:
                def get_instruments_asset(self, _asset_type):
                    return pl.DataFrame(schema={"symbol": pl.String})

            repo = Repo()

        engine = Engine()

        def prepare_matrix_optimization(self, configs):
            assert configs[0].symbols == list(symbols)
            return Prepared(market)

    import app.backtest.matrix as matrix_module

    monkeypatch.setattr(
        matrix_module, "load_market_data_matrix_from_daily_panel",
        lambda *_args, **_kwargs: market,
    )

    config = StrategyBacktestConfig(
        strategy_id="factor_rank_research", symbols=["AAA"],
        start=dates[0], end=dates[-1],
        params={"industry_by_symbol": {"AAA": "行业"}},
    )
    membership = pl.DataFrame(
        {"symbol": ["AAA", "BBB"], "date": dates},
        schema={"symbol": pl.String, "date": pl.Date},
    )
    scores = pl.DataFrame(
        {
            "symbol": ["AAA", "BBB"], "date": dates,
            "static13_cq": [0.25, 0.75],
            "static13_cq_r769_r768_equal_blend": [0.3, 0.7],
        },
        schema={
            "symbol": pl.String, "date": pl.Date,
            "static13_cq": pl.Float64,
            "static13_cq_r769_r768_equal_blend": pl.Float64,
        },
    )
    prices = pl.DataFrame(
        {
            "symbol": ["AAA", "BBB"], "date": dates,
            "open": [10.0, 11.0], "high": [10.0, 11.0],
            "low": [10.0, 11.0], "close": [10.0, 11.0],
            "volume": [100.0, 100.0], "amount": [1000.0, 1100.0],
            "raw_close": [10.0, 11.0], "turnover_rate": [0.01, 0.02],
        },
        schema_overrides={"date": pl.Date},
    )
    inputs = DynamicInputs(prices, membership, scores, {})

    dynamic_config, prepared = prepare_dynamic(Service(), config, inputs)

    assert dynamic_config.symbols == ["AAA", "BBB"]
    assert config.symbols == ["AAA"]
    assert dynamic_config.params == config.params
    np.testing.assert_allclose(
        prepared.market_data.close, [[10.0, np.nan], [np.nan, 11.0]], equal_nan=True
    )
    np.testing.assert_array_equal(prepared.market_data.limit_up_locked, market.limit_up_locked)
    np.testing.assert_allclose(
        prepared.market_data.fields["static13_cq"],
        [[0.25, np.nan], [np.nan, 0.75]], equal_nan=True,
    )
    np.testing.assert_allclose(
        prepared.market_data.fields["static13_cq_r769_r768_equal_blend"],
        [[0.3, np.nan], [np.nan, 0.7]], equal_nan=True,
    )


def test_prepare_dynamic_recomputes_price_limits_and_locks_from_raw_prices():
    from app.backtest.matrix import MarketDataMatrix

    dates = [date(2024, 1, 2), date(2024, 1, 3)]
    symbols = ("000001.SZ",)
    market = MarketDataMatrix(
        timestamps=np.arange(2, dtype=np.int64),
        timestamp_labels=tuple(str(day) for day in dates),
        session_ids=np.arange(2, dtype=np.int32),
        symbols=symbols,
        names=("平安银行",),
        open=np.array([[10.0], [11.0]], dtype=np.float32),
        high=np.array([[10.0], [11.0]], dtype=np.float32),
        low=np.array([[10.0], [11.0]], dtype=np.float32),
        close=np.array([[10.0], [11.0]], dtype=np.float32),
        volume=np.ones((2, 1), dtype=np.float32),
        tradable=np.ones((2, 1), dtype=bool),
        limit_up_locked=np.zeros((2, 1), dtype=np.uint8),
        limit_down_locked=np.zeros((2, 1), dtype=np.uint8),
        fields=MappingProxyType({}),
    )

    @dataclass(frozen=True)
    class Prepared:
        market_data: object

    class Service:
        class Engine:
            class Repo:
                def get_instruments_asset(self, _asset_type):
                    return pl.DataFrame(schema={"symbol": pl.String})

            repo = Repo()

        engine = Engine()

        def prepare_matrix_optimization(self, configs):
            return Prepared(market)

    config = StrategyBacktestConfig(
        strategy_id="factor_rank_research", symbols=[symbols[0]],
        start=dates[0], end=dates[-1], params={},
    )
    membership = pl.DataFrame(
        {"symbol": [symbols[0]] * 2, "date": dates},
        schema={"symbol": pl.String, "date": pl.Date},
    )
    scores = pl.DataFrame(
        {"symbol": [symbols[0]] * 2, "date": dates,
         "static13_cq": [0.1, 0.2],
         "static13_cq_r769_r768_equal_blend": [0.3, 0.4]},
        schema={"symbol": pl.String, "date": pl.Date,
                "static13_cq": pl.Float64,
                "static13_cq_r769_r768_equal_blend": pl.Float64},
    )
    prices = pl.DataFrame(
        {"symbol": [symbols[0]] * 2, "date": dates,
         "open": [10.0, 11.0], "high": [10.0, 11.0],
         "low": [10.0, 11.0], "close": [10.0, 11.0],
         "raw_close": [10.0, 11.0], "volume": [100.0, 100.0]},
        schema_overrides={"date": pl.Date},
    )
    _, prepared = prepare_dynamic(Service(), config, DynamicInputs(prices, membership, scores, {}))
    np.testing.assert_allclose(prepared.market_data.fields["price_limit_pct"][:, 0], [0.1, 0.1])
    assert prepared.market_data.limit_up_locked[:, 0].tolist() == [0, 1]


def test_prepare_dynamic_reuses_reference_locks_for_original_symbols():
    from app.backtest.matrix import MarketDataMatrix

    dates = [date(2024, 1, 2), date(2024, 1, 3)]
    seed_market = MarketDataMatrix(
        timestamps=np.arange(2, dtype=np.int64),
        timestamp_labels=tuple(str(day) for day in dates),
        session_ids=np.arange(2, dtype=np.int32),
        symbols=("AAA",), names=("A",),
        open=np.ones((2, 1), dtype=np.float32), high=np.ones((2, 1), dtype=np.float32),
        low=np.ones((2, 1), dtype=np.float32), close=np.ones((2, 1), dtype=np.float32),
        volume=np.ones((2, 1), dtype=np.float32), tradable=np.ones((2, 1), dtype=bool),
        limit_up_locked=np.array([[1], [0]], dtype=np.uint8),
        limit_down_locked=np.array([[0], [1]], dtype=np.uint8),
        fields=MappingProxyType({}),
    )

    @dataclass(frozen=True)
    class Prepared:
        market_data: object
        signature: str = "seed"

    class Service:
        class Engine:
            class Repo:
                def get_instruments_asset(self, _asset_type):
                    return pl.DataFrame(schema={"symbol": pl.String})

            repo = Repo()

        engine = Engine()

        def _matrix_prepare_signature(self, config):
            return config.strategy_id

    config = StrategyBacktestConfig(
        strategy_id="factor_rank_research", symbols=["AAA"],
        start=dates[0], end=dates[-1], params={},
    )
    membership = pl.DataFrame(
        {"symbol": ["AAA", "BBB"] * 2, "date": [dates[0], dates[0], dates[1], dates[1]]},
        schema={"symbol": pl.String, "date": pl.Date},
    )
    scores = pl.DataFrame(
        {"symbol": ["AAA", "BBB"] * 2, "date": [dates[0], dates[0], dates[1], dates[1]],
         "static13_cq": [0.1, 0.2, 0.3, 0.4],
         "static13_cq_r769_r768_equal_blend": [0.1, 0.2, 0.3, 0.4]},
        schema={"symbol": pl.String, "date": pl.Date,
                "static13_cq": pl.Float64,
                "static13_cq_r769_r768_equal_blend": pl.Float64},
    )
    prices = pl.DataFrame(
        {"symbol": ["AAA", "BBB"] * 2, "date": [dates[0], dates[0], dates[1], dates[1]],
         "open": [10.0] * 4, "high": [10.0] * 4, "low": [10.0] * 4,
         "close": [10.0] * 4, "volume": [100.0] * 4},
        schema_overrides={"date": pl.Date},
    )
    # The calendar reference is the fixed pool; the added symbol gets a
    # locally computed lock while AAA must retain the measured reference lock.
    calendar = Prepared(seed_market)
    class MatrixService(Service):
        def prepare_matrix_optimization(self, configs):
            return calendar

    _, prepared = prepare_dynamic(
        MatrixService(), config,
        DynamicInputs(prices, membership, scores, {}), calendar=calendar,
    )
    np.testing.assert_array_equal(prepared.market_data.limit_up_locked[:, 0], [1, 0])
    np.testing.assert_array_equal(prepared.market_data.limit_down_locked[:, 0], [0, 1])
