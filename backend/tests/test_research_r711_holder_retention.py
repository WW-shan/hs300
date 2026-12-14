import sys
from copy import deepcopy
from datetime import date
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r711_holder_retention as r

D = date.fromisoformat
NAMES = range(10)


def quarter(end, announced, names=NAMES):
    return [("A", D(end), D(announced), i, str(n)) for i, n in enumerate(names, 1)]


def panel(days, rows):
    source = pl.DataFrame(
        rows,
        schema=["symbol", "period_end", "announce_date", "holder_rank", "holder_name"],
        orient="row",
    )
    frame, counts = r._holder_panel([D(day) for day in days], ["A"], source)
    assert frame.schema == {"date": pl.Date, "symbol": pl.String, "raw": pl.Float64}
    return frame.rows(), counts


@pytest.mark.parametrize("prior", ["2024-04-12", "2024-04-15"])
def test_wait_for_both_announcements_and_take_latest_period(prior):
    rows = (
        quarter("2023-09-30", "2023-10-15")
        + quarter("2023-12-31", prior)
        + quarter("2024-03-31", "2024-04-12", [" 5 ", *range(6, 15)])
    )
    values, _ = panel(["2024-04-12", prior, "2024-04-16"], rows)
    assert values == [(D("2024-04-16"), "A", 0.5)]


@pytest.mark.parametrize("malformed", [range(9), [*range(9), " 8 "], [*range(9), "  "]])
def test_invalid_quarter_stops_previous_signal_and_breaks_next_pair(malformed):
    rows = (
        quarter("2023-12-31", "2024-03-20")
        + quarter("2024-03-31", "2024-04-11")
        + quarter("2024-05-31", "2024-06-03")
        + quarter("2024-06-30", "2024-08-05", malformed)
        + quarter("2024-09-30", "2024-10-09")
    )
    values, _ = panel(["2024-08-05", "2024-08-06", "2024-10-10"], rows)
    assert values == [(D("2024-08-05"), "A", 1.0)]


def test_deadline_and_missing_quarter_do_not_carry_or_skip():
    rows = (
        quarter("2023-12-31", "2024-03-20")
        + quarter("2024-03-31", "2024-04-11")
        + quarter("2024-09-30", "2024-10-09")
    )
    values, _ = panel(["2024-08-30", "2024-09-02", "2024-10-10"], rows)
    assert values == [(D("2024-08-30"), "A", 1.0)]


def test_new_round_uses_isolated_adapters_high_rank_and_control_for_missing():
    m = r._private_round(r)
    old = r.retest.source
    assert m.adapter is not old.adapter and m.engine is not old.engine
    assert m.control_engine is not old.control_engine and m.control_engine is not m.engine
    assert m.adapter.PREFIX == r.PREFIX and m.engine.RESEARCH_ID == r.RESEARCH_ID
    assert old.engine.FACTOR_DIRECTION == "low" and old.adapter.PREFIX == "r708_margin_flow"
    assert m.engine.candidate_spec()["factor_id"] == "r711_raw"
    assert m.engine.candidate_spec()["factor_direction"] == "high"
    assert m.snapshot_paths() == []
    n = 31
    panel = pl.DataFrame(
        {
            "date": [D("2024-09-02")] * n,
            "symbol": [str(i) for i in range(n)],
            "core_score": [50.0] * n,
            "_r657_rank_ep_raw": [1.0] * n,
            "_r657_rank_cash_quality_residual": [0.75] * n,
            **{f"_r635_core_rank_{k}": [0.5] * n for k in m.FACTORS},
            m.FACTOR_ID: [*map(float, range(n - 1)), None],
        }
    )
    scored = m.score_panel(panel)
    num = 6.5 + 0.25 * 0.75
    assert scored[m.CONTROL].to_list() == pytest.approx([100 * num / 13.25] * n)
    assert scored[m.CANDIDATE][0] == pytest.approx(100 * num / 13.30)
    assert scored[m.CANDIDATE][-2] == pytest.approx(100 * (num + 0.05) / 13.30)
    assert scored[m.CANDIDATE][-1] == pytest.approx(100 * num / 13.25)


def control_data(m, monkeypatch):
    specs = m.run_rows()
    windows = sorted({v["window"] for v in specs})
    params = dict(
        control_variant=m.CONTROL,
        control_rule="fixed",
        runtime_code_binding={"v": 1},
        windows=windows,
        run_budget=dict(runs=specs),
        score_diagnostics={"benchmark_source": "SH"},
        prepared_matrix_binding=dict(
            windows={w: w for w in windows}, score_binding={w: {m.CONTROL: w} for w in windows}
        ),
        execution_config_sha256=[str(i) for i in range(24)],
    )
    rows = [
        dict(
            v,
            run_id=str(i),
            manifest_sha256=f"m{i}",
            curve_sha256=f"c{i}",
            formal_evidence={"ok": True},
            profile=dict.fromkeys(r.retest.PROFILE_FIELDS, 0),
        )
        for i, v in enumerate(specs)
    ]
    monkeypatch.setattr(r.prior, "_manifest", lambda root, row: dict(config_sha256=row["run_id"]))
    return params, rows


def test_only_control_scores_are_compared_but_all_control_bindings_are_required(monkeypatch):
    m = r._private_round(r)
    old, rows = control_data(m, monkeypatch)
    params = deepcopy(old)
    params["prepared_matrix_binding"]["score_binding"]["full"][m.CANDIDATE] = "different"
    assert len(r._bind_controls(params, old, rows)) == 12
    for key, value in (
        ("runtime_code_binding", {}),
        ("score_diagnostics", {"benchmark_source": "wrong"}),
        ("execution_config_sha256", ["x"] * 24),
        ("control_rule", "different"),
    ):
        with pytest.raises(ValueError, match="R710"):
            r._bind_controls(dict(params, **{key: value}), old, rows)
    with pytest.raises(ValueError, match="R710"):
        r._bind_controls(params, old, rows[1:])
    params["prepared_matrix_binding"]["score_binding"]["full"][m.CONTROL] = "changed"
    with pytest.raises(ValueError, match="R710"):
        r._bind_controls(params, old, rows)


def test_report_keeps_formal_rows_and_compares_control_to_candidate_by_entry(monkeypatch):
    m = r._private_round(r)
    params, rows = control_data(m, monkeypatch)
    controls = r._bind_controls(params, params, deepcopy(rows))

    def trade(s, pnl):
        return dict(
            symbol=s,
            entry_date="2024-03-04",
            exit_date="2024-03-05",
            duration=1,
            entry_price=10,
            exit_price=11,
            entry_value=1000,
            exit_value=1000 + pnl,
            exit_reason="signal",
            shares=100,
            pnl_amount=pnl,
        )

    runs = {
        "|".join(row[k] for k in ("variant", "window", "cost")): dict(
            trades=[trade("A", -10)] if row["variant"] == m.CONTROL else [trade("B", 20)]
        )
        for row in rows
    }
    for row in controls.values():
        row["trades_sha256"] = r.runtime.canonical_sha256([trade("A", -10)])
    metrics = dict(design=params, runs=rows)
    name, data = r._compare(m, controls, runs, metrics)
    assert name == r.PREFIX + "_trade_changes.csv" and b"old_entry_value" in data
    assert b"added,B,2024-03-04" in data and b"removed,A,2024-03-04" in data
    assert metrics["trade_changes"]["rows"] == 24 and len(metrics["increments"]) == 12
    assert metrics["increments"][0]["trade_changes"]["net_pnl_delta"] == 30
    assert all(row["formal_evidence"] == {"ok": True} for row in rows)
    rows[0]["profile"]["trade_count"] += 1
    with pytest.raises(ValueError, match="R710"):
        r._compare(m, controls, runs, metrics)


def test_binding_only_dispatch_and_signal_calendar(monkeypatch):
    m = r._private_round(r)
    monkeypatch.setattr(r, "_private_round", lambda spec: m)
    dates = [D("2022-04-29"), D("2022-05-05"), D("2026-10-15"), D("2026-11-05"), D("2026-11-06")]

    def raw_factor(days, symbols):
        assert days == [dates[1], dates[3]] and symbols == ["A"]
        return pl.DataFrame(dict(date=days, symbol=["A", "A"], raw=[1.0, 0.0])), dict(available=2)

    def prepare(module):
        frame = module.margin_panel(pl.DataFrame(dict(date=dates, symbol=["A"] * 5)))
        assert frame.columns == ["date", "symbol", "r711_raw"]
        return dict(score_diagnostics={})

    def design(m, spec, original, loaded):
        assert loaded["score_diagnostics"]["raw_source"] == {"available": 2}
        return dict(parameters=dict(score_fingerprint="abc"))

    monkeypatch.setattr(r, "raw_factor", raw_factor)
    monkeypatch.setattr(r.retest, "prepare", prepare)
    monkeypatch.setattr(r, "_design", design)
    monkeypatch.setattr(m, "study", lambda *args: pytest.fail("premature study"))
    r.main(["--binding-check"])


def test_publish_wraps_private_analysis_and_preserves_contract(monkeypatch):
    m = r._private_round(r)
    params, rows = control_data(m, monkeypatch)
    params["score_diagnostics"]["candidate_coverage_full"] = 0.9
    params["score_diagnostics"]["raw_source"] = dict(available=9, stock_days=10)
    raw = {
        row["variant"] + "|" + row["window"] + "|" + row["cost"]: dict(trades=[]) for row in rows
    }
    for row in rows:
        row["trades_sha256"] = r.runtime.canonical_sha256([])
    controls = r._bind_controls(params, params, deepcopy(rows))
    gates = dict(not_run_as_confirmation=True, validation_status="diagnostic_only")
    metrics = dict(
        design=params,
        runs=rows,
        standard_validation=dict(m.adapter.VALIDATION, schema_version=1, artifacts=[]),
        train_daily_rank_correlations={"core_score": dict(mean=0.2)},
        train_comparison={"continuous": {"annual_excess_delta": 0.0}},
    )
    result = m.engine.ResearchResultEnvelope(
        research_id=m.RESEARCH_ID,
        research_type=m.RESEARCH_TYPE,
        runner=m.RUNNER,
        runner_sha256="a" * 64,
        preregistration_sha256="b" * 64,
        generated_at="2026-12-15T00:00:00Z",
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results=gates,
        known_limits=m.LIMITS,
        negative_knowledge=["old"],
        output_policy=r.runtime.output_policy(),
    )

    def study(loaded, plan, digest):
        _, charts = m.adapter._analysis(raw, {})
        return m.engine.publish_research_artifacts(
            r.ROOT / "data",
            result=result,
            markdown="# R708 月末单日融资买入占比\n加融资流量",
            attachments=charts,
        )

    chart = (m.PREFIX + "_parameter.png", b"chart")
    monkeypatch.setattr(m.adapter, "_analysis", lambda runs, sel: ("ok", [chart]))
    monkeypatch.setattr(m.engine, "publish_research_artifacts", lambda root, **kwargs: kwargs)
    out = r._study(m, r, study, {"r710_controls": controls}, {"parameters": params}, "b" * 64)
    assert out["result"].negative_knowledge == [r.NEGATIVE]
    assert out["result"].metrics["design"] == params and out["result"].gate_results == gates
    assert out["result"].metrics["train_comparison"] == metrics["train_comparison"]
    assert (
        out["attachments"][0] == chart
        and out["attachments"][1][0] == m.PREFIX + "_trade_changes.csv"
    )
    assert "融资" not in out["markdown"] and r.TITLE in out["markdown"]


def test_preregistration_uses_private_r708_design_and_binds_r710_without_margin_data(monkeypatch):
    from app.factor_research.research_contract import _REPRODUCIBILITY_RUNTIME_FILES

    m = r._private_round(r)
    params, rows = control_data(m, monkeypatch)
    sha = "a" * 64
    windows = params["windows"]
    loaded = dict(
        p5=r.retest.source,
        input_hashes={"kline_tree_" + w: sha for w in windows},
        current_runtime_binding=dict(
            code_sha256=sha, files=dict.fromkeys(_REPRODUCIBILITY_RUNTIME_FILES, sha)
        ),
        prepared_matrix={w: dict(symbols=1, dates=2, rows=2, close_sha256=sha) for w in windows},
        score_binding={w: dict.fromkeys(m.engine.VARIANTS, sha) for w in windows},
        score_diagnostics=dict(benchmark_source="SH", raw_source=dict(source_sha256=sha)),
    )
    monkeypatch.setattr(m.runtime, "sha256", lambda path: sha)
    monkeypatch.setattr(m.runtime, "verify_sidecar", lambda path: sha)
    monkeypatch.setattr(m, "config_digest", lambda loaded, row: str(m.run_rows().index(row)))
    old = m.design(loaded)
    old.update(research_id="R710", runner=r.retest.RUNNER)
    old["parameters"]["candidate_binding"] = {"factor_id": "r708_raw"}
    for row in rows:
        row["trades_sha256"] = "c" * 64
    pre = r.prior.ResearchPreregistration.model_validate(old)
    result = m.engine.ResearchResultEnvelope(
        research_id="R710",
        research_type=m.RESEARCH_TYPE,
        runner=r.retest.RUNNER,
        runner_sha256=sha,
        preregistration_sha256="b" * 64,
        generated_at=pre.created_at,
        conclusion="diagnostic_only",
        metrics=dict(
            design=pre.parameters,
            runs=rows,
            standard_validation=dict(m.adapter.VALIDATION, schema_version=1, artifacts=[]),
        ),
        gate_results={"no_observed_deficits": True},
        known_limits=m.LIMITS,
        output_policy=r.runtime.output_policy(),
    )
    monkeypatch.setattr(
        r.prior,
        "_read_verified_sidecar",
        lambda path: (
            ("b" * 64, pre.model_dump_json())
            if path == r.retest.PREREG
            else ("c" * 64, result.model_dump_json())
        ),
    )
    plan = r._design(m, r, m.design, loaded)
    bound = plan["parameters"]
    assert plan["input_hashes"]["r711_plan_sha256"] == sha
    assert "r708_plan_sha256" not in plan["input_hashes"]
    assert (
        len(bound["r710_controls"]) == 12 and bound["source_results"][r.retest.PREFIX] == "c" * 64
    )
    assert bound["candidate_binding"]["factor_id"] == "r711_raw" and bound["score_fingerprint"]
    assert "融资" not in str(plan) and "r708_raw" not in str(plan)
    result.gate_results["no_observed_deficits"] = False
    with pytest.raises(ValueError, match="R710"):
        r._design(m, r, m.design, loaded)
