import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r746_e1_e4_overlap as r
def test_r746_has_two_factor_windows():
 assert r.RESEARCH_ID=='R746'; assert r.WINDOWS==('train','validation','recent','full'); assert 'e1' in r.overlap.__doc__ if r.overlap.__doc__ else True
