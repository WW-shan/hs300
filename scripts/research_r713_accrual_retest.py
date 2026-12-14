#!/usr/bin/env python3
"""R713 retests the single R683 accrual tilt on R710's corrected static control."""

import json
import sys
from hashlib import sha256

import polars as pl
import research_r711_holder_retention as shared
from app.backtest.fundamentals import attach_fundamental_factors, load_fundamental_snapshot

ROOT = shared.ROOT
RESEARCH_ID = "R713"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r713_accrual_retest"
RUNNER = "scripts/research_r713_accrual_retest.py"
PLAN = "docs/research-audits/2026-12-15-r713-accrual-retest-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r713_accrual_retest_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
WATCH = ROOT / "data/factor_research/sets/research_ep_gated_v1/versions/v0010.json"
FACTOR_ID = "accrual"
CANDIDATE = "static13_cq_accrual_low_rank_core_residual_w0p05"
RAW_RANK = "_r713_accrual_low_rank"
RESIDUAL = "_r713_accrual_residual"
TITLE = "低应计残差复核"
FORMULA = (
    "应计项 = (TTM 净利润 − TTM 经营现金流净额) / 正的期末总资产。"
    "当期三表归一公告日中最晚者后的首个交易日收盘可用，次日开盘交易。"
    "逐日低向分位对 rank(core_score) 带截距回归，至少 30 对。残差高向分位加权 0.05，缺值保留对照分。"
)
QUESTION = "在 R710 修正开盘顺序并关闭宏观开关后，R683 的低应计残差能否继续提高组合成本后收益？"
HYPOTHESIS = (
    "资产缩放在微利和亏损时仍可反映利润与现金流的差异。按 R683 原定义加权 0.05，"
    "预期相对静态对照提高训练三折平均年化超额和复合收益。"
)
NEGATIVE = "低应计与现金质量同轴。只复核 R683 的一项假设，不继承 R661A 事后状态标签，不按结果换方向或权重。"
LIMITS = [
    shared.LIMITS[0],
    "财报可能修订，部分公告日用法定期限加三天重建，按 reconstruction_proxy 处理。"
    "共享快照按生效日取值。近期 281 只股票的 2025 年报应计生效晚于 2026 一季报，可能回用旧年报。",
    "现金质量已含应计项。原始秩与残差秩不能视作独立样本。R683 训练入选、验证未确认。",
    "宏观开关、开盘顺序及基准日期口径较旧研究有变。仅比较同期候选与静态对照，不对新旧差额做单项归因。",
    *shared.LIMITS[2:],
]


def raw_factor(dates, symbols):
    pool = sha256(b"".join(s.encode() + b"\0" for s in sorted(symbols))).hexdigest()
    if (
        pool != shared.POOL_SHA256
        or not dates
        or dates != sorted(set(dates))
        or dates[-1] > shared.CUTOFF
    ):
        raise ValueError("Expected R710 pool and ordered historical signal dates")
    snapshot = load_fundamental_snapshot(ROOT / "data")
    if snapshot is None:
        raise ValueError("R713 financial snapshot unavailable")
    grid = pl.DataFrame({"symbol": symbols}).join(pl.DataFrame({"date": dates}), how="cross")
    panel = attach_fundamental_factors(grid.sort("symbol", "date"), snapshot, [FACTOR_ID])
    raw = (
        panel.filter(pl.col(FACTOR_ID).is_finite())
        .select("date", "symbol", pl.col(FACTOR_ID).alias("raw"))
        .sort("date", "symbol")
    )
    return raw, dict(stock_days=grid.height, available=raw.height)


def _bind_r683(plan):
    params, hashes = plan["parameters"], plan["input_hashes"]
    hashes["r683_preregistration"], old, _, _ = shared.prior._source(ROOT, "R683")
    hashes["r683_watch_v10"], raw = shared.prior._read_verified_sidecar(WATCH)
    hashes["r683_amendment"] = shared.runtime.verify_sidecar(
        PREREG.with_name("r683_result_label_amendment_2026-12-13.json")
    )
    watch = json.loads(raw)
    (member,) = [v for v in watch["members"] if v["factor_id"] == FACTOR_ID]
    scope = watch["scope"]
    policy = old["parameters"]["candidate_policy"]
    candidate = params["candidate_binding"]
    if not (
        candidate["factor_id"] == policy["factor_id"] == "accrual"
        and candidate["factor_direction"] == policy["direction"] == member["direction"] == "low"
        and candidate["candidate_weight"] == policy["candidate_weight"] == member["weight"] == 0.05
        and candidate["factor_mode"] == policy["mode"] == "rank-core-residual"
        and candidate["missing_policy"] == policy["missing_policy"]
        and member["membership_status"] == "watch"
        and member["research_only"]
        and scope["r683_source_result_sha256"]
        == "sha256:" + params["source_results"]["r683_accrual"]
    ):
        raise ValueError("R683 candidate, registration or source drift")
    candidate.update(
        definition_fingerprint=scope["r683_candidate_catalog_definition_fingerprint"],
        resolver_fingerprint=member["definition_fingerprint"],
        residual_semantics=policy["residual_semantics"],
    )
    params["candidate_policy"] = policy


def _round():
    spec = sys.modules[__name__]
    m = shared._private_round(spec)
    m.SOURCES = (*m.SOURCES, "r683_accrual")
    engine = m.engine
    engine.FACTOR_DIRECTION, engine.FACTOR_MODE = "low", "rank-core-residual"
    engine.RAW_RANK_FIELD = "_r713_accrual_residual_high_rank"
    direct_rank, design, study, report = engine.candidate_rank_frame, m.design, m.study, m.report

    def rank(frame):
        # R708 passes this final column to both scoring and diagnostics.
        directed = direct_rank(frame).rename({engine.RAW_RANK_FIELD: RAW_RANK})
        return m.adapter.scoring.residualize_candidate_rank(
            directed, RAW_RANK, RESIDUAL, engine.RAW_RANK_FIELD
        )[0]

    def prepare():
        loaded = shared._prepare(m, spec)
        train = engine._window_rows(loaded["panel"], *shared.runtime.OUTER_WINDOWS["train"])
        loaded["score_diagnostics"]["train_raw_residual_daily_rank_correlation"] = (
            m.adapter._daily_correlation(train, RAW_RANK, engine.RAW_RANK_FIELD)
        )
        return loaded

    def bind(loaded):
        plan = shared._design(m, spec, design, loaded)
        _bind_r683(plan)
        return shared.prior.ResearchPreregistration.model_validate(plan).model_dump(mode="json")

    def summary(metrics):
        diag = metrics["design"]["score_diagnostics"]["train_raw_residual_daily_rank_correlation"]
        return (
            report(metrics)
            + f"训练期低向原始秩与残差秩的日均相关 {diag['mean']}，有效 {diag['n_dates']} 天。\n"
        )

    engine.candidate_rank_frame = rank
    m.prepare, m.design, m.report = prepare, bind, summary
    m.study = lambda loaded, plan, digest: shared._study(m, spec, study, loaded, plan, digest)
    return m


def main(argv=None):
    return _round().main(argv)


if __name__ == "__main__":
    main()
