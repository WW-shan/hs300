"""Process-visible memory budget, including Linux cgroup ancestors.

System counters keep their psutil semantics; admission and batch sizing use the
smaller container budget. No cgroup files are written by this module.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import psutil

_PROC_SELF = Path("/proc/self")


@dataclass(frozen=True)
class MemoryBudget:
    total_bytes: int
    available_bytes: int


def _read_int(path: Path) -> int | None:
    try:
        value = int(path.read_text().strip())
        return value if value >= 0 else None
    except (OSError, ValueError):
        return None


def _unescape(value: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), value)


def _memory_groups() -> list[tuple[Path, Path, bool]]:
    try:
        membership = _PROC_SELF.joinpath("cgroup").read_text().splitlines()
        mounts = _PROC_SELF.joinpath("mountinfo").read_text().splitlines()
    except OSError:
        return []
    groups = []
    for line in membership:
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        unified = parts[0] == "0" and not parts[1]
        if not unified and "memory" not in parts[1].split(","):
            continue
        member = Path(_unescape(parts[2]))
        if not member.is_absolute() or ".." in member.parts:
            continue
        for mount in mounts:
            before, sep, after = mount.partition(" - ")
            fields, filesystem = before.split(), after.split()
            if not sep or len(fields) < 5 or len(filesystem) < 3:
                continue
            if filesystem[0] != ("cgroup2" if unified else "cgroup"):
                continue
            if not unified and "memory" not in filesystem[2].split(","):
                continue
            root, point = Path(_unescape(fields[3])), Path(_unescape(fields[4]))
            try:
                relative = member.relative_to(root)
            except ValueError:
                continue
            groups.append((point / relative, point, unified))
    return groups


def _read_reclaimable_file_cache(group: Path, unified: bool) -> int:
    """Return evictable inactive file page cache from cgroup memory.stat (Kubernetes working-set definition)."""
    key = "inactive_file" if unified else "total_inactive_file"
    try:
        for line in (group / "memory.stat").read_text().splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0] == key:
                val = int(parts[1])
                return val if val > 0 else 0
    except (OSError, ValueError):
        pass
    return 0


def memory_budget(vm=None) -> MemoryBudget:
    vm = psutil.virtual_memory() if vm is None else vm
    total = int(getattr(vm, "total", vm.available))
    available = int(vm.available)
    for leaf, mount, unified in _memory_groups():
        current = leaf
        while True:
            usage = _read_int(current / ("memory.current" if unified else "memory.usage_in_bytes"))
            if usage is not None:
                usage = max(0, usage - _read_reclaimable_file_cache(current, unified))
            names = ("memory.max", "memory.high") if unified else ("memory.limit_in_bytes",)
            for name in names:
                limit = _read_int(current / name)
                # 'max', unreadable controls and v1's huge unlimited sentinel
                # cannot tighten the host budget. Include ancestor usage because
                # sibling processes consume the same parent allocation.
                if limit is not None and limit < int(getattr(vm, "total", vm.available)):
                    total = min(total, limit)
                    if usage is not None:
                        available = min(available, max(0, limit - usage))
            if current == mount:
                break
            current = current.parent
    return MemoryBudget(total, min(total, max(0, available)))


LOW_MEMORY_DUCKDB_LIMIT = "128MB"
LOW_MEMORY_DUCKDB_THREADS = 2


def is_low_memory_budget(threshold_gib: float = 2.5) -> bool:
    """Return True when the effective host/cgroup memory ceiling is below threshold_gib."""
    return memory_budget().total_bytes < int(threshold_gib * (1024**3))


def configure_duckdb_connection(
    con,
    *,
    data_dir: Path | str | None = None,
    disable_external_access: bool = False,
) -> None:
    """Bound DuckDB buffer pool, threads, and spill directory on low-memory hosts.

    When ``disable_external_access`` is True (e.g. untrusted SQL in Screener),
    ``temp_directory`` must be set before ``enable_external_access=false`` because
    DuckDB 1.5+ forbids modifying ``temp_directory`` once external access is locked.
    """
    import contextlib
    import os

    if is_low_memory_budget():
        with contextlib.suppress(Exception):
            con.execute(f"SET memory_limit='{LOW_MEMORY_DUCKDB_LIMIT}'")
        with contextlib.suppress(Exception):
            con.execute(f"SET threads={int(LOW_MEMORY_DUCKDB_THREADS)}")
        if isinstance(data_dir, (str, os.PathLike)):
            with contextlib.suppress(Exception):
                tmp_dir = Path(data_dir) / ".duckdb_tmp"
                tmp_dir.mkdir(parents=True, exist_ok=True)
                con.execute("SET temp_directory=?", [str(tmp_dir)])
    if disable_external_access:
        con.execute("SET enable_external_access=false")


def trim_native_heap() -> None:
    """Force gc + Linux glibc malloc_trim(0) so freed Arrow/NumPy pages return to cgroup RSS."""
    import contextlib
    import ctypes
    import gc
    import sys

    gc.collect()
    if sys.platform.startswith("linux"):
        with contextlib.suppress(Exception):
            ctypes.CDLL("libc.so.6").malloc_trim(0)
