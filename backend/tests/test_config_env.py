from __future__ import annotations

from pathlib import Path

import pytest

from app.config import Settings


def test_boot_integrity_auto_repair_requires_opt_in(monkeypatch):
    monkeypatch.delenv("BOOT_INTEGRITY_AUTO_REPAIR", raising=False)
    assert Settings(_env_file=None, research_only_mode=False).boot_integrity_auto_repair is False
    monkeypatch.setenv("BOOT_INTEGRITY_AUTO_REPAIR", "1")
    assert Settings(_env_file=None, research_only_mode=False).boot_integrity_auto_repair is True


def test_skip_ext_pull_startup_sync_is_disabled_by_default_and_opt_in(monkeypatch):
    monkeypatch.delenv("SKIP_EXT_PULL_STARTUP_SYNC", raising=False)
    assert Settings(_env_file=None).skip_ext_pull_startup_sync is False
    monkeypatch.setenv("SKIP_EXT_PULL_STARTUP_SYNC", "1")
    assert Settings(_env_file=None).skip_ext_pull_startup_sync is True


@pytest.mark.parametrize("value", ["0", "on", "true", "yes", "typo"])
def test_boot_repair_only_accepts_explicit_one(monkeypatch, value):
    monkeypatch.setenv("BOOT_INTEGRITY_AUTO_REPAIR", value)
    assert Settings(_env_file=None).boot_integrity_auto_repair is False


def test_settings_reads_server_and_auth_values_from_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    for name in ("HOST", "PORT", "LOG_LEVEL", "AUTH_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    env_path = tmp_path / ".env"
    env_path.write_text(
        "HOST=127.0.0.1\n"
        "PORT=4318\n"
        "LOG_LEVEL=DEBUG\n"
        "AUTH_PASSWORD=config-secret\n",
        encoding="utf-8",
    )

    configured = Settings(_env_file=env_path)

    assert configured.host == "127.0.0.1"
    assert configured.port == 4318
    assert configured.log_level == "DEBUG"
    assert configured.auth_password == "config-secret"
