import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r716_training_path_attribution as r


def test_replay_grid_has_five_variants_and_four_training_windows():
    rows = r.replay_binding()
    assert len(rows) == 20
    assert {row["candidate"] for row in rows} == set(r.CANDIDATES)
    assert {row["window"] for row in rows} == set(r.WINDOWS)


def test_window_paths_counts_cross_year_and_forced_end_positions():
    run = {
        "profile": {"end": "2024-12-31"},
        "trades": [
            {"entry_date": date(2023, 11, 1), "exit_date": date(2024, 1, 5)},
            {"entry_date": date(2024, 12, 1), "exit_date": date(2024, 12, 31)},
        ],
    }
    assert r._window_paths(run) == {
        "cross_year_trades": 1,
        "forced_end_exits": 1,
        "trade_count": 2,
    }


def test_fixed_attribution_receipt_passes_standard_validation():
    from app.factor_research.standard_validation import check_standard_validation_constraints

    assert check_standard_validation_constraints(
        r.standard_validation(), research_type="attribution"
    )["pass"]
