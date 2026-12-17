from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r760_idio_vol_40d_downweight.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r760_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_only_idio_vol_40d_is_downweighted() -> None:
    runner = _runner()
    base = runner._base_module()
    schemes = {s["variant"]: s for s in runner.weight_schemes(base)}
    assert set(schemes) == {"baseline", "idio_vol_40d_low_weight_0p75"}
    assert set(schemes["baseline"]["weights"].values()) == {1.0}
    candidate = schemes["idio_vol_40d_low_weight_0p75"]["weights"]
    target = "_r635_core_rank_ext_alt_hs300_idio_vol_40d_low"
    assert candidate[target] == runner.WEIGHT
    assert sum(weight == runner.WEIGHT for weight in candidate.values()) == 1
    assert all(weight == 1.0 for column, weight in candidate.items() if column != target)


def test_run_grid_has_24_unique_paths() -> None:
    runner = _runner()
    base = runner._base_module()
    runner._install(base)
    rows = base.run_rows()
    assert len(rows) == 24
    assert len({(row["variant"], row["window"], row["cost"]) for row in rows}) == 24
    assert {row["variant"] for row in rows} == {"baseline", "idio_vol_40d_low_weight_0p75"}
