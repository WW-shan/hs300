"""HS300 严格历史宏观门控优选 (R814A p10/c3) — HS300 正式平台兼容矩阵策略。

支持选股器 (/screener)、策略回测 (/backtest) 与模拟盘/影子观测 (/paper) 统一调用。
"""
from __future__ import annotations

from app.strategy.research.factor_rank_research import FactorRankResearchMatrixStrategy

META = {
    "id": "hs300_r814a_strict_past_r775_p10_c3",
    "name": "HS300 严格历史宏观门控优选 (R814A p10/c3)",
    "description": "采用严格过去 252 交易日滚动中位数宏观状态门控合成信号 (uf_r814a_strict_past_r775)，动态调节 E/P 价值权重并融合持股留存，10 仓、单行业上限 3 只。宏观数据不可用时 E/P 增量权重为零，保留基础信号及可用的持股留存项。",
    "tags": ["HS300", "宏观门控", "多因子", "PIT", "R814A"],
    "asset_types": ["stock"],
    "timeframes": ["1d"],
    "research_only": False,
    "active_version": None,
    "hs300_paper_ready": True,
    "accepts_current_members_snapshot": True,
    "params": [
        {"id": "entry_score", "label": "入场最低分", "type": "float", "default": 70.0, "min": 0.0, "max": 100.0, "step": 5.0},
        {"id": "exit_score", "label": "离场最高分", "type": "float", "default": 40.0, "min": 0.0, "max": 100.0, "step": 5.0},
        {"id": "top_rank", "label": "每日最多候选数", "type": "int", "default": 20, "min": 1, "max": 100, "step": 1},
        {"id": "max_industry_positions", "label": "单行业最多入选数", "type": "int", "default": 3, "min": 0, "max": 10, "step": 1},
    ],
    "scoring": {},
    "order_by": "score",
    "descending": True,
    "limit": 10,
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

SCORING = {"uf_r814a_strict_past_r775": 1.0}
DIRECTIONS = {"uf_r814a_strict_past_r775": "high"}
EXECUTION_BACKEND = "matrix_native"
MATRIX_STRATEGY = FactorRankResearchMatrixStrategy(SCORING, DIRECTIONS)
ENTRY_SIGNALS = ["signal_factor_rank_entry"]
EXIT_SIGNALS = ["signal_factor_rank_exit"]
STOP_LOSS = -0.12
MAX_HOLD_DAYS = 60
