"""Shared guard for research runners that produce portfolio return claims."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

_RUN_ID = re.compile(r"[0-9a-f]{10,32}\Z")


def _manifest_path(data_dir: Path, run_id: str, persistence: dict[str, Any]) -> Path:
    if not _RUN_ID.fullmatch(run_id):
        raise RuntimeError("formal evidence has an invalid run_id")
    expected_relative = f"backtest_runs/{run_id}.json"
    relative = str(persistence.get("path") or expected_relative)
    if relative != expected_relative:
        raise RuntimeError("formal evidence manifest path does not match run_id")
    root = Path(data_dir).resolve()
    path = (root / relative).resolve()
    if path != root / relative:
        raise RuntimeError("formal evidence manifest path escapes the data directory")
    return path


def require_formal_evidence(
    result: Any,
    *,
    label: str,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Fail closed unless evidence is saved and its actual manifest is bound."""
    evidence = getattr(result, "evidence", None)
    if not isinstance(evidence, dict):
        raise RuntimeError(f"{label}: missing formal evidence")
    persistence = evidence.get("persistence")
    lookahead = evidence.get("lookahead")
    execution = evidence.get("execution_timing")
    if not isinstance(persistence, dict) or persistence.get("status") != "saved":
        raise RuntimeError(f"{label}: formal evidence not saved")
    if not isinstance(lookahead, dict) or lookahead.get("status") != "passed":
        raise RuntimeError(f"{label}: lookahead audit did not pass")
    if not isinstance(execution, dict) or execution.get("status") != "passed":
        raise RuntimeError(f"{label}: execution timing audit did not pass")
    run_id = str(getattr(result, "run_id", "") or "")
    root = Path(data_dir) if data_dir is not None else (
        Path(__file__).resolve().parents[3] / "data"
    )
    try:
        manifest_file = _manifest_path(root, run_id, persistence)
        raw = manifest_file.read_bytes()
    except (OSError, RuntimeError) as exc:
        raise RuntimeError(f"{label}: formal evidence manifest unavailable: {exc}") from exc
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{label}: formal evidence manifest is invalid JSON") from exc
    if manifest != evidence:
        raise RuntimeError(f"{label}: formal evidence does not match saved manifest")
    manifest_sha256 = hashlib.sha256(raw).hexdigest()
    return {
        **evidence,
        "formal_status": {
            "schema_version": 2,
            "run_id": run_id,
            "persistence": persistence.get("status"),
            "lookahead": lookahead.get("status"),
            "execution_timing": execution.get("status"),
            "manifest_path": f"backtest_runs/{run_id}.json",
            "manifest_sha256": manifest_sha256,
        },
    }


def formal_run(
    service: Any,
    config: Any,
    *args: Any,
    label: str | None = None,
    data_dir: Path | None = None,
    **kwargs: Any,
) -> Any:
    """Run one project backtest and fail closed when formal evidence is absent."""
    import sys

    caller = Path(sys._getframe(1).f_code.co_filename).name
    result = service.run_with_evidence(config, *args, **kwargs)
    require_formal_evidence(result, label=label or caller, data_dir=data_dir)
    return result
