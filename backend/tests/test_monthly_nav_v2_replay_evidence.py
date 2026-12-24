"""Integrity checks for the versioned corrected R343-R349 replay evidence."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assert_sidecar(path: Path) -> None:
    expected = path.with_name(path.name + ".sha256").read_text(encoding="ascii").split()[0]
    assert digest(path) == expected


def test_corrected_replays_are_hash_bound_and_preserve_frozen_evidence():
    replay_files = [
        "run_r343_gold_trend_proxy_v2.py",
        "r343_gold_trend_proxy_v2_preregistration.json",
        "r343_gold_trend_proxy_v2.json",
        "run_r344_extended_window_v2.py",
        "r344_extended_window_v2_preregistration.json",
        "r344_extended_window_v2.json",
        "run_r349_defensive_dual_momentum_v2.py",
        "r349_defensive_dual_momentum_v2_preregistration.json",
        "r349_defensive_dual_momentum_v2.json",
        "2026-12-25-monthly-nav-v2-replay-audit.md",
    ]
    for name in replay_files:
        path = EVIDENCE / name
        assert path.is_file(), name
        assert_sidecar(path)

    strategies = {
        "strategy_A": ROOT / "data/strategies/ai/ai_hs300_macro_gate_quality.py",
        "strategy_B": ROOT / "data/strategies/ai/ai_hs300_industry_relative_strength_quality_h20_sl20.py",
        "strategy_C": ROOT / "data/strategies/ai/ai_hs300_quality_momentum_broad_h60.py",
    }
    for prereg_name, runner_name, result_name in (
        ("r343_gold_trend_proxy_v2_preregistration.json", "run_r343_gold_trend_proxy_v2.py", "r343_gold_trend_proxy_v2.json"),
        ("r344_extended_window_v2_preregistration.json", "run_r344_extended_window_v2.py", "r344_extended_window_v2.json"),
        ("r349_defensive_dual_momentum_v2_preregistration.json", "run_r349_defensive_dual_momentum_v2.py", "r349_defensive_dual_momentum_v2.json"),
    ):
        prereg = json.loads((EVIDENCE / prereg_name).read_text(encoding="utf-8"))
        result = json.loads((EVIDENCE / result_name).read_text(encoding="utf-8"))
        assert prereg["artifact_sha256"]["runner"] == digest(EVIDENCE / runner_name)
        assert prereg["artifact_sha256"]["helper"] == digest(EVIDENCE / "monthly_sleeve_nav_v2.py")
        for key, path in strategies.items():
            assert prereg["artifact_sha256"][key] == digest(path)
        assert result["preregistration_sha256"] == digest(EVIDENCE / prereg_name)

    assert json.loads((EVIDENCE / "r343_gold_trend_proxy_v2.json").read_text())["all_pass"] is True
    assert json.loads((EVIDENCE / "r344_extended_window_v2.json").read_text())["all_pass"] is False
    assert json.loads((EVIDENCE / "r349_defensive_dual_momentum_v2.json").read_text())["all_pass"] is False

    for frozen in (
        "run_r343_gold_trend_proxy.py",
        "r343_gold_trend_proxy.json",
        "run_r344_extended_window.py",
        "r344_extended_window.json",
        "run_r349_defensive_dual_momentum.py",
        "r349_defensive_dual_momentum.json",
    ):
        assert_sidecar(EVIDENCE / frozen)
