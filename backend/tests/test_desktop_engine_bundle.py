"""Recovery of the verified engine files used by desktop startup and workers."""

import os
import subprocess
import tomllib
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier
from zipfile import ZipFile

import pytest
from packaging.requirements import Requirement

from app.desktop_engines.bundle import (
    DISTRIBUTIONS,
    Wheel,
    digest,
    runtime_requirements,
    version_tree,
)


def test_desktop_probe_loads_alt_fields_from_packaged_script(tmp_path, monkeypatch):
    from app import config
    from app.custom.hs300_alt import builder
    from app.desktop_engines import probe

    assert probe._check_hs300_alt() == len(builder.alt_fields()) > 0
    monkeypatch.setattr(config, "_IS_FROZEN", True)
    monkeypatch.setattr(config.sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(builder, "_ALT_MODULE", None)
    with pytest.raises(FileNotFoundError, match="build_alt_factor_data"):
        probe._check_hs300_alt()


def test_desktop_probe_runs_akshare_scripts_offline(monkeypatch, tmp_path):
    import akshare
    import akshare.datasets
    import requests

    from app.desktop_engines import probe

    def offline(*args, **kwargs):
        pytest.fail("桌面自检不能请求外部行情")

    monkeypatch.setattr(requests.Session, "request", offline)
    assert probe._check_akshare() == akshare.__version__

    monkeypatch.setattr(akshare.datasets, "get_ths_js", lambda name: tmp_path / name)
    with pytest.raises(RuntimeError, match=r"cninfo\.js"):
        probe._check_akshare()
    (tmp_path / "cninfo.js").write_text("// No function declared", encoding="utf-8")
    with pytest.raises(RuntimeError, match=r"cninfo\.js"):
        probe._check_akshare()


def test_desktop_probe_reports_missing_akshare_native_library(monkeypatch):
    import py_mini_racer

    from app.desktop_engines import probe

    def missing_runtime():
        raise OSError("missing native library")

    monkeypatch.setattr(py_mini_racer, "MiniRacer", missing_runtime)
    with pytest.raises(RuntimeError, match=r"AkShare.*missing native library"):
        probe._check_akshare()


def test_desktop_requires_only_extras_available_in_bundled_packages():
    projects = Path(__file__).resolve().parents[2] / "packages"
    for requirement in map(Requirement, runtime_requirements(legacy_cpu=False)):
        if requirement.name in DISTRIBUTIONS:
            path = projects / requirement.name / "pyproject.toml"
            project = tomllib.loads(path.read_text(encoding="utf-8"))["project"]
            assert requirement.extras <= project.get("optional-dependencies", {}).keys(), requirement.name


@pytest.fixture
def wheel():
    archive = BytesIO()
    metadata = "tivelo_data-0.1.0a1.dist-info"
    with ZipFile(archive, "w") as package:
        package.writestr("tivelo_data/__init__.py", b"# engine\n")
        package.writestr("tivelo_data/io/read.py", b"# reader\n")
        package.writestr(f"{metadata}/METADATA", b"Name: tivelo-data\nVersion: 0.1.0a1\n")
        package.writestr(f"{metadata}/WHEEL", b"Root-Is-Purelib: true\nTag: py3-none-any\n")
        package.writestr(f"{metadata}/RECORD", b"")
    payload = archive.getvalue()
    return Wheel(
        name="tivelo-data",
        version="0.1.0a1",
        filename="tivelo_data-0.1.0a1-py3-none-any.whl",
        sha256=digest(payload),
    ), payload


def test_concurrent_startups_restore_missing_engine_files_only(tmp_path, wheel):
    data = tmp_path / "data"
    store = data / "tivelo-desktop"
    tree = version_tree(store, *wheel)
    expected = {p.relative_to(tree): p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    protected = [
        data / "user_data/preferences.json",
        data / "strategies/custom/user.py",
        data / "kline_daily/part.parquet",
        store / "versions" / ("a" * 64) / "other-engine.py",
        store / "artifacts/retained.whl",
    ]
    for path in protected:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(path.name.encode())
    (tree / "tivelo_data/__init__.py").unlink()
    (tree / "tivelo_data/io/read.py").unlink()
    (tree / "tivelo_data/io").rmdir()
    barrier = Barrier(4)

    def start():
        barrier.wait(timeout=10)
        return version_tree(store, *wheel)

    with ThreadPoolExecutor(max_workers=4) as workers:
        results = [workers.submit(start) for _ in range(4)]
        assert all(result.result() == tree for result in results)

    assert {p.relative_to(tree): p.read_bytes() for p in tree.rglob("*") if p.is_file()} == expected
    restored = tree / "tivelo_data/__init__.py"
    before = restored.stat()
    assert version_tree(store, *wheel) == tree
    assert restored.stat().st_mtime_ns == before.st_mtime_ns
    assert all(path.read_bytes() == path.name.encode() for path in protected)


@pytest.mark.parametrize("unexpected", ["extra.py", "tivelo_data/io/read.py"])
def test_missing_file_does_not_hide_untrusted_contents(tmp_path, wheel, unexpected):
    tree = version_tree(tmp_path, *wheel)
    missing = tree / "tivelo_data/__init__.py"
    missing.unlink()
    (tree / unexpected).write_bytes(b"unrecognized")
    with pytest.raises(ValueError, match="目录内容发生变化"):
        version_tree(tmp_path, *wheel)
    assert (tree / unexpected).read_bytes() == b"unrecognized"
    assert not missing.exists()


def test_unverified_wheel_cannot_repair_a_version(tmp_path, wheel):
    spec, payload = wheel
    tree = version_tree(tmp_path, spec, payload)
    missing = tree / "tivelo_data/__init__.py"
    missing.unlink()
    with pytest.raises(ValueError, match="wheel 摘要不匹配"):
        version_tree(tmp_path, spec, payload + b"x")
    assert not missing.exists()


def test_linked_directory_is_never_replaced_or_followed(tmp_path, wheel):
    store = tmp_path / "store"
    tree = version_tree(store, *wheel)
    nested = tree / "tivelo_data/io"
    outside = tmp_path / "outside"
    nested.rename(outside)
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/d", "/c", "mklink", "/J", str(nested.relative_to(tmp_path)), "outside"],
            cwd=tmp_path,
            check=True,
        )
    else:
        nested.symlink_to(outside, target_is_directory=True)
    (tree / "tivelo_data/__init__.py").unlink()
    with pytest.raises(ValueError, match="引擎版本目录"):
        version_tree(store, *wheel)
    assert (outside / "read.py").read_bytes() == b"# reader\n"
    assert nested.samefile(outside)


def test_failed_rebuild_can_retry_without_losing_existing_files(tmp_path, wheel, monkeypatch):
    tree = version_tree(tmp_path, *wheel)
    missing = tree / "tivelo_data/__init__.py"
    missing.unlink()
    reader = tree / "tivelo_data/io/read.py"
    rename = Path.rename

    def fail_publication(source, target):
        if target == tree and source.name == "tree":
            raise PermissionError("simulated sharing violation")
        return rename(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", fail_publication)
        with pytest.raises(PermissionError, match="sharing violation"):
            version_tree(tmp_path, *wheel)
    assert reader.read_bytes() == b"# reader\n"
    assert not missing.exists()
    assert version_tree(tmp_path, *wheel) == tree
    assert missing.read_bytes() == b"# engine\n"


def test_incomplete_replacement_is_not_mounted(tmp_path, wheel, monkeypatch):
    tree = version_tree(tmp_path, *wheel)
    missing = tree / "tivelo_data/__init__.py"
    missing.unlink()
    rename = Path.rename

    def lose_file_on_publish(source, target):
        result = rename(source, target)
        if source.name == "tree" and target == tree:
            (tree / "tivelo_data/io/read.py").unlink()
        return result

    monkeypatch.setattr(Path, "rename", lose_file_on_publish)
    with pytest.raises(ValueError, match="重建后的引擎版本目录"):
        version_tree(tmp_path, *wheel)
    assert not missing.exists()
    assert (tree / "tivelo_data/io/read.py").read_bytes() == b"# reader\n"


def test_directory_that_cannot_be_listed_can_be_rebuilt(tmp_path, wheel, monkeypatch):
    tree = version_tree(tmp_path, *wheel)
    folder = tree / "tivelo_data/io"
    original = folder.stat()
    scandir = os.scandir

    def deny_old_directory(path):
        if path in (str(folder), folder) and os.path.samestat(original, folder.stat()):
            raise PermissionError("cannot list extracted directory")
        return scandir(path)

    monkeypatch.setattr(os, "scandir", deny_old_directory)
    assert version_tree(tmp_path, *wheel) == tree
    with os.scandir(folder) as entries:
        assert [entry.name for entry in entries] == ["read.py"]
    (saved,) = tree.parent.glob(".unpack-*/previous/tivelo_data/io")
    assert os.path.samestat(original, saved.stat())
