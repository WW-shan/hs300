"""HS300 全天候攻守均衡半中性优选 (2018-2026 p15/c2) — HS300 正式平台兼容矩阵策略。

支持选股器 (/screener)、策略回测 (/backtest) 与模拟盘/影子观测 (/paper) 统一调用。
"""
from __future__ import annotations

from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy

META = {
    "id": "hs300_allweather_barbell_p15_c2",
    "name": "HS300 全天候攻守均衡半中性优选 (2018-2026 p15/c2)",
    "description": "按全天候六维均衡核心信号 (uf_hs300_allweather_core) 的50% 全局与 50% 行业内分位选股，15 仓、单行业上限 2 只。 探索性基线（exploratory current_constituent_research），使用当前成分回溯，存在幸存者偏差。2017–2020 财报为 comparative_overwrite_clamped（reconstruction_proxy），2021Q1+ 为原始披露 PIT。",
    "tags": ["HS300", "全天候", "攻守均衡", "行业半中性", "PIT财报"],
    "asset_types": ["stock"],
    "timeframes": ["1d"],
    "research_only": False,
    "active_version": None,
    "hs300_paper_ready": True,
    "accepts_current_members_snapshot": True,
    "params": [
        {"id": "entry_score", "label": "入场最低分", "type": "float", "default": 70.0, "min": 0.0, "max": 100.0, "step": 5.0},
        {"id": "exit_score", "label": "离场最高分", "type": "float", "default": 40.0, "min": 0.0, "max": 100.0, "step": 5.0},
        {"id": "top_rank", "label": "每日最多候选数", "type": "int", "default": 30, "min": 1, "max": 100, "step": 1},
        {"id": "max_industry_positions", "label": "单行业最多入选数", "type": "int", "default": 2, "min": 0, "max": 10, "step": 1},
    ],
    "scoring": {},
    "order_by": "score",
    "descending": True,
    "limit": 15,
}

BASIC_FILTER = {
    "enabled": True,
    "exclude_st": True,
    "price_min": 2.0,
    "price_max": 5000.0,
    "amount_min": 50_000_000.0,
    "turnover_min": 0.05,
    "turnover_max": 35.0,
    "market_cap_min": None,
    "float_cap_min": None,
}

SCORING = {"uf_hs300_allweather_core": 1.0}
DIRECTIONS = {"uf_hs300_allweather_core": "high"}
EXECUTION_BACKEND = "matrix_native"
MATRIX_STRATEGY = FactorRankResearchMatrixStrategy(SCORING, DIRECTIONS, industry_percentile_blend=0.5, percentile_when_unblended=True, apply_basic_filter_in_universe=True, basic_filter=BASIC_FILTER)
ENTRY_SIGNALS = ["signal_factor_rank_entry"]
EXIT_SIGNALS = ["signal_factor_rank_exit"]
STOP_LOSS = -0.12
MAX_HOLD_DAYS = 60
