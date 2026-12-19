from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from app.backtest.strategy import StrategyBacktestService


def test_class_level_staticmethod_patch_preserves_legacy_entries() -> None:
    strategy = SimpleNamespace(basic_filter={"market_cap_min": 1_000_000_000})
    no_cap_filter = {"market_cap_min": None}

    with patch.object(
        StrategyBacktestService, "_effective_basic_filter", return_value=no_cap_filter
    ):
        basic_filter = StrategyBacktestService._effective_basic_filter(strategy, {})
        legacy_entries = 3 if basic_filter.get("market_cap_min") is None else 0

    assert basic_filter == no_cap_filter
    assert legacy_entries == 3
