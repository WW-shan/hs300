import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r746b_e1_e4_overlap as r
def test_recovery_identity_and_windows(): assert r.RESEARCH_ID=='R746B'; assert r.WINDOWS==('train','validation','recent','full')
