"""Composite ranking, weighted hits and configuration validation."""

from types import SimpleNamespace

import numpy as np
import pytest

from tivelo_backtest.research.composite import merge_signal_matrices, parse_composite_children
from tivelo_backtest.research.matrix import make_signal_matrix, validate_signal_matrix


@pytest.mark.parametrize(
    "weight",
    [
        False,
        True,
        float("nan"),
        float("inf"),
        "-Infinity",
        "NaN",
        pytest.param(10**500, id="overflow"),
    ],
)
def test_composite_rejects_invalid_weight_as_value_error(weight):
    with pytest.raises(ValueError, match=r"children\[0\] weight"):
        parse_composite_children([{"strategy_id": "a", "weight": weight}])


def test_composite_keeps_zero_and_numeric_string_weights():
    parsed = parse_composite_children(
        [{"strategy_id": "a", "weight": 0}, {"strategy_id": "b", "weight": "0.5"}]
    )
    assert [child.weight for child in parsed.children] == [0.0, 0.5]


def test_missing_hit_scores_are_neutral_and_do_not_participate_in_ranking():
    # A legacy, unvalidated input can have missing scores. The merged result must
    # still satisfy the finite, read-only SignalMatrix contract.
    signal = SimpleNamespace(
        entry=np.array([[1, 1, 1, 0]] * 3, dtype=np.uint8),
        exit=np.zeros((3, 4), dtype=np.uint8),
        score=np.array([[np.nan, np.inf, -np.inf, 1], [3, np.nan, 2, 9], [np.inf, 0, np.nan, 8]]),
    )
    merged = merge_signal_matrices((3, 4), [signal], [("a", 1)], "union", 0, 1)
    validate_signal_matrix(merged, (3, 4))
    np.testing.assert_array_equal(merged.score, [[50, 50, 50, 0], [100, 50, 0, 0], [50, 50, 50, 0]])


def test_ties_share_average_rank_including_all_equal_scores():
    sig = make_signal_matrix(
        (2, 5),
        entry=np.ones((2, 5)),
        score=np.array([[3, 1, 2, 3, 1], [0, 0, 0, 0, 0]]),
    )
    merged = merge_signal_matrices((2, 5), [sig], [("a", 1)], "union", 0, 1)
    np.testing.assert_array_equal(merged.score, [[87.5, 12.5, 50, 87.5, 12.5], [50] * 5])


@pytest.mark.parametrize(
    "mode, minimum, expected", [("union", 0, [75, 100, 0, 100]), ("intersect", 2, [75, 100, 0, 0])]
)
def test_equal_weights_only_where_no_positive_weight_child_hits(mode, minimum, expected):
    def sig(hits, scores):
        return make_signal_matrix((1, 4), entry=np.array([hits]), score=np.array([scores]))

    children = [
        sig([1, 1, 1, 0], [3, 1, 2, 5]),
        sig([1, 1, 0, 1], [2, 1, 0, 3]),
        sig([0, 1, 1, 0], [9, 2, 1, 0]),
    ]
    merged = merge_signal_matrices(
        (1, 4), children, [("a", 0), ("b", 0), ("c", 1)], mode, minimum, 1
    )
    np.testing.assert_array_equal(merged.score, [expected])


def test_extreme_finite_weights_are_relative_to_hits_only():
    large = make_signal_matrix(
        (1, 4), entry=np.array([[1, 1, 0, 0]]), score=np.array([[2, 1, 0, 0]])
    )
    small = make_signal_matrix(
        (1, 4), entry=np.array([[0, 0, 1, 1]]), score=np.array([[0, 0, 1, 2]])
    )
    with np.errstate(over="raise", invalid="raise"):
        merged = merge_signal_matrices(
            (1, 4),
            [large, large, small, large],
            [("a", 1e308), ("b", 1e308), ("c", 1e-308), ("d", 0)],
            "union",
            0,
            1,
        )
    np.testing.assert_array_equal(merged.score, [[100, 0, 0, 100]])


def test_rounded_weight_limit_does_not_overflow_for_three_hits():
    sig = make_signal_matrix((1, 1), entry=np.ones((1, 1)))
    children = [(name, float(np.finfo(float).max / 3)) for name in "abc"]
    with np.errstate(over="raise", invalid="raise"):
        merged = merge_signal_matrices((1, 1), [sig] * 3, children, "union", 0, 1)
    np.testing.assert_array_equal(merged.score, [[50]])
