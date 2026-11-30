"""Source and availability inventory for research input files."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from app.factor_research.models import FactorResearchModel

PitClass = Literal["strict_pit", "reconstruction_proxy", "declared", "not_applicable", "unknown"]


class ResearchDataAsset(FactorResearchModel):
    dataset: str = Field(min_length=1)
    path: str = Field(min_length=1)
    source: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    provider_version: str = Field(min_length=1)
    query_date: date | None = None
    effective_date: date | None = None
    available_at: date | datetime | None = None
    restated: bool | None = None
    pit_class: PitClass
    path_kind: Literal["file", "directory"] = "file"
    notes: str = ""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        default=str,
    ).encode("utf-8")


def _resolve_asset(root: Path, relative: str, path_kind: str = "file") -> Path:
    root = root.resolve()
    path = Path(relative)
    if path.is_absolute():
        raise ValueError(f"data manifest path must be relative: {relative}")
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"data manifest path must stay inside root: {relative}")
    exists = resolved.is_dir() if path_kind == "directory" else resolved.is_file()
    if not exists:
        raise FileNotFoundError(f"data manifest input is missing: {relative}")
    return resolved


def _asset_identity(path: Path, path_kind: str) -> tuple[str, int]:
    if path_kind == "file":
        return _sha256(path), path.stat().st_size
    digest = hashlib.sha256()
    total_bytes = 0
    for child in sorted(item for item in path.rglob("*") if item.is_file()):
        relative = child.relative_to(path).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        raw = child.read_bytes()
        digest.update(raw)
        digest.update(b"\0")
        total_bytes += len(raw)
    return digest.hexdigest(), total_bytes


def _manifest_asset(root: Path, asset: ResearchDataAsset) -> dict[str, Any]:
    if asset.pit_class == "strict_pit" and asset.available_at is None:
        raise ValueError(
            f"strict PIT asset requires available_at: {asset.dataset}:{asset.path}"
        )
    path = _resolve_asset(root, asset.path, asset.path_kind)
    digest, total_bytes = _asset_identity(path, asset.path_kind)
    return {
        **asset.model_dump(mode="json"),
        "bytes": total_bytes,
        "sha256": digest,
    }


def _aggregate_sha256(assets: list[dict[str, Any]]) -> str:
    stable = [
        {
            "dataset": item["dataset"],
            "path": item["path"],
            "source": item["source"],
            "sha256": item["sha256"],
            "pit_class": item["pit_class"],
        }
        for item in assets
    ]
    return hashlib.sha256(_canonical(stable)).hexdigest()


def build_research_data_manifest(
    root: Path,
    *,
    scope: str,
    assets: list[ResearchDataAsset],
    generated_at: date | datetime | None = None,
) -> dict[str, Any]:
    """Hash every declared input and classify availability evidence."""
    if not assets:
        raise ValueError("research data manifest requires at least one asset")
    root = Path(root)
    rows = [_manifest_asset(root, asset) for asset in assets]
    rows.sort(key=lambda item: (item["dataset"], item["path"], item["sha256"]))
    return {
        "schema_version": 1,
        "scope": scope,
        "generated_at": (generated_at or datetime.now().astimezone()).isoformat(),
        "assets": rows,
        "asset_count": len(rows),
        "aggregate_sha256": _aggregate_sha256(rows),
        "pit_policy": {
            "strict_pit_requires_available_at": True,
            "missing_publication_time_requires_reconstruction_proxy": True,
        },
    }


def publish_research_data_manifest(
    manifest: dict[str, Any],
    target: Path,
) -> dict[str, Any]:
    """Publish a manifest JSON and sidecar without overwriting prior evidence."""
    target = Path(target)
    sidecar = target.with_name(target.name + ".sha256")
    if target.exists() or sidecar.exists():
        raise FileExistsError(f"research data manifest already exists: {target}")
    raw = (
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        + "\n"
    ).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    target.parent.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    try:
        with target.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        created.append(target)
        with sidecar.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(f"{digest}  {target.name}\n")
            stream.flush()
            os.fsync(stream.fileno())
        created.append(sidecar)
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    return {"path": target, "sha256": digest}


def verify_research_data_manifest(target: Path, root: Path) -> dict[str, Any]:
    """Verify the sidecar, every asset hash, and the aggregate commitment."""
    target = Path(target)
    sidecar = target.with_name(target.name + ".sha256")
    if not target.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"research data manifest or sidecar missing: {target}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != target.name:
        raise ValueError(f"malformed research data manifest sidecar: {sidecar.name}")
    actual_digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if parts[0] != actual_digest:
        raise ValueError("research data manifest sidecar hash mismatch")
    manifest = json.loads(target.read_text(encoding="utf-8"))
    assets = list(manifest.get("assets") or [])
    for item in assets:
        path = _resolve_asset(
            Path(root), str(item.get("path") or ""), str(item.get("path_kind") or "file")
        )
        digest, _bytes = _asset_identity(path, str(item.get("path_kind") or "file"))
        if digest != item.get("sha256"):
            raise ValueError(f"research data asset hash mismatch: {item.get('path')}")
    if _aggregate_sha256(assets) != manifest.get("aggregate_sha256"):
        raise ValueError("research data manifest aggregate hash mismatch")
    return manifest
