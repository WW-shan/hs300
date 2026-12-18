from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/research_r807_corrected_r714_replay.py"


def mod():
    s = importlib.util.spec_from_file_location("r807", SCRIPT)
    assert s and s.loader
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def _mock_current_rebuild(monkeypatch, m):
    import copy

    old = m.load_old()[0]
    monkeypatch.setattr(m, "current_versions", lambda: ({"local": True}, {"local": True}, {}))
    monkeypatch.setattr(m.r714, "preregistration_payload", lambda *_: copy.deepcopy(old))


def test_design_binding_is_schema_valid_and_disabled(monkeypatch):
    m = mod()
    _mock_current_rebuild(monkeypatch, m)
    p = m.payload()
    m.r714.r710.prior.ResearchPreregistration.model_validate(p)
    assert p["research_id"] == "R807"
    assert p["gates"]["execution_enabled"] is False
    assert p["parameters"]["published_baseline_reference"]["source_r714_preregistration_sha256"] == m.sha256(m.OLD)
    assert p["input_hashes"]["new_fundamentals_file_sha256"]
    assert p["parameters"]["score_fingerprint"]
    assert "old_replay_binding" not in p["parameters"]
    assert p["parameters"]["old_curve_replay_required"] is False
    assert "不执行旧曲线" in p["falsification_checks"][0]


def test_design_check_reports_no_execution(monkeypatch):
    m = mod()
    _mock_current_rebuild(monkeypatch, m)
    out = m.design_check()
    assert out["schema_valid"] is True
    assert out["execution_enabled"] is False
    assert out["planned_runs"] == 60


def test_r807_has_its_own_plan_and_hash_binding(monkeypatch):
    m = mod()
    _mock_current_rebuild(monkeypatch, m)
    p = m.payload()
    assert p["parameters"]["plan"] == m.PLAN
    assert p["input_hashes"][m.PLAN] == m.sha256(m.ROOT / m.PLAN)
    assert m.UPSTREAM_PLAN not in p["input_hashes"]


def test_fixed_universe_is_reconstructed_from_verified_r630():
    m = mod()
    current = m.frozen_r630_members()
    assert current["count"] == 300
    assert len(current["symbols"]) == 300
    assert len(current["names"]) == 300


def test_selected_universe_uses_r630_frozen_283_table():
    universe = mod().frozen_r630_universe()
    assert len(universe["selected_symbols"]) == 283
    assert len(universe["coverage_table"]) == 300


def test_freeze_uses_explicit_target(monkeypatch, tmp_path: Path):
    m = mod()
    target = tmp_path / "r807.json"
    calls = {}

    def write(path, raw):
        calls["path"] = path
        calls["raw"] = raw

    _mock_current_rebuild(monkeypatch, m)
    monkeypatch.setattr(m, "PREREG", target)
    monkeypatch.setattr(m.r714.r710.source.engine, "_write_immutable", write)
    m.freeze()
    assert calls["path"] == target
    assert b'"execution_enabled": false' in calls["raw"]


def test_run_uses_current_paths_without_old_curve_replay(monkeypatch, tmp_path: Path):
    from contextlib import nullcontext

    m = mod()
    frozen = {"created_at": "2026-01-01T00:00:00Z", "parameters": {"source_results": {"source": "abc"}}, "runner_sha256": "f" * 64}
    monkeypatch.setattr(m, "PREREG", tmp_path / "prereg.json")
    monkeypatch.setattr(m, "_verify_frozen", lambda: (frozen, "d" * 64))
    monkeypatch.setattr(m, "load_old", lambda: ({}, "e" * 64))
    monkeypatch.setattr(m, "convert_payload", lambda source, _digest: frozen)
    monkeypatch.setattr(m.r714, "load_versions", lambda: ({}, {}, {}))
    monkeypatch.setattr(m.r714, "preregistration_payload", lambda *_: {})
    from types import SimpleNamespace

    monkeypatch.setitem(
        __import__("sys").modules,
        "preflight_r805_member_prefix",
        SimpleNamespace(scoped_matrix_cache=lambda: nullcontext()),
    )

    rows = {}
    for key, row in m.r714.formal_rows():
        rows[(key, row["variant"], row["window"], row["cost"])] = {"run_id": key, "profile": {}}
    calls = {"run_new": 0, "publish": 0}

    def current_runs(_loaded):
        calls["run_new"] += 1
        return rows

    def forbidden_old_replay(_loaded):
        raise AssertionError("R807 must not replay or require old frozen curves")

    monkeypatch.setattr(m.r714, "run_new", current_runs)
    monkeypatch.setattr(m.r714, "replay_old", forbidden_old_replay)
    monkeypatch.setattr(m, "analyze_current_runs", lambda *_: ({"selections": {}, "validation_confirmation": {}, "published_r714_baseline": {"result_sha256": "a" * 64}}, []))
    monkeypatch.setattr(m.r714.r708.engine, "ResearchResultEnvelope", lambda **kwargs: kwargs)

    def publish(*_args, **_kwargs):
        calls["publish"] += 1
        return "published"

    monkeypatch.setattr(m.r714.r708.engine, "publish_research_artifacts", publish)
    assert m.run() == "published"
    assert calls == {"run_new": 1, "publish": 1}
