"""HS300 全局行业约束优选 (R813A p15/c2) — HS300 正式平台兼容矩阵策略。

支持选股器 (/screener)、策略回测 (/backtest) 与模拟盘/影子观测 (/paper) 统一调用。
"""
from __future__ import annotations

from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy

META = {
    "id": "hs300_r813a_global_pit_p15_c2",
    "name": "HS300 全局行业约束优选 (R813A p15/c2)",
    "description": "基于 v9 PIT static13_cq 全局排位，扩充至 15 仓并将单申万一级行业上限收紧至 2 只，显著降低组合最大回撤与单行业集中度。",
    "tags": ["HS300", "多因子", "行业分散", "低回撤", "R813A"],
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

SCORING = {"uf_r811a_static13_cq": 1.0}
DIRECTIONS = {"uf_r811a_static13_cq": "high"}
EXECUTION_BACKEND = "matrix_native"
MATRIX_STRATEGY = FactorRankResearchMatrixStrategy(SCORING, DIRECTIONS)
ENTRY_SIGNALS = ["signal_factor_rank_entry"]
EXIT_SIGNALS = ["signal_factor_rank_exit"]
STOP_LOSS = -0.12
MAX_HOLD_DAYS = 60
