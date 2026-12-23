"""A background refresh must not change the universe midway through a run."""

from unittest.mock import Mock

import polars as pl
import pytest

from app.backtest.factor import FactorBacktestService, FactorBatchConfig
from app.hs300.current import CurrentMembersError
from tests import test_hs300_factor_membership as sample


def _panel() -> pl.DataFrame:
    # A second real factor column exercises low-memory multi-factor evaluation.
    return sample._panel().with_columns((pl.col("turnover_rate") * 100).alias("change_pct"))


def _batch_config(*, symbols, hs300: bool = True) -> FactorBatchConfig:
    return FactorBatchConfig(
        factor_names=["turnover_rate", "change_pct"],
        symbols=symbols,
        start=sample.START,
        end=sample.END,
        n_groups=2,
        rebalance="daily",
        fees_pct=0.0,
        slippage_bps=0.0,
        hs300=hs300,
    )


def _run(service, config, *, batch: bool):
    if batch:
        result = service.run_batch(config)
        assert [item.factor_name for item in result.results] == [
            "turnover_rate",
            "change_pct",
        ]
        assert all(item.error is None for item in result.results)
        return result, result.results[0]
    result = service.run(config)
    return result, result


@pytest.mark.parametrize("low_memory", [False, True])
@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("explicit_symbols", [False, True])
def test_factor_uses_one_current_membership(
    monkeypatch,
    low_memory,
    batch,
    explicit_symbols,
):
    members = [sample.MEMBER_A, sample.MEMBER_C]
    loader = Mock(
        side_effect=[
            sample._current(members),
            sample._current([sample.MEMBER_B, sample.MEMBER_C]),
        ]
    )
    monkeypatch.setattr("app.hs300.current.load_current_members", loader)
    monkeypatch.setattr(
        "app.services.memory_budget.is_low_memory_budget",
        lambda: low_memory,
    )
    symbols = sample._UNION if explicit_symbols else None
    engine = sample._EngineStub(_panel())
    service = FactorBacktestService(engine)
    config = (
        _batch_config(symbols=symbols) if batch else sample._config(hs300=True, symbols=symbols)
    )

    result, metrics = _run(service, config, batch=batch)

    assert result.error is None
    assert metrics.n_symbols == 2
    assert metrics.ic_mean == pytest.approx(-0.3333)
    assert loader.call_count == 1
    assert engine.loaded_symbols == (sample._UNION if explicit_symbols else members)
    assert result.config["hs300_scope"] == "current_official"
    assert config.symbols == symbols


def test_low_memory_batch_refreshes_membership_only_between_runs(monkeypatch):
    loader = Mock(
        side_effect=[
            sample._current([sample.MEMBER_A, sample.MEMBER_C]),
            sample._current([sample.MEMBER_B, sample.MEMBER_C]),
        ]
    )
    monkeypatch.setattr("app.hs300.current.load_current_members", loader)
    monkeypatch.setattr("app.services.memory_budget.is_low_memory_budget", lambda: True)
    engine = sample._EngineStub(_panel())
    service = FactorBacktestService(engine)
    config = _batch_config(symbols=None)

    first, first_metrics = _run(service, config, batch=True)
    assert first.error is None
    assert first_metrics.ic_mean == pytest.approx(-0.3333)
    assert engine.loaded_symbols == [sample.MEMBER_A, sample.MEMBER_C]
    assert config.symbols is None

    second, second_metrics = _run(service, config, batch=True)
    assert second.error is None
    assert second_metrics.n_symbols == 2
    assert second_metrics.ic_mean == pytest.approx(0.3333)
    assert engine.loaded_symbols == [sample.MEMBER_B, sample.MEMBER_C]
    assert config.symbols is None
    assert loader.call_count == 2


@pytest.mark.parametrize("low_memory", [False, True])
@pytest.mark.parametrize("batch", [False, True])
def test_factor_without_hs300_never_loads_membership(
    monkeypatch,
    low_memory,
    batch,
):
    loader = Mock()
    monkeypatch.setattr("app.hs300.current.load_current_members", loader)
    monkeypatch.setattr(
        "app.services.memory_budget.is_low_memory_budget",
        lambda: low_memory,
    )
    service = FactorBacktestService(sample._EngineStub(_panel()))
    config = (
        _batch_config(symbols=sample._UNION, hs300=False)
        if batch
        else sample._config(hs300=False, symbols=sample._UNION)
    )

    result, _ = _run(service, config, batch=batch)

    assert result.error is None
    assert loader.call_count == 0


@pytest.mark.parametrize("batch", [False, True])
def test_low_memory_membership_failure_stays_fail_closed(monkeypatch, batch):
    loader = Mock(side_effect=CurrentMembersError("official unavailable"))
    monkeypatch.setattr("app.hs300.current.load_current_members", loader)
    monkeypatch.setattr("app.services.memory_budget.is_low_memory_budget", lambda: True)
    engine = sample._EngineStub(_panel())
    service = FactorBacktestService(engine)
    config = (
        _batch_config(symbols=sample._UNION)
        if batch
        else sample._config(hs300=True, symbols=sample._UNION)
    )

    result = service.run_batch(config) if batch else service.run(config)

    assert result.error is not None
    assert "HS300" in result.error
    assert loader.call_count == 1
    assert engine.loaded_symbols is None
    assert config.symbols == sample._UNION


@pytest.mark.parametrize("batch", [False, True])
def test_retry_keeps_snapshot_but_next_call_refreshes(monkeypatch, batch):
    from app.enriched_generation import EnrichedGenerationUnavailableError

    first = [sample.MEMBER_A, sample.MEMBER_C]
    second = [sample.MEMBER_B, sample.MEMBER_C]
    loader = Mock(side_effect=[sample._current(first), sample._current(second)])
    monkeypatch.setattr("app.hs300.current.load_current_members", loader)
    engine = sample._EngineStub(sample._panel())
    service = FactorBacktestService(engine)
    monkeypatch.setattr(service, "_SNAPSHOT_RETRY_SLEEP_S", 0)
    generation = Mock(side_effect=[EnrichedGenerationUnavailableError(), None, None])
    monkeypatch.setattr(service, "_data_generation", generation)
    if batch:
        config = FactorBatchConfig(
            factor_names=["turnover_rate"],
            symbols=None,
            start=sample.START,
            end=sample.END,
            n_groups=2,
            rebalance="daily",
            hs300=True,
        )
        run = service.run_batch
    else:
        config = sample._config(hs300=True, symbols=None)
        run = service.run
    assert run(config).error is None
    assert loader.call_count == 1
    assert engine.loaded_symbols == first
    assert config.symbols is None
    assert run(config).error is None
    assert loader.call_count == 2
    assert engine.loaded_symbols == second
    assert config.symbols is None
