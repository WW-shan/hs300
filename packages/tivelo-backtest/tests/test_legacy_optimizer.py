"""The legacy daily, minute and host optimizers share this grid contract."""

import pytest

from tivelo_backtest.legacy import optimizer as grid


def test_boolean_candidates_are_normalized_before_ordered_deduplication():
    meta = [{"id": "enabled", "type": "bool"}, {"id": "period", "type": "int"}]
    spec = {"enabled": {"values": [" False ", "TRUE", False, 1, "0", "1"]}, "period": [3, 1]}
    actual = grid.expand_param_grid(meta, spec)
    assert actual == [{"enabled": flag, "period": n} for flag in (False, True) for n in (3, 1)]
    assert all(type(item["enabled"]) is bool for item in actual)
    assert grid.count_combinations(meta, spec) == 4


@pytest.mark.parametrize("value", ["unknown", None, 2, [], {}])
def test_invalid_boolean_does_not_silently_change_the_strategy(value):
    for parse in (grid.count_combinations, grid.expand_param_grid):
        with pytest.raises(ValueError, match="enabled"):
            parse([{"id": "enabled", "type": "bool"}], {"enabled": [value]})


@pytest.mark.parametrize("step", [0, "0", False, None, "", -1, "inf", "NaN"])
def test_only_an_omitted_step_uses_the_meta_default(step):
    meta = [{"id": "p", "type": "float", "min": 0.1, "max": 0.3, "step": 0.1}]
    assert grid.expand_param_grid(meta, {"p": {}}) == [{"p": v} for v in (0.1, 0.2, 0.3)]
    for parse in (grid.count_combinations, grid.expand_param_grid):
        with pytest.raises(ValueError, match="step"):
            parse(meta, {"p": {"step": step}})


@pytest.mark.parametrize("kind", ["int", "float"])
@pytest.mark.parametrize(
    "spec",
    [
        [float("nan")],
        {"values": ["-Infinity"]},
        [float("inf")],
        [10**400],
        {"min": "NaN", "max": 1},
        {"min": 1, "max": "inf"},
        {"min": None, "max": 1},
    ],
)
def test_non_finite_and_invalid_numbers_are_parameter_errors(kind, spec):
    for parse in (grid.count_combinations, grid.expand_param_grid):
        with pytest.raises(ValueError, match="period"):
            parse([{"id": "period", "type": kind, "step": 1}], {"period": spec})


@pytest.mark.parametrize("values", ["12", 1, {"1": True}])
def test_values_form_requires_an_explicit_list(values):
    with pytest.raises(ValueError, match="period"):
        grid.expand_param_grid([{"id": "period", "type": "int"}], {"period": {"values": values}})


def test_oversized_numeric_axis_is_counted_and_refused_without_materializing(monkeypatch):
    limit = grid.GRID_MAX_COMBINATIONS
    meta = [{"id": "p", "type": "float"}, {"id": "flag", "type": "bool"}]
    spec = {"p": {"min": 0, "max": limit, "step": 1}, "flag": [False, True]}

    def bounded_range(*args):
        assert len(range(*args)) <= limit, "oversized numeric axis was materialized"
        return range(*args)

    monkeypatch.setattr(grid, "range", bounded_range, raising=False)
    assert grid.count_combinations(meta, spec) == (limit + 1) * 2
    with pytest.raises(ValueError, match="上限"):
        grid.expand_param_grid(meta, spec)


def test_budget_uses_unique_candidates_and_allows_the_limit():
    limit = grid.GRID_MAX_COMBINATIONS
    meta = [{"id": "n", "type": "int"}]
    for axis in ([1] * limit + [2], {"min": 1, "max": 2, "step": 0.0001}):
        assert grid.count_combinations(meta, {"n": axis}) == 2
        assert grid.expand_param_grid(meta, {"n": axis}) == [{"n": 1}, {"n": 2}]
    assert len(grid.expand_param_grid(meta, {"n": {"min": 1, "max": limit, "step": 1}})) == limit
    with pytest.raises(ValueError, match="上限"):
        grid.expand_param_grid(meta, {"n": list(range(limit + 1))})


def test_fine_fractional_grid_keeps_distinct_values_and_never_overshoots():
    meta = [{"id": "p", "type": "float"}]
    spec = {"p": {"min": 0, "max": 3.5e-12, "step": 1e-12}}
    assert grid.count_combinations(meta, spec) == 4
    assert grid.expand_param_grid(meta, spec) == [{"p": p} for p in (0.0, 1e-12, 2e-12, 3e-12)]


def test_computed_decimal_endpoint_stays_in_range():
    meta = [{"id": "p", "type": "float"}]
    hi = 0.3 - 0.1
    spec = {"p": {"min": 0, "max": hi, "step": 0.1}}
    assert grid.count_combinations(meta, spec) == 3
    assert grid.expand_param_grid(meta, spec) == [{"p": p} for p in (0.0, 0.1, hi)]


def test_integer_grid_preserves_round_to_even_and_duplicate_order():
    meta = [{"id": "p", "type": "int"}]
    spec = {"p": {"min": -2.5, "max": 4, "step": 1}}
    assert grid.count_combinations(meta, spec) == 4
    assert grid.expand_param_grid(meta, spec) == [{"p": p} for p in (-2, 0, 2, 4)]


def test_rejects_excess_explicit_values_as_soon_as_the_budget_is_exceeded(monkeypatch):
    monkeypatch.setattr(grid, "GRID_MAX_COMBINATIONS", 2)
    meta = [{"id": "p", "type": "int"}]
    assert grid.count_combinations(meta, {"p": [1, 1, 2, 3]}) == 3
    with pytest.raises(ValueError, match="上限"):
        grid.expand_param_grid(meta, {"p": [1, 1, 2, 3, "not reached"]})
