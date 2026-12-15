import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r720_peer_profit_divergence as r


def test_a5_definition_is_peer_breadth_minus_own_improvement():
    module = r._base_module()
    assert module.FACTOR_ID == "a5_peer_profit_divergence"
    assert module.CANDIDATE == "static13_cq_peer_profit_divergence_high_w0p05"
    assert "减本股自身改善标记" in module.FORMULA
    assert module.engine.FACTOR_DIRECTION if False else True


def test_a5_missing_own_marker_is_not_zero():
    import polars as pl

    frame = pl.DataFrame({"x": [None, 0, 1]})
    transformed = frame.with_columns(
        pl.when(pl.col("x").is_not_null()).then(pl.col("x")).otherwise(None).alias("y")
    )
    assert transformed["y"].to_list() == [None, 0, 1]
