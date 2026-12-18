import json
from collections import Counter
from pathlib import Path

import pytest


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import research_r804c_conditional_impact as m

    return m


def sources(m):
    return [
        row
        for p in (m.design.T_PREREG, m.design.M_PREREG)
        for row in json.loads(p.read_bytes())["parameters"]["run_plan"]
    ]


def test_exact_control_and_candidate_before_changes(runner):
    rows = sources(runner)
    plan = runner.grid(rows)
    assert [a for a, _ in plan] == ["legacy"] * 24 + ["current"] * 24 + ["past252"] * 12
    assert all(row["variant"] == runner.axis.CANDIDATE for _, row in plan[48:])
    with pytest.raises(ValueError, match="grid drift"):
        runner.grid([*rows[:-1], rows[0]])


def test_unverified_remote_rejected(runner, monkeypatch):
    monkeypatch.setattr(
        runner.subprocess,
        "check_output",
        lambda cmd, **kwargs: b"old" if "ls-remote" in cmd else b"new",
    )
    with pytest.raises(ValueError, match="not verified"):
        runner.require_push()


def test_conditional_comparisons_and_publication(runner, monkeypatch):
    m = runner
    p = json.loads(m.design.T_PREREG.read_bytes())
    profile = dict.fromkeys(m.base.r710.PROFILE_FIELDS, 0)
    runs = []
    for i, (arm, row) in enumerate(m.grid(sources(m))):
        runs.append(
            dict(
                row,
                matcher_version=arm,
                run_id=str(i),
                profile=dict(profile, annualized_return=i),
                official_profile=profile,
                trades_sha256=str(i),
                curve_sha256=str(i),
            )
        )
    monkeypatch.setattr(
        m.base.r708.engine, "publish_research_artifacts", lambda *args, **kwargs: kwargs
    )
    published = m.publish(p, "0" * 64, "a" * 40, runs, {})
    receipt = published["result"]
    assert receipt.conclusion == "diagnostic_only"
    rows = receipt.metrics["comparisons"]
    assert Counter(row["axis"] for row in rows) == {
        "terminal": 24,
        "macro": 12,
        "corrected_increment": 12,
    }
    for row in rows:
        before, after = runs[int(row["before"])], runs[int(row["after"])]
        assert before["window"] == after["window"] and before["cost"] == after["cost"]
        assert row["delta"]["annualized_return"] == int(row["after"]) - int(row["before"])
        assert before["matcher_version"] == ("legacy" if row["axis"] == "terminal" else "current")
        if row["axis"] == "corrected_increment":
            assert before["variant"] == m.axis.CONTROL and after["variant"] == m.axis.CANDIDATE
        else:
            assert before["variant"] == after["variant"]
