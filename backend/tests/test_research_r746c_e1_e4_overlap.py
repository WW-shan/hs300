import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r746c_e1_e4_overlap as r
def test_recovery_reads_real_columns():
 s=Path(r.__file__).read_text(); assert 'pl.col("static13_cq_profit_price_reaction_divergence_high_w0p05")' in s; assert 'pl.col("static13_cq_profit_industry_lag_high_w0p05")' in s; assert r.RESEARCH_ID=='R746C'
