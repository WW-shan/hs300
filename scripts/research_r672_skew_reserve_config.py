"""R672's frozen study declaration; no portfolio or production behavior."""
from __future__ import annotations

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r672_skew_reserve_increment_preregistration.json"
RESEARCH_ID = "R672"
FACTOR_ID = "ret_skew_20d"
DIRECTION = "low"
CANDIDATE_WEIGHT = 0.05
BASE_FIELD = "r657_k7_cq_w0p25_source_score"
NEW_VARIANTS = ("ret_skew_raw_w0p05", "ret_skew_residual_w0p05")
RESIDUAL_SEMANTICS = "ranked_core_score_residual"
SELECTION_VERSION = "r672_return_first_risk_compensation_v1"
CATALOG_DEFINITION_FINGERPRINT = (
    "sha256:8af4dea72315e40dee73b52fbd58b111b9bc87b8ff391702f4c9e6555bb7fda6"
)
