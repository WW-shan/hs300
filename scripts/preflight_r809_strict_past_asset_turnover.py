#!/usr/bin/env python3
"""R809 strict-past R775 plus asset-turnover no-return preparation only."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _directory in (ROOT / "scripts", ROOT / "backend"):
    if str(_directory) not in sys.path:
        sys.path.insert(0, str(_directory))
import preflight_r802_signal_equivalence as r802  # noqa: E402
import preflight_r803_real_inputs as r803  # noqa: E402
import research_r794_r775_asset_turnover_blend as r794  # noqa: E402

RESEARCH_ID = "R809"
RESEARCH_TYPE = "project_formal"
RESEARCH_PREREGISTRATION = "docs/research-audits/2026-12-19-r809-strict-past-asset-turnover-design_preregistration.json"
RUNNER = "scripts/preflight_r809_strict_past_asset_turnover.py"
TEST_FILE = "backend/tests/test_research_r809_strict_past_asset_turnover.py"
PLAN = "docs/research-audits/2026-12-19-r809-strict-past-asset-turnover-design.md"
CANONICAL_REL = RESEARCH_PREREGISTRATION
CANONICAL = ROOT / CANONICAL_REL
DATA_PREREG = "r809_strict_past_asset_turnover_preregistration.json"
DATA_PREFIX = "r809_strict_past_asset_turnover"
CONTROL = "strict_past_r775"
CANDIDATE = "strict_past_r775_plus_asset_turnover_ttm_high_w0p05"
ASSET_FIELD = "asset_turnover_ttm"
WEIGHT = 0.05
WINDOW_SPECIFICATION = ("f1", "f2", "f3", "train", "validation", "recent", "full")


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_path(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def sidecar_bytes(raw: bytes, name: str) -> bytes:
    return f"{sha256_bytes(raw)}  {name}\n".encode("ascii")


def verify_sidecar_bytes(raw: bytes, sidecar: bytes, name: str) -> str:
    try:
        parts = sidecar.decode("ascii").strip().split()
    except UnicodeDecodeError as exc:
        raise ValueError("sidecar is not ASCII") from exc
    digest = sha256_bytes(raw)
    if len(parts) != 2 or parts != [digest, name]:
        raise ValueError("sidecar hash or filename mismatch")
    return digest


def verify_published_bytes(
    *, canonical_raw: bytes, canonical_sidecar: bytes, head_raw: bytes,
    head_sidecar: bytes, head: str, remote_head: str,
    canonical_name: str = Path(CANONICAL_REL).name,
    validator: Callable[[bytes], Any] | None = None,
) -> str:
    """Verify canonical bytes are committed and pushed; no writes/network here."""
    if canonical_raw != head_raw or canonical_sidecar != head_sidecar:
        raise ValueError("canonical preregistration differs from verified HEAD")
    digest = verify_sidecar_bytes(canonical_raw, canonical_sidecar, canonical_name)
    verify_sidecar_bytes(head_raw, head_sidecar, canonical_name)
    if not head or remote_head != head:
        raise ValueError("origin/main does not match canonical preregistration HEAD")
    if validator is None:
        from app.factor_research.research_contract import ResearchPreregistration
        prereg = ResearchPreregistration.model_validate_json(canonical_raw)
    else:
        prereg = validator(canonical_raw)
    if prereg.research_id != RESEARCH_ID or prereg.runner != RUNNER:
        raise ValueError("canonical preregistration identity mismatch")
    return digest


def verify_published_canonical(
    canonical_path: Path = CANONICAL, *, git: Callable[..., bytes] = subprocess.check_output,
) -> tuple[dict[str, Any], str, str]:
    path = Path(canonical_path)
    if path.resolve() != CANONICAL.resolve():
        raise ValueError("unexpected canonical preregistration path")
    raw = path.read_bytes()
    sidecar_path = path.with_name(path.name + ".sha256")
    sidecar = sidecar_path.read_bytes()
    head = git(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    if git(["git", "branch", "--show-current"], cwd=ROOT).decode().strip() != "main":
        raise ValueError("canonical preregistration must be checked on main")
    head_raw = git(["git", "show", f"HEAD:{CANONICAL_REL}"], cwd=ROOT)
    head_sidecar = git(["git", "show", f"HEAD:{CANONICAL_REL}.sha256"], cwd=ROOT)
    lines = git(["git", "ls-remote", "origin", "refs/heads/main"], cwd=ROOT).decode().splitlines()
    if len(lines) != 1 or len(lines[0].split()) != 2:
        raise ValueError("cannot verify origin/main")
    remote_head = lines[0].split()[0]
    digest = verify_published_bytes(
        canonical_raw=raw, canonical_sidecar=sidecar, head_raw=head_raw,
        head_sidecar=head_sidecar, head=head, remote_head=remote_head,
    )
    from app.factor_research.research_contract import ResearchPreregistration
    payload = ResearchPreregistration.model_validate_json(raw).model_dump(mode="json")
    if payload["runner_sha256"] != sha256_path(ROOT / RUNNER):
        raise ValueError("canonical runner SHA mismatch")
    return payload, digest, head


def assert_current_payload_matches_frozen(current: dict[str, Any], frozen: dict[str, Any]) -> None:
    """Ignore only creation time; all scientific and execution bindings must match."""
    left, right = copy.deepcopy(current), copy.deepcopy(frozen)
    if not isinstance(right.get("created_at"), str):
        raise ValueError("frozen canonical payload has no created_at")
    left["created_at"] = right["created_at"]
    if left != right:
        raise ValueError("current R809 design/data/runtime bindings differ from frozen canonical")


def require_formal_research_standard(payload: dict[str, Any]) -> None:
    """R809 runs project backtests; R794's diagnostic exemption is not reusable."""
    validation = payload.get("parameters", {}).get("standard_validation", {})
    gbm = validation.get("gbm", {}) if isinstance(validation, dict) else {}
    if payload.get("research_type") != "project_formal":
        raise ValueError("R809 formal return run requires research_type=project_formal")
    if gbm.get("required") is not True or int(gbm.get("path_count") or 0) < 100:
        raise ValueError("R809 formal run blocked: project_formal GBM standard validation is not satisfied")
    raise ValueError("R809 formal run remains blocked until required GBM receipts and project-formal evidence are implemented")


def confirm_frozen_canonical() -> tuple[dict[str, Any], str, str]:
    """Read-only freeze confirmation; never creates or edits canonical files."""
    frozen, digest, head = verify_published_canonical()
    current = build_draft_payload()
    assert_current_payload_matches_frozen(current, frozen)
    return frozen, digest, head


def run_formal() -> None:
    """Fail closed: current R794/R717 result path has diagnostic-only validation."""
    frozen, _digest, _head = confirm_frozen_canonical()
    require_formal_research_standard(frozen)
    # The current shared R794/R717 study path is diagnostic_simulation and
    # cannot emit the project_formal GBM/evidence receipts required by §1.2.
    # Do not materialize the local publisher copy or call its matcher here.
    raise ValueError("R809 formal execution adapter is unavailable")


def materialize_canonical_copy(canonical_raw: bytes, data_dir: Path) -> tuple[Path, str]:
    """Exact-byte local publisher copy; tested only with temporary directories.

    No CLI path calls this helper. It refuses all pre-existing target files.
    """
    target = Path(data_dir) / "factor_research" / "research" / DATA_PREREG
    sidecar = target.with_name(target.name + ".sha256")
    if target.exists() or target.is_symlink() or sidecar.exists() or sidecar.is_symlink():
        raise FileExistsError("local canonical copy or sidecar already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(canonical_raw)
    try:
        sidecar.write_bytes(sidecar_bytes(canonical_raw, target.name))
        digest = verify_sidecar_bytes(target.read_bytes(), sidecar.read_bytes(), target.name)
        if target.read_bytes() != canonical_raw:
            raise ValueError("materialized bytes differ from canonical")
        from app.factor_research.research_contract import ResearchPreregistration
        ResearchPreregistration.model_validate_json(target.read_bytes())
    except Exception:
        target.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        raise
    return target, digest


def build_strict_past_panel(raw: Any, gate_new: Any, asset: Any, runtime: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """Reuse R802 scoring leaves with R803's gate_new, then R794's fixed blend."""
    import polars as pl
    if any("forward_return" in name for name in raw.columns):
        raise ValueError("forward-return labels are forbidden")
    core = r802.materialize_scores(raw, gate_new, runtime)
    source = runtime["r775"].CANDIDATE
    if source not in core.columns:
        raise ValueError("strict-past R775 score is missing")
    if {"date", "symbol", ASSET_FIELD} - set(asset.columns):
        raise ValueError("asset-turnover fields are missing")
    if asset.select("date", "symbol").is_duplicated().any():
        raise ValueError("asset-turnover axis contains duplicate rows")
    panel = core.join(asset.select("date", "symbol", ASSET_FIELD), on=["date", "symbol"], how="left", validate="1:1")
    rank = r794.r715.r652._directional_percentile_expr(ASSET_FIELD, "high").cast(pl.Float64)
    panel = panel.with_columns(rank.alias("_r809_asset_rank")).with_columns(
        pl.col(source).alias(CONTROL),
        r794.asset_blend_score(pl.col(source), pl.col("_r809_asset_rank"), WEIGHT).alias(CANDIDATE),
    ).sort(["date", "symbol"])
    if panel.select("date", "symbol").is_duplicated().any():
        raise ValueError("strict-past score axis contains duplicate keys")
    diag = {
        "source_r775_field": source,
        "rows": panel.height,
        "control_sha256": r802.array_digest(panel[CONTROL].to_numpy()),
        "candidate_sha256": r802.array_digest(panel[CANDIDATE].to_numpy()),
        "asset_sha256": r802.array_digest(panel[ASSET_FIELD].to_numpy()),
        "asset_valid_rows": panel.filter(pl.col(ASSET_FIELD).is_not_null()).height,
        "control_valid_rows": panel.filter(pl.col(CONTROL).is_not_null()).height,
        "candidate_valid_rows": panel.filter(pl.col(CANDIDATE).is_not_null()).height,
    }
    return panel, diag


def attach_prepared_windows(prepared_by_window: dict[str, Any], p5: Any, panel: Any, *, preview: Callable[[Any], dict[str, Any]]) -> tuple[dict[str, Any], dict[str, dict[str, str]], dict[str, dict[str, Any]]]:
    """Attach and bind both R809 score fields in every prepared window."""
    import numpy as np
    prepared, bindings, previews = {}, {}, {}
    for window, original in prepared_by_window.items():
        item = p5._extend_prepared_with_panel(original, panel, [CONTROL, CANDIDATE])
        matrix = item.market_data
        for field in (CONTROL, CANDIDATE):
            if field not in matrix.fields or matrix.fields[field].shape != matrix.close.shape:
                raise ValueError(f"R809 prepared score binding missing/invalid: {window}/{field}")
            if not np.isfinite(matrix.fields[field]).any():
                raise ValueError(f"R809 prepared score contains no finite values: {window}/{field}")
            expected = expected_matrix_score(panel, field, matrix)
            if not np.array_equal(expected, matrix.fields[field], equal_nan=True):
                raise ValueError(f"R809 prepared score does not match date/symbol panel: {window}/{field}")
        prepared[window] = item
        bindings[window] = {field: r802.array_digest(matrix.fields[field]) for field in (CONTROL, CANDIDATE)}
        previews[window] = preview(item)
    if not prepared:
        raise ValueError("no prepared windows")
    return prepared, bindings, previews


def full_asset_coverage(panel: Any, start: Any, end: Any) -> float:
    """Coverage on the frozen full window only, not warmup/padding dates."""
    import polars as pl
    selected = panel.filter(pl.col("date").is_between(start, end))
    if selected.is_empty():
        raise ValueError("R809 full window has no score rows")
    return selected.filter(pl.col(ASSET_FIELD).is_not_null()).height / selected.height


def expected_matrix_score(panel: Any, field: str, matrix: Any):
    """Reconstruct a score matrix on the actual prepared symbol/date axes."""
    import numpy as np
    import polars as pl

    if field not in panel.columns:
        raise ValueError(f"R809 score panel missing {field}")
    dates = [str(value)[:10] for value in matrix.timestamp_labels]
    symbols = list(matrix.symbols)
    selected = panel.select("date", "symbol", field).with_columns(
        pl.col("date").cast(pl.String).str.slice(0, 10).alias("_day")
    ).filter(pl.col("_day").is_in(dates) & pl.col("symbol").is_in(symbols))
    if selected.select("_day", "symbol").is_duplicated().any():
        raise ValueError("R809 panel has duplicate prepared-axis rows")
    pivot = selected.pivot(on="symbol", index="_day", values=field, maintain_order=True)
    absent = set(symbols) - set(pivot.columns)
    if absent:
        raise ValueError(f"R809 score panel misses prepared symbols: {len(absent)}")
    indexed = {row["_day"]: row for row in pivot.to_dicts()}
    absent_days = set(dates) - set(indexed)
    if absent_days:
        raise ValueError(f"R809 score panel misses prepared dates: {len(absent_days)}")
    rows = [[indexed[day].get(symbol) for symbol in symbols] for day in dates]
    return np.asarray([[np.nan if value is None else value for value in row] for row in rows], dtype=np.float32)


def _build_preflight() -> tuple[dict[str, Any], dict[str, Any]]:
    """Prepare local score/matrix bindings only; no matcher or publisher call."""
    import research_r808_corrected_r794_replay as r808
    frozen, r630_prereg_sha, r630_result_sha = r808.load_frozen_r630_members()
    r794.baseline.r630.load_current_members = lambda root=ROOT: copy.deepcopy(frozen)
    runtime = r802._runtime(ROOT)
    meta, prices, factors, snapshot, holders, macro, _ = r803._load_inputs(ROOT, runtime)
    _, gate_new, gate_diag = r803._gate_frames(macro, meta["pairs"], runtime)
    raw = r802._raw_inputs(prices, factors, snapshot, holders, ROOT, runtime)
    asset = r794.r787.load_factor_panel(ASSET_FIELD)
    panel, score_diag = build_strict_past_panel(raw, gate_new, asset, runtime)
    seed = r794.baseline.base()
    prepared, bindings, previews = attach_prepared_windows(
        seed["prepared_by_window"], seed["p5"], panel,
        preview=r794.baseline.r630._prepared_preview,
    )
    loaded = {
        **seed, "panel": panel.select("date", "symbol", CONTROL, CANDIDATE),
        "prepared_by_window": prepared, "score_binding": bindings,
        "prepared_matrix": previews,
        "r809_source": {"r630_preregistration_sha256": r630_prereg_sha,
                        "r630_result_sha256": r630_result_sha,
                        "strict_past_gate": gate_diag, "score_diagnostics": score_diag},
    }
    full_start, full_end = r794.baseline.r710.runtime.OUTER_WINDOWS["full"]
    diagnostic = {"factor_coverage_full": full_asset_coverage(panel, full_start, full_end),
                  "baseline_reconstruction_max_abs_diff": 0.0,
                  "strict_past_gate": gate_diag, "score_diagnostics": score_diag}
    return loaded, diagnostic


def build_draft_payload() -> dict[str, Any]:
    """Build a schema-checked draft payload in memory; never writes canonical."""
    loaded, diagnostics = _build_preflight()
    payload = r794.preregistration_payload(None, loaded, diagnostics, None)
    payload = copy.deepcopy(payload)
    payload.update(
        research_id=RESEARCH_ID, runner=RUNNER, runner_sha256=sha256_path(ROOT / RUNNER),
        question="严格过去 R775 加原资产周转率 high 0.05 的收益风险路径如何？",
        hypothesis="资产周转率可能提供互补信息；不预设收益方向。",
        research_type=RESEARCH_TYPE,
        data_source="project",
    )
    hashes = payload["input_hashes"]
    # The research universe is rebound to the verified frozen R630 table; do
    # not inherit R794's mutable six-hour current-members cache fingerprint.
    hashes.pop("current_members_sha256", None)
    for old, new in (("r794_runner_sha256", "r809_runner_sha256"),
                     ("r794_test_sha256", "r809_test_sha256"),
                     ("r794_plan_sha256", "r809_plan_sha256")):
        if old in hashes:
            hashes[new] = hashes.pop(old)
    hashes.update({
        "r809_runner_sha256": sha256_path(ROOT / RUNNER),
        "r809_test_sha256": sha256_path(ROOT / TEST_FILE),
        "r809_plan_sha256": sha256_path(ROOT / PLAN),
        "r809_strict_past_matrix_bindings_sha256": r794.baseline.r710.runtime.canonical_sha256(loaded["score_binding"]),
        "r809_strict_past_control_sha256": r802.array_digest(loaded["panel"][CONTROL].to_numpy()),
        "r809_candidate_sha256": r802.array_digest(loaded["panel"][CANDIDATE].to_numpy()),
        "r809_r630_preregistration_sha256": loaded["r809_source"]["r630_preregistration_sha256"],
        "r809_r630_result_sha256": loaded["r809_source"]["r630_result_sha256"],
        "r809_r803_runner_sha256": sha256_path(ROOT / "scripts/preflight_r803_real_inputs.py"),
        "r809_r802_runner_sha256": sha256_path(ROOT / "scripts/preflight_r802_signal_equivalence.py"),
    })
    parameters = payload["parameters"]
    standard_validation = parameters.setdefault("standard_validation", {})
    standard_validation["status"] = "pending"
    standard_validation["gbm"] = {
        "required": True,
        "path_count": 100,
        "status": "pending",
    }
    parameters["trial_family_id"] = "R809_strict_past_asset_turnover"
    prepared_windows = loaded["prepared_matrix"]
    if set(prepared_windows) != set(WINDOW_SPECIFICATION):
        raise ValueError("R809 prepared matrix must cover all seven specified windows")
    parameters["windows"] = {
        window: copy.deepcopy(prepared_windows[window])
        for window in WINDOW_SPECIFICATION
    }
    parameters["window_specification"] = list(WINDOW_SPECIFICATION)
    parameters.update(
        plan=PLAN, portfolio_binding_required=True,
        candidate_binding={"factor_id": ASSET_FIELD, "variant": CANDIDATE,
                           "direction": "high", "weight": WEIGHT,
                           "formula": "(strict_past_R775 + 0.05 * asset_turnover_high_rank) / 1.05",
                           "control_variant": CONTROL},
        prepared_matrix_binding={"windows": loaded["prepared_matrix"], "score_binding": loaded["score_binding"]},
        score_fingerprint=r794.baseline.r710.runtime.canonical_sha256(loaded["score_binding"]),
    )
    payload["gates"].update(new_formal_run_count=24, active_version=None)
    payload["gates"]["known_limits"] = [
        *payload["gates"].get("known_limits", []),
        "Strict-past macro threshold does not remove fixed-pool bias, validation reuse, financial revisions or non-PIT industry mappings.",
        "R808 is a conditional replay with the original full-training median calibration, not strict-past R775 evidence.",
    ]
    from app.factor_research.research_contract import ResearchPreregistration
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def write_draft_tmp(payload: dict[str, Any], output: Path) -> Path:
    target = Path(output).resolve()
    if target.parent != Path(tempfile.gettempdir()).resolve():
        raise ValueError("draft output must be a direct child of the system temp directory")
    if target.exists() or target.is_symlink():
        raise FileExistsError("draft output already exists")
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n"
    target.write_bytes(raw)
    return target


def design_summary() -> dict[str, Any]:
    return {"research_id": RESEARCH_ID, "status": "design_only_unfrozen_unrun",
            "canonical_preregistration": CANONICAL_REL, "planned_runs": 24,
            "freeze_supported": False, "run_supported": False}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--schema-preflight", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--draft-preregistration", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--run", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.freeze_preregistration:
        _frozen, digest, head = confirm_frozen_canonical()
        print(json.dumps({"research_id": RESEARCH_ID, "canonical_sha256": digest,
                          "head": head, "status": "already_published_canonical_confirmed_no_write"},
                         ensure_ascii=False, sort_keys=True))
        return
    if args.run:
        run_formal()
        return
    if args.design_check:
        print(json.dumps(design_summary(), ensure_ascii=False, sort_keys=True))
        return
    if args.output is not None and not args.draft_preregistration:
        parser.error("--output is allowed only with --draft-preregistration")
    if args.draft_preregistration and args.output is None:
        parser.error("--draft-preregistration requires an explicit /tmp --output")
    payload = build_draft_payload()
    if args.draft_preregistration:
        path = write_draft_tmp(payload, args.output)
        print(json.dumps({"draft_path": str(path), "sha256": sha256_path(path), "status": "draft_only"}, ensure_ascii=False))
    else:
        print(json.dumps({"research_id": RESEARCH_ID, "schema_valid": True,
                          "planned_runs": 24, "status": "no_return_preflight_only"}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
