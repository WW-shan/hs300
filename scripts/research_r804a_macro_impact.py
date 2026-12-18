"""R804A macro-axis input binding preflight; no return execution."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from r804a_input_binding import (
    ROOT,
    build_r803_artifact,
    preregistration_payload,
    sha256_file,
    validate_r803_artifact,
    write_artifact,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r804a_m_r775_macro_impact_preregistration.json"
RESEARCH_ID = "M-R775A"
RUNNER = "scripts/research_r804a_macro_impact.py"
PREREG = ROOT / RESEARCH_PREREGISTRATION


def artifact_from_path(path: Path, root: Path = ROOT) -> tuple[dict, str]:
    artifact = json.loads(path.read_text(encoding="utf-8"))
    validate_r803_artifact(artifact, root=root)
    return artifact, sha256_file(path)


def design(artifact_path: Path, root: Path = ROOT) -> dict:
    artifact, artifact_sha = artifact_from_path(artifact_path, root=root)
    return preregistration_payload(research_id=RESEARCH_ID, runner=RUNNER, runner_sha256=sha256_file(root / RUNNER), axis="macro", artifact=artifact, artifact_sha256=artifact_sha)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r803-artifact", type=Path)
    parser.add_argument("--write-r803-artifact", type=Path)
    args = parser.parse_args(argv)
    if args.write_r803_artifact:
        artifact = build_r803_artifact(ROOT)
        print(json.dumps({"artifact_sha256": write_artifact(args.write_r803_artifact, artifact), "content_sha256": artifact["content_sha256"]}, ensure_ascii=False))
        return
    if args.r803_artifact is None:
        raise SystemExit("R804A macro requires --r803-artifact; return execution is blocked")
    payload = design(args.r803_artifact)
    print(json.dumps({"research_id": RESEARCH_ID, "artifact_sha256": payload["input_hashes"]["r803_artifact_sha256"], "execution_enabled": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()

