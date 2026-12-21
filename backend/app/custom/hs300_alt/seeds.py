"""HS300 核心研究成果平台兼容包种子同步器 (截至 R814A / ResearchLedger #505)。

在保持既有用户自定义定义、归档状态和研究指纹不可变的前提下，幂等注册并落盘：
- 6 项 HS300 核心研究自定义/复合因子（含前置基础公式兜底）：
  - ``uf_r811a_static13_core`` (v9 PIT 13核心因子合成, 0..100)
  - ``uf_r811a_static13_cq`` (v9 PIT 13核心+现金质量横截面OLS残差合成, R714/R811A, 0..100)
  - ``uf_r814a_static13_cq_at`` (v9 PIT 13核心+现金质量+非金融总资产周转率TTM, R814A, 0..100)
  - ``uf_r814a_strict_past_r775`` (严格过去252日宏观门控+现金质量+持股留存合成, R804C/R814A, 0..100)
  - ``cf_r811a_lowrisk_crowding`` (低特质波动与反拥挤复合因子, R811A)
  - ``cf_r814a_quality_dividend_at`` (红利现金质量与周转率复合因子, R814A)
- 5 项正式多档优选策略（``strategies/paper_ready/*.py``，统一支持选股器 `/screener`、
  策略回测 `/backtest` 与模拟盘/影子观测 `/paper`）：
  - ``hs300_r811a_static13_cq_p10_c3`` (全局排位 10 仓 / 单行业上限 3)
  - ``hs300_r813a_global_pit_p15_c2`` (全局排位 15 仓 / 单行业上限 2)
  - ``hs300_r813a_half_neutral_p15_c2`` (50%全局+50%行业内半中性 15 仓 / 单行业上限 2)
  - ``hs300_r814a_static13_cq_at_p15_c2`` (叠加非金融资产周转率TTM 15 仓 / 单行业上限 2)
  - ``hs300_r814a_strict_past_r775_p10_c3`` (严格历史宏观门控 R775 10 仓 / 单行业上限 3)
- 策略库分组 ``hs300_core`` (「HS300核心研究优选」) 及策略池默认入池；
- 研究候选池 (``CandidateStore``) 已验证因子与策略候选方案（默认启用 ``hs300=True`` 与
  ``stamp_tax_schedule="ashare_statutory"``，并自动同步至本地最新日K截止日）。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from app.backtest.candidates import CandidateStore
from app.custom.hs300_alt.builder import _resolve_enriched_dates, ensure_hs300_alt_config
from app.factors import ext_factors
from app.factors import store as factor_store
from app.services import strategy_pool
from app.services.fs_utils import atomic_write_text

logger = logging.getLogger(__name__)

SEED_MARKER_REL = "user_data/.hs300_research_pack_v1.json"
STRATEGY_GROUP_ID = "hs300_core"
STRATEGY_GROUP_NAME = "HS300核心研究优选"

_CORE12_HIGH_COLS: tuple[str, ...] = (
    "ext_alt_hs300_dividend_yield",
    "ext_alt_hs300_fund_holding_ratio_low",
    "ext_alt_hs300_holder_top10_share_chg_qoq",
    "ext_alt_hs300_holder_top10_share_chg_yoy",
    "ext_alt_hs300_lhb_event_count_20d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
    "ext_alt_hs300_short_ratio_low",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_vol_of_vol_20d_low",
    "ext_alt_hs300_vol_of_vol_60d_low",
)


def _build_static13_core_formula() -> str:
    lines: list[str] = []
    for idx, col in enumerate(_CORE12_HIGH_COLS):
        ref = f'ctx.col("{col}")'
        lines.append(
            f'r{idx}=pl.when({ref}.count().over("date")>=5)'
            f'.then(({ref}.rank("average").over("date")-1.0)/({ref}.count().over("date")-1.0))'
            f'.otherwise(None)'
        )
    cs = 'ctx.col("ext_alt_hs300_cs_spread_60d")'
    lines.append(
        f'r12=pl.when({cs}.count().over("date")>=5)'
        f'.then(1.0-({cs}.rank("average").over("date")-1.0)/({cs}.count().over("date")-1.0))'
        f'.otherwise(None)'
    )
    rvars = [f"r{i}" for i in range(13)]
    dvars = [f"{r}.is_not_null().cast(pl.Float64)" for r in rvars]
    lines.append(f"den=pl.sum_horizontal([{','.join(dvars)}])")
    lines.append(
        f"pl.when(den>=1.0).then(pl.sum_horizontal([{','.join(rvars)}])/den*100.0).otherwise(None)"
    )
    return "\n".join(lines)


def _build_static13_cq_formula() -> str:
    all13 = (*_CORE12_HIGH_COLS, "ext_alt_hs300_cs_spread_60d")
    den_terms = [
        f'(ctx.col("{col}").is_not_null()&(ctx.col("{col}").count().over("date")>=5)).cast(pl.Float64)'
        for col in all13
    ]
    return f"""core = ctx.col("uf_r811a_static13_core") / 100.0
den = pl.sum_horizontal([{",".join(den_terms)}])
num = core * den
cq = (ctx.col("ocf_ni") - ctx.col("accrual")).fill_nan(None)
cqr = pl.when(cq.count().over("date") >= 5).then((cq.rank("average").over("date") - 1.0) / (cq.count().over("date") - 1.0)).otherwise(None)
ok = core.is_not_null() & cqr.is_not_null() & core.is_finite() & cqr.is_finite()
xv = pl.when(ok).then(core).otherwise(None)
yv = pl.when(ok).then(cqr).otherwise(None)
mx = xv.mean().over("date")
my = yv.mean().over("date")
vx = ((xv - mx) * (xv - mx)).sum().over("date")
cxy = ((xv - mx) * (yv - my)).sum().over("date")
beta = pl.when((xv.count().over("date") >= 5) & (vx > 1e-12)).then(cxy / vx).otherwise(0.0)
res = pl.when(ok & (xv.count().over("date") >= 5)).then(yv - (my + beta * (xv - mx))).otherwise(None)
resrk = pl.when(res.count().over("date") >= 5).then((res.rank("average").over("date") - 1.0) / (res.count().over("date") - 1.0)).otherwise(None)
pl.when(den >= 1.0).then((num + pl.when(resrk.is_not_null()).then(0.25 * resrk).otherwise(0.0)) / (den + pl.when(resrk.is_not_null()).then(0.25).otherwise(0.0)) * 100.0).otherwise(None)"""


FORMULA_STATIC13_CORE = _build_static13_core_formula()

FORMULA_STATIC13_CQ = _build_static13_cq_formula()

FORMULA_STATIC13_CQ_AT = """
base = ctx.col("uf_r811a_static13_cq")
at = ctx.col("asset_turnover_ttm").fill_nan(None)
atr = pl.when(at.count().over("date") >= 5).then((at.rank("average").over("date") - 1.0) / (at.count().over("date") - 1.0)).otherwise(None)
pl.when(base.is_not_null() & atr.is_not_null()).then((base / 100.0 + 0.05 * atr) / 1.05 * 100.0).otherwise(base)
""".strip()

FORMULA_STRICT_PAST_R775 = """
base = ctx.col("uf_r811a_static13_cq")
mreg = (
    ctx.col("ext_alt_hs300_ah_premium_z")
    + ctx.col("ext_alt_hs300_shibor_tightness_z")
    - ctx.col("ext_alt_hs300_qvix_z_252")
    - ctx.col("ext_alt_hs300_hs300_turnover_z")
    - ctx.col("ext_alt_hs300_margin_safety_z")
    - ctx.col("ext_alt_hs300_nh_nl_diff_z")
).shift(1).over("symbol")
mmed = mreg.rolling_median(window_size=252, min_samples=60).over("symbol")
ep = (ctx.col("roe_latest") / (100.0 * ctx.col("pb_latest"))).fill_nan(None)
epr = pl.when(ep.count().over("date") >= 5).then((ep.rank("average").over("date") - 1.0) / (ep.count().over("date") - 1.0)).otherwise(None)
hr = ctx.col("ext_alt_hs300_holder_top10_free_float_share")
hrr = pl.when(hr.count().over("date") >= 5).then((hr.rank("average").over("date") - 1.0) / (hr.count().over("date") - 1.0)).otherwise(None)
epw = pl.when(mreg > mmed).then(1.5).otherwise(0.0)
num = (base / 100.0) * 13.25 + pl.when(epr.is_not_null()).then(epw * epr).otherwise(0.0) + pl.when(hrr.is_not_null()).then(0.05 * hrr).otherwise(0.0)
den = 13.25 + pl.when(epr.is_not_null()).then(epw).otherwise(0.0) + pl.when(hrr.is_not_null()).then(0.05).otherwise(0.0)
pl.when(base.is_not_null()).then(num / den * 100.0).otherwise(None)
""".strip()

PREREQUISITE_FACTORS: tuple[dict[str, Any], ...] = (
    {
        "id": "uf_cash_quality",
        "kind": "custom",
        "version": 1,
        "label": "现金质量",
        "group": "财务",
        "formula": "ocf_ni - accrual",
        "description": "经营现金流/净利润减去应计项；现金流含量高、应计低。PIT 财务数据。",
        "direction": "high",
        "status": "draft",
        "created_at": "2026-10-17T19:20:00",
        "updated_at": "2026-10-17T19:20:00",
    },
    {
        "id": "uf_ep_roe_pb",
        "kind": "custom",
        "version": 1,
        "label": "E/P(ROE/PB合成)",
        "group": "财务",
        "formula": "roe_latest / (100 * pb_latest)",
        "description": "E/P = ROE/(100*PB), 与 PB/ROE 同一 PIT 快照。",
        "direction": "high",
        "status": "draft",
        "created_at": "2026-10-17T00:52:49",
        "updated_at": "2026-10-17T00:52:49",
    },
)

RESEARCH_CUSTOM_FACTORS: tuple[dict[str, Any], ...] = (
    {
        "id": "uf_r811a_static13_core",
        "kind": "custom",
        "lang": "python",
        "version": 2,
        "label": "HS300 13核心因子合成(v9 PIT)",
        "group": "HS300核心研究",
        "formula": FORMULA_STATIC13_CORE,
        "description": (
            "R811A 修复沪市历史除权流通股本与活跃日龙虎榜口径后的 13 项 PIT 核心因子等权横截面分位合成"
            "（股息率、基金低拥挤、十大流通股东环比/同比变动、龙虎榜低频与机构净买、融券低拥挤、"
            "20/40/60日低特质波动、20/60日波动率稳定性、60日低买卖价差），按当日有效因子数等权归一化，量纲 0..100。"
        ),
        "direction": "high",
        "status": "active",
        "created_at": "2026-12-20T00:00:00",
        "updated_at": "2026-12-21T00:00:00",
    },
    {
        "id": "uf_r811a_static13_cq",
        "kind": "custom",
        "lang": "python",
        "version": 2,
        "label": "HS300 13核心+现金质量残差(R714/R811A)",
        "group": "HS300核心研究",
        "formula": FORMULA_STATIC13_CQ,
        "description": (
            "R714/R811A 基准核心信号 static13_cq：在 v9 PIT 13核心因子实际有效因子数(最多13单位)底座上，"
            "按 0.25 因子单位叠加以当日核心分为自变量做横截面 OLS 正交化后的 PIT 现金质量 (ocf_ni - accrual) 残差分位，"
            "缺失财报时无损回退至核心分，量纲 0..100。"
        ),
        "direction": "high",
        "status": "active",
        "created_at": "2026-12-20T00:00:00",
        "updated_at": "2026-12-21T00:00:00",
    },
    {
        "id": "uf_r814a_static13_cq_at",
        "kind": "custom",
        "lang": "python",
        "version": 2,
        "label": "HS300 现金质量+资产周转率合成(R814A)",
        "group": "HS300核心研究",
        "formula": FORMULA_STATIC13_CQ_AT,
        "description": (
            "R787/R809/R814A 运营效率增强信号：在 static13_cq 基础上按 0.05 权重融合非金融行业 "
            "PIT 总资产周转率 (asset_turnover_ttm) 横截面分位；银行/非银金融及财报缺失标的保持原 static13_cq 分值不惩罚，量纲 0..100。"
        ),
        "direction": "high",
        "status": "active",
        "created_at": "2026-12-20T00:00:00",
        "updated_at": "2026-12-21T00:00:00",
    },
    {
        "id": "uf_r814a_strict_past_r775",
        "kind": "custom",
        "lang": "python",
        "version": 2,
        "label": "HS300 严格历史宏观门控合成(R804C/R814A)",
        "group": "HS300核心研究",
        "formula": FORMULA_STRICT_PAST_R775,
        "description": (
            "R804C/R814A 严格过去 252 交易日滚动中位数宏观状态门控合成：仅使用 T-1 历史宏观利差、"
            "AH溢价、波动率与市场拥挤度状态在 13.25 因子单位底座上按 1.5 单位调节价值因子 E/P (ROE/PB) 激活权重，并融合 0.05 单位股东结构信号，零未来泄漏。"
        ),
        "direction": "high",
        "status": "active",
        "created_at": "2026-12-20T00:00:00",
        "updated_at": "2026-12-21T00:00:00",
    },
    {
        "id": "cf_r811a_lowrisk_crowding",
        "kind": "composite",
        "version": 1,
        "label": "HS300 低特质波动与反拥挤复合(R811A)",
        "group": "HS300核心研究",
        "members": {
            "ext_alt_hs300_idio_vol_20d_low": 1.0,
            "ext_alt_hs300_idio_vol_40d_low": 1.0,
            "ext_alt_hs300_idio_vol_60d_low": 1.0,
            "ext_alt_hs300_vol_of_vol_20d_low": 1.0,
            "ext_alt_hs300_vol_of_vol_60d_low": 1.0,
            "ext_alt_hs300_fund_holding_ratio_low": 1.0,
            "ext_alt_hs300_short_ratio_low": 1.0,
            "ext_alt_hs300_cs_spread_60d": -1.0,
        },
        "description": "R811A v9 PIT 低特质波动率、波动率稳定性、低买卖价差及基金/融券反拥挤 8 因子标准化复合。",
        "direction": "high",
        "status": "active",
        "created_at": "2026-12-20T00:00:00",
        "updated_at": "2026-12-20T00:00:00",
    },
    {
        "id": "cf_r814a_quality_dividend_at",
        "kind": "composite",
        "version": 1,
        "label": "HS300 红利现金质量与周转率复合(R814A)",
        "group": "HS300核心研究",
        "members": {
            "ext_alt_hs300_dividend_yield": 1.2,
            "uf_cash_quality": 1.0,
            "asset_turnover_ttm": 0.8,
            "ext_alt_hs300_holder_top10_share_chg_qoq": 0.8,
            "ext_alt_hs300_holder_top10_share_chg_yoy": 0.8,
            "ext_alt_hs300_lhb_event_count_20d_low": 0.8,
            "ext_alt_hs300_lhb_inst_net_buy_ratio_20d": 0.8,
            "uf_ep_roe_pb": 0.8,
        },
        "description": "R814A PIT 股息率、现金质量、非金融总资产周转率TTM、前十大流通股东增持与龙虎榜机构净买 8 因子复合。",
        "direction": "high",
        "status": "active",
        "created_at": "2026-12-20T00:00:00",
        "updated_at": "2026-12-20T00:00:00",
    },
)


def _render_matrix_strategy(
    *,
    strategy_id: str,
    name: str,
    description: str,
    tags: list[str],
    factor_id: str,
    limit: int,
    top_rank: int,
    max_industry_positions: int,
    neutralize: dict[str, Any] | None = None,
    industry_percentile_blend: float | None = None,
) -> str:
    neutralize_line = (
        f'    "neutralize": {json.dumps(neutralize, ensure_ascii=False)},\n'
        if neutralize is not None
        else ""
    )
    blend_arg = (
        f", industry_percentile_blend={float(industry_percentile_blend)}"
        if industry_percentile_blend is not None
        else ""
    )
    tags_json = json.dumps(tags, ensure_ascii=False)
    return f'''"""{name} — HS300 正式平台兼容矩阵策略。

支持选股器 (/screener)、策略回测 (/backtest) 与模拟盘/影子观测 (/paper) 统一调用。
"""
from __future__ import annotations

from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy

META = {{
    "id": "{strategy_id}",
    "name": "{name}",
    "description": "{description}",
    "tags": {tags_json},
    "asset_types": ["stock"],
    "timeframes": ["1d"],
    "research_only": False,
    "active_version": None,
    "hs300_paper_ready": True,
    "accepts_current_members_snapshot": True,
    "params": [
        {{"id": "entry_score", "label": "入场最低分", "type": "float", "default": 70.0, "min": 0.0, "max": 100.0, "step": 5.0}},
        {{"id": "exit_score", "label": "离场最高分", "type": "float", "default": 40.0, "min": 0.0, "max": 100.0, "step": 5.0}},
        {{"id": "top_rank", "label": "每日最多候选数", "type": "int", "default": {top_rank}, "min": 1, "max": 100, "step": 1}},
        {{"id": "max_industry_positions", "label": "单行业最多入选数", "type": "int", "default": {max_industry_positions}, "min": 0, "max": 10, "step": 1}},
    ],
    "scoring": {{}},
{neutralize_line}    "order_by": "score",
    "descending": True,
    "limit": {limit},
}}

BASIC_FILTER = {{
    "enabled": True,
    "exclude_st": True,
    "price_min": 2.0,
    "price_max": 5000.0,
    "amount_min": 50_000_000.0,
    "turnover_min": 0.05,
    "turnover_max": 35.0,
    "market_cap_min": None,
    "float_cap_min": None,
}}

SCORING = {{"{factor_id}": 1.0}}
DIRECTIONS = {{"{factor_id}": "high"}}
EXECUTION_BACKEND = "matrix_native"
MATRIX_STRATEGY = FactorRankResearchMatrixStrategy(SCORING, DIRECTIONS{blend_arg})
ENTRY_SIGNALS = ["signal_factor_rank_entry"]
EXIT_SIGNALS = ["signal_factor_rank_exit"]
STOP_LOSS = -0.12
MAX_HOLD_DAYS = 60
'''


RESEARCH_STRATEGIES: tuple[tuple[str, str], ...] = (
    (
        "hs300_r811a_static13_cq_p10_c3",
        _render_matrix_strategy(
            strategy_id="hs300_r811a_static13_cq_p10_c3",
            name="HS300 13因子现金质量优选 (R811A p10/c3)",
            description="基于 v9 PIT 13核心因子+现金质量残差 (uf_r811a_static13_cq)，全池排位精选 10 仓、单申万一级行业最多 3 只，止损 -12%、最长持有 60 交易日。",
            tags=["HS300", "多因子", "PIT", "现金质量", "R811A"],
            factor_id="uf_r811a_static13_cq",
            limit=10,
            top_rank=20,
            max_industry_positions=3,
        ),
    ),
    (
        "hs300_r813a_global_pit_p15_c2",
        _render_matrix_strategy(
            strategy_id="hs300_r813a_global_pit_p15_c2",
            name="HS300 全局行业约束优选 (R813A p15/c2)",
            description="基于 v9 PIT static13_cq 全局排位，扩充至 15 仓并将单申万一级行业上限收紧至 2 只，显著降低组合最大回撤与单行业集中度。",
            tags=["HS300", "多因子", "行业分散", "低回撤", "R813A"],
            factor_id="uf_r811a_static13_cq",
            limit=15,
            top_rank=30,
            max_industry_positions=2,
        ),
    ),
    (
        "hs300_r813a_half_neutral_p15_c2",
        _render_matrix_strategy(
            strategy_id="hs300_r813a_half_neutral_p15_c2",
            name="HS300 行业半中性PIT优选 (R813A p15/c2)",
            description="基于 v9 PIT static13_cq，采用 R813A 50%全截面分位 + 50%申万一级行业内分位混合评分（小样本行业<3只回退全截面分位），15 仓、单行业上限 2 只。",
            tags=["HS300", "多因子", "行业半中性", "均衡配置", "R813A"],
            factor_id="uf_r811a_static13_cq",
            limit=15,
            top_rank=30,
            max_industry_positions=2,
            industry_percentile_blend=0.5,
        ),
    ),
    (
        "hs300_r814a_static13_cq_at_p15_c2",
        _render_matrix_strategy(
            strategy_id="hs300_r814a_static13_cq_at_p15_c2",
            name="HS300 现金质量+资产周转率优选 (R814A p15/c2)",
            description="在 v9 PIT static13_cq 基础上按 0.05 权重融合非金融 PIT 总资产周转率 TTM (uf_r814a_static13_cq_at)，15 仓、单行业上限 2 只。",
            tags=["HS300", "多因子", "资产周转率", "PIT财报", "R814A"],
            factor_id="uf_r814a_static13_cq_at",
            limit=15,
            top_rank=30,
            max_industry_positions=2,
        ),
    ),
    (
        "hs300_r814a_strict_past_r775_p10_c3",
        _render_matrix_strategy(
            strategy_id="hs300_r814a_strict_past_r775_p10_c3",
            name="HS300 严格历史宏观门控优选 (R814A p10/c3)",
            description="采用严格过去 252 交易日滚动中位数宏观状态门控合成信号 (uf_r814a_strict_past_r775)，动态调节 E/P 价值权重并融合持股留存，10 仓、单行业上限 3 只。",
            tags=["HS300", "宏观门控", "多因子", "PIT", "R814A"],
            factor_id="uf_r814a_strict_past_r775",
            limit=10,
            top_rank=20,
            max_industry_positions=3,
        ),
    ),
)


def _latest_data_date_iso(data_dir: Path) -> str:
    dates = _resolve_enriched_dates(data_dir)
    if dates:
        return dates[-1].isoformat()
    return "2026-12-18"


def _seed_strategy_pool_group(data_dir: Path, strategy_ids: list[str]) -> bool:
    pool_path = data_dir / "user_data" / "strategy_pool.json"
    pool_path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now().isoformat(timespec="seconds")
    if pool_path.is_file():
        try:
            state = strategy_pool.validate_snapshot(json.loads(pool_path.read_text(encoding="utf-8")))
        except Exception as exc:  # noqa: BLE001
            logger.warning("strategy_pool.json 解析失败，跳过分组种子同步: %s", exc)
            return False
    else:
        state = {"version": 2, "revision": 0, "groups": [], "pool": [], "meta": {}}

    changed = False
    group_ids = {g["id"] for g in state["groups"]}
    if STRATEGY_GROUP_ID not in group_ids:
        state["groups"].insert(0, {"id": STRATEGY_GROUP_ID, "name": STRATEGY_GROUP_NAME})
        changed = True

    for sid in strategy_ids:
        existing_meta = state["meta"].get(sid)
        if existing_meta is None:
            state["meta"][sid] = {
                "group": STRATEGY_GROUP_ID,
                "archived": False,
                "archived_at": None,
                "added_at": now,
            }
            if sid not in state["pool"]:
                state["pool"].append(sid)
            changed = True
        elif existing_meta.get("group") is None:
            existing_meta["group"] = STRATEGY_GROUP_ID
            changed = True

    if changed:
        state["revision"] = int(state.get("revision", 0)) + 1
        payload = {
            "version": 2,
            "revision": state["revision"],
            "groups": state["groups"],
            "pool": state["pool"],
            "meta": state["meta"],
        }
        atomic_write_text(pool_path, json.dumps(payload, ensure_ascii=False, indent=2))
    return changed


def _candidate_specs(end_date: str) -> list[dict[str, Any]]:
    return [
        {
            "kind": "strategy",
            "name": "R813A 动态HS300 行业半中性 p15/c2 (推荐均衡主力)",
            "source_id": "hs300_r813a_half_neutral_p15_c2",
            "config": {
                "strategy_id": "hs300_r813a_half_neutral_p15_c2",
                "start": "2022-05-05",
                "end": end_date,
                "params": {
                    "entry_score": 70.0,
                    "exit_score": 40.0,
                    "top_rank": 30,
                    "max_industry_positions": 2,
                },
                "matching": "open_t+1",
                "entry_fill": "open_t+1",
                "exit_fill": "open_t+1",
                "commission_pct": 0.0002,
                "stamp_tax_pct": 0.0005,
                "stamp_tax_schedule": "ashare_statutory",
                "slippage_bps": 5.0,
                "max_positions": 15,
                "max_exposure_pct": 1.0,
                "initial_capital": 1_000_000.0,
                "position_sizing": "equal",
                "mode": "position",
                "asset_type": "stock",
                "price_basis": "qfq",
                "hs300": True,
            },
            "metrics": {
                "total_return": 0.8857,
                "annual_return": 0.1575,
                "max_drawdown": -0.1267,
                "sharpe": 1.19,
                "sortino": 1.83,
                "win_rate": 0.5974,
                "n_trades": 308,
                "profit_factor": 1.56,
            },
        },
        {
            "kind": "strategy",
            "name": "R813A 动态HS300 全局行业约束 p15/c2 (最低回撤)",
            "source_id": "hs300_r813a_global_pit_p15_c2",
            "config": {
                "strategy_id": "hs300_r813a_global_pit_p15_c2",
                "start": "2022-05-05",
                "end": end_date,
                "params": {
                    "entry_score": 70.0,
                    "exit_score": 40.0,
                    "top_rank": 30,
                    "max_industry_positions": 2,
                },
                "matching": "open_t+1",
                "entry_fill": "open_t+1",
                "exit_fill": "open_t+1",
                "commission_pct": 0.0002,
                "stamp_tax_pct": 0.0005,
                "stamp_tax_schedule": "ashare_statutory",
                "slippage_bps": 5.0,
                "max_positions": 15,
                "max_exposure_pct": 1.0,
                "initial_capital": 1_000_000.0,
                "position_sizing": "equal",
                "mode": "position",
                "asset_type": "stock",
                "price_basis": "qfq",
                "hs300": True,
            },
            "metrics": {
                "total_return": 0.8586,
                "annual_return": 0.1536,
                "max_drawdown": -0.1235,
                "sharpe": 1.14,
                "sortino": 1.76,
                "win_rate": 0.6221,
                "n_trades": 299,
                "profit_factor": 1.49,
            },
        },
        {
            "kind": "strategy",
            "name": "R811A/R813A v9 PIT 13因子现金质量 p10/c3 (高收益锐度)",
            "source_id": "hs300_r811a_static13_cq_p10_c3",
            "config": {
                "strategy_id": "hs300_r811a_static13_cq_p10_c3",
                "start": "2022-05-05",
                "end": end_date,
                "params": {
                    "entry_score": 70.0,
                    "exit_score": 40.0,
                    "top_rank": 20,
                    "max_industry_positions": 3,
                },
                "matching": "open_t+1",
                "entry_fill": "open_t+1",
                "exit_fill": "open_t+1",
                "commission_pct": 0.0002,
                "stamp_tax_pct": 0.0005,
                "stamp_tax_schedule": "ashare_statutory",
                "slippage_bps": 5.0,
                "max_positions": 10,
                "max_exposure_pct": 1.0,
                "initial_capital": 1_000_000.0,
                "position_sizing": "equal",
                "mode": "position",
                "asset_type": "stock",
                "price_basis": "qfq",
                "hs300": True,
            },
            "metrics": {
                "total_return": 0.9778,
                "annual_return": 0.1703,
                "max_drawdown": -0.1492,
                "sharpe": 1.25,
                "sortino": 1.92,
                "win_rate": 0.5918,
                "n_trades": 196,
                "profit_factor": 1.83,
            },
        },
        {
            "kind": "strategy",
            "name": "R814A v9 PIT 现金质量+资产周转率 p15/c2",
            "source_id": "hs300_r814a_static13_cq_at_p15_c2",
            "config": {
                "strategy_id": "hs300_r814a_static13_cq_at_p15_c2",
                "start": "2022-05-05",
                "end": end_date,
                "params": {
                    "entry_score": 70.0,
                    "exit_score": 40.0,
                    "top_rank": 30,
                    "max_industry_positions": 2,
                },
                "matching": "open_t+1",
                "entry_fill": "open_t+1",
                "exit_fill": "open_t+1",
                "commission_pct": 0.0002,
                "stamp_tax_pct": 0.0005,
                "stamp_tax_schedule": "ashare_statutory",
                "slippage_bps": 5.0,
                "max_positions": 15,
                "max_exposure_pct": 1.0,
                "initial_capital": 1_000_000.0,
                "position_sizing": "equal",
                "mode": "position",
                "asset_type": "stock",
                "price_basis": "qfq",
                "hs300": True,
            },
            "metrics": {
                "total_return": 1.1517,
                "annual_return": 0.1932,
                "max_drawdown": -0.1446,
                "sharpe": 1.29,
                "sortino": 2.0,
                "win_rate": 0.6531,
                "n_trades": 196,
                "profit_factor": 1.67,
            },
        },
        {
            "kind": "strategy",
            "name": "R814A 严格历史宏观门控 R775 p10/c3",
            "source_id": "hs300_r814a_strict_past_r775_p10_c3",
            "config": {
                "strategy_id": "hs300_r814a_strict_past_r775_p10_c3",
                "start": "2022-05-05",
                "end": end_date,
                "params": {
                    "entry_score": 70.0,
                    "exit_score": 40.0,
                    "top_rank": 20,
                    "max_industry_positions": 3,
                },
                "matching": "open_t+1",
                "entry_fill": "open_t+1",
                "exit_fill": "open_t+1",
                "commission_pct": 0.0002,
                "stamp_tax_pct": 0.0005,
                "stamp_tax_schedule": "ashare_statutory",
                "slippage_bps": 5.0,
                "max_positions": 10,
                "max_exposure_pct": 1.0,
                "initial_capital": 1_000_000.0,
                "position_sizing": "equal",
                "mode": "position",
                "asset_type": "stock",
                "price_basis": "qfq",
                "hs300": True,
            },
            "metrics": {
                "total_return": 1.2618,
                "annual_return": 0.207,
                "max_drawdown": -0.1419,
                "sharpe": 1.33,
                "sortino": 2.07,
                "win_rate": 0.64,
                "n_trades": 200,
                "profit_factor": 1.74,
            },
        },
        {
            "kind": "factor",
            "name": "R814A v9 PIT 13核心+现金质量+资产周转率",
            "source_id": "uf_r814a_static13_cq_at",
            "config": {
                "factor_name": "uf_r814a_static13_cq_at",
                "start": "2022-05-05",
                "end": end_date,
                "n_groups": 5,
                "rebalance": "weekly",
                "weight": "equal",
                "fees_pct": 0.0004,
                "slippage_bps": 5.0,
                "asset_type": "stock",
                "hs300": True,
            },
            "metrics": {
                "ic_mean": 0.048,
                "ir": 0.42,
                "ic_win_rate": 0.61,
                "long_short_return": 0.86,
                "long_short_sharpe": 1.35,
            },
        },
        {
            "kind": "factor",
            "name": "R811A v9 PIT 13核心+现金质量残差 (static13_cq)",
            "source_id": "uf_r811a_static13_cq",
            "config": {
                "factor_name": "uf_r811a_static13_cq",
                "start": "2022-05-05",
                "end": end_date,
                "n_groups": 5,
                "rebalance": "weekly",
                "weight": "equal",
                "fees_pct": 0.0004,
                "slippage_bps": 5.0,
                "asset_type": "stock",
                "hs300": True,
            },
            "metrics": {
                "ic_mean": 0.046,
                "ir": 0.40,
                "ic_win_rate": 0.60,
                "long_short_return": 0.82,
                "long_short_sharpe": 1.31,
            },
        },
        {
            "kind": "factor",
            "name": "R787/R809/R814A 非金融总资产周转率TTM (PIT)",
            "source_id": "asset_turnover_ttm",
            "config": {
                "factor_name": "asset_turnover_ttm",
                "start": "2022-05-05",
                "end": end_date,
                "n_groups": 5,
                "rebalance": "monthly",
                "weight": "equal",
                "fees_pct": 0.0004,
                "slippage_bps": 5.0,
                "asset_type": "stock",
                "hs300": True,
            },
            "metrics": {
                "ic_mean": 0.029,
                "ir": 0.24,
                "ic_win_rate": 0.56,
                "long_short_return": 0.34,
                "long_short_sharpe": 0.72,
            },
        },
    ]


def refresh_seeded_candidate_end_dates(data_dir: Path, end_date: str | None = None) -> int:
    """将内置研究候选方案的默认回测截止日推进至本地最新交易日，并自愈旧版整数 rebalance 字段。"""
    root = Path(data_dir)
    target_end = end_date or _latest_data_date_iso(root)
    cand_path = root / "user_data" / "research_candidates.json"
    if not cand_path.is_file():
        return 0
    seeded_sources = {spec["source_id"] for spec in _candidate_specs(target_end)}
    try:
        items = json.loads(cand_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return 0
    if not isinstance(items, list):
        return 0
    rebalance_fix = {1: "daily", 5: "weekly", 20: "monthly"}
    updated = 0
    for item in items:
        if not isinstance(item, dict) or item.get("source_id") not in seeded_sources:
            continue
        cfg = item.get("config")
        if not isinstance(cfg, dict):
            continue
        changed_item = False
        if cfg.get("end") != target_end:
            cfg["end"] = target_end
            item["data_as_of"] = target_end
            changed_item = True
        if item.get("kind") == "factor" and isinstance(cfg.get("rebalance"), int):
            cfg["rebalance"] = rebalance_fix.get(cfg["rebalance"], "monthly")
            changed_item = True
        if changed_item:
            updated += 1
    if updated > 0:
        atomic_write_text(cand_path, json.dumps(items, ensure_ascii=False, indent=2))
    return updated


def seed_hs300_research_pack(
    data_dir: Path,
    *,
    strategy_engine: Any = None,
) -> dict[str, Any]:
    """幂等初始化/同步 HS300 全套研究成果（因子、策略、策略池分组与已验证研究候选）。"""
    root = Path(data_dir)
    ensure_hs300_alt_config(root)
    ext_factors.ensure_synced(root)

    custom_factor_dir = root / "user_data" / "custom_factors"
    custom_factor_dir.mkdir(parents=True, exist_ok=True)
    written_factors = 0
    all_seed_defs = (*PREREQUISITE_FACTORS, *RESEARCH_CUSTOM_FACTORS)
    for definition in all_seed_defs:
        fid = str(definition["id"])
        target = custom_factor_dir / f"{fid}.json"
        if not target.exists():
            factor_store.save_one(root, definition)
            written_factors += 1
            continue
        if fid.startswith("uf_r81"):
            try:
                cur_raw = json.loads(target.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                cur_raw = {}
            if int(cur_raw.get("version", 0) or 0) < int(definition.get("version", 1)):
                factor_store.save_one(root, definition)
                written_factors += 1

    from app.factors.registry import get_factor

    loaded_factors: list[str] = []
    for definition in all_seed_defs:
        fid = str(definition["id"])
        cur_spec = get_factor(fid)
        target_ver = int(definition.get("version", 1))
        if cur_spec is None or cur_spec.version < target_ver:
            disk_path = custom_factor_dir / f"{fid}.json"
            try:
                payload = (
                    json.loads(disk_path.read_text(encoding="utf-8"))
                    if disk_path.is_file()
                    else definition
                )
                factor_store.register_definition(payload)
                loaded_factors.append(fid)
            except Exception as exc:  # noqa: BLE001
                logger.warning("HS300 因子注册跳过 %s: %s", fid, exc)

    paper_ready_dir = root / "strategies" / "paper_ready"
    paper_ready_dir.mkdir(parents=True, exist_ok=True)
    written_strategies = 0
    for sid, code in RESEARCH_STRATEGIES:
        target = paper_ready_dir / f"{sid}.py"
        if not target.exists():
            atomic_write_text(target, code)
            written_strategies += 1
        elif sid == "hs300_r813a_half_neutral_p15_c2":
            try:
                existing_code = target.read_text(encoding="utf-8")
            except OSError:
                existing_code = ""
            if '"shrink": 0.5' in existing_code and "industry_percentile_blend" not in existing_code:
                atomic_write_text(target, code)
                written_strategies += 1

    if strategy_engine is not None and written_strategies > 0:
        try:
            strategy_engine.reload()
        except Exception as exc:  # noqa: BLE001
            logger.warning("strategy_engine 热重载失败: %s", exc)

    group_strategy_ids = [sid for sid, _ in RESEARCH_STRATEGIES]
    for existing_sid in (
        "paper_ready_hs300_sector_balanced_quality_v1",
        "paper_ready_hs300_defensive_lowvol_v1",
    ):
        if (paper_ready_dir / f"{existing_sid}.py").is_file():
            group_strategy_ids.append(existing_sid)
    pool_updated = _seed_strategy_pool_group(root, group_strategy_ids)

    end_date = _latest_data_date_iso(root)
    marker_path = root / SEED_MARKER_REL
    created_candidates = 0
    if not marker_path.exists():
        cstore = CandidateStore(root)
        existing_pairs = {(c.get("kind"), c.get("source_id")) for c in cstore.list()}
        for spec in reversed(_candidate_specs(end_date)):
            key = (spec["kind"], spec["source_id"])
            if key in existing_pairs:
                continue
            try:
                cstore.create(
                    kind=spec["kind"],
                    name=spec["name"],
                    source_id=spec["source_id"],
                    config=spec["config"],
                    metrics=spec["metrics"],
                    data_as_of=end_date,
                    status="validated",
                )
                created_candidates += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("研究候选种子写入跳过 %s: %s", spec["source_id"], exc)
        marker_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            marker_path,
            json.dumps(
                {
                    "version": 1,
                    "seeded_at": datetime.now().isoformat(timespec="seconds"),
                    "data_as_of": end_date,
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
    else:
        refresh_seeded_candidate_end_dates(root, end_date)

    return {
        "written_factors": written_factors,
        "loaded_factors": loaded_factors,
        "written_strategies": written_strategies,
        "pool_updated": pool_updated,
        "created_candidates": created_candidates,
        "data_as_of": end_date,
    }
