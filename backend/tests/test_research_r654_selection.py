from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r654_high_return_residual_composition.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "research_r654_high_return_residual_composition",
        RUNNER,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _point(
    name: str,
    order: int,
    excess: tuple[float, float, float],
    sharpe: tuple[float, float, float],
    *,
    validation_excess: float = 0.0,
) -> dict:
    return {
        "parameter": name,
        "variant": name,
        "slot": chr(ord("A") + order),
        "label": name,
        "params": {"variant": name},
        "order": order,
        "fold_excess_hs300_annual": dict(zip(("f1", "f2", "f3"), excess, strict=True)),
        "fold_excess_sharpe": dict(zip(("f1", "f2", "f3"), sharpe, strict=True)),
        "fold_max_drawdown": {"f1": -0.1, "f2": -0.1, "f3": -0.1},
        "min_excess_sharpe": min(sharpe),
        "mean_excess_sharpe": sum(sharpe) / 3.0,
        "mean_excess_hs300_annual": sum(excess) / 3.0,
        "total_excess_hs300": sum(excess),
        "worst_fold_max_drawdown": -0.1,
        "all_three_fold_excess_annual_positive": all(value > 0 for value in excess),
        "excess_annual_signs": {"f1": "positive", "f2": "positive", "f3": "positive"},
        "validation_excess_hs300_annual": validation_excess,
    }


def test_train_selection_ignores_validation_and_uses_return_pareto_max_min() -> None:
    module = _runner()
    points = {
        "b6__ep_raw": _point("b6__ep_raw", 0, (0.10, 0.10, 0.10), (0.9, 0.9, 0.9)),
        "b6__ep_residual": _point(
            "b6__ep_residual", 1, (0.20, 0.05, 0.05), (0.5, 0.5, 0.5)
        ),
        "b6__ep_mix50": _point(
            "b6__ep_mix50", 2, (0.12, 0.12, 0.12), (1.2, 1.2, 1.2)
        ),
        "b6__ep_mix50_cq_w0p10": _point(
            "b6__ep_mix50_cq_w0p10",
            3,
            (0.30, 0.03, 0.03),
            (0.2, 0.2, 0.2),
            validation_excess=0.99,
        ),
    }
    result = module._select_per_base(points, bases=("b6",))
    assert result["b6"]["selected_variant"] == "b6__ep_mix50"
    assert result["b6"]["selection_protocol"]["validation_used_for_selection"] is False
    assert result["b6"]["selected_variant"] != "b6__ep_mix50_cq_w0p10"


def test_validation_confirmation_never_reselects() -> None:
    module = _runner()
    failed = module._validation_confirmation(
        selected_validation_excess=-0.03,
        ep_raw_validation_excess=-0.03,
    )
    assert failed["validation_confirmed"] is False
    assert failed["reselect_performed"] is False
    assert failed["failure_reasons"] == ["validation_excess_noise_floor"]

    worse_than_ep_raw = module._validation_confirmation(
        selected_validation_excess=-0.016,
        ep_raw_validation_excess=-0.005,
    )
    assert worse_than_ep_raw["validation_confirmed"] is False
    assert worse_than_ep_raw["reselect_performed"] is False
    assert worse_than_ep_raw["failure_reasons"] == ["validation_delta_vs_ep_raw_gt_-1pp"]

    confirmed = module._validation_confirmation(
        selected_validation_excess=-0.005,
        ep_raw_validation_excess=-0.01,
    )
    assert confirmed["validation_confirmed"] is True
    assert confirmed["reselect_performed"] is False


def test_high_correlation_is_duplicate_or_watch_not_a_hard_gate() -> None:
    module = _runner()
    selected = module._classify_correlation_status(0.90, selected=True)
    assert selected["status"] == "duplicate_exposure"
    assert selected["hard_gate"] is False
    assert selected["deleted"] is False

    nonselected = module._classify_correlation_status(0.86, selected=False)
    assert nonselected["status"] == "watch_stateful"
    assert nonselected["hard_gate"] is False
    assert nonselected["deleted"] is False

    boundary = module._classify_correlation_status(0.85, selected=False)
    assert boundary["status"] != "watch_stateful"
