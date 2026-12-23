"""Guard the test harness against refreshing the real current-member cache."""
from __future__ import annotations

import json

import pytest

from app.hs300 import current


@pytest.mark.parametrize("refresh", [False, True])
@pytest.mark.parametrize("explicit_cache_path", [False, True])
def test_runtime_member_cache_stays_read_only(
    tmp_path, monkeypatch, refresh, explicit_cache_path,
) -> None:
    cache = tmp_path / "runtime" / "current_members.json"
    cache.parent.mkdir()
    membership = current.CurrentMembers(
        as_of="2019-12-31", source="csindex", fetched_at="2020-01-01T00:00:00+08:00",
        members=tuple({"symbol": f"{600000+i}.SH", "name": "fixture"} for i in range(300)),
    )
    cache.write_text(json.dumps(membership.to_dict()), encoding="utf-8")
    before = cache.read_bytes()
    monkeypatch.setattr(current, "default_cache_path", lambda: cache)

    def reject_fetch():
        pytest.fail("a runtime-cache test must not fetch membership")

    kwargs = {"refresh": refresh, "fetcher": reject_fetch}
    if explicit_cache_path:
        kwargs["cache_path"] = cache
    result = current.load_current_members(**kwargs)

    assert result == membership
    assert cache.read_bytes() == before


def test_missing_runtime_member_cache_fails_without_fetching(tmp_path, monkeypatch) -> None:
    cache = tmp_path / "missing.json"
    monkeypatch.setattr(current, "default_cache_path", lambda: cache)

    def reject_fetch():
        pytest.fail("a missing runtime cache must not trigger a network fetch")

    with pytest.raises(current.CurrentMembersError, match="existing local"):
        current.load_current_members(refresh=True, fetcher=reject_fetch)
    assert not cache.exists()


def test_loader_can_refresh_an_explicit_temporary_cache(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(current, "default_cache_path", lambda: tmp_path / "runtime.json")
    cache = tmp_path / "isolated.json"
    membership = current.CurrentMembers(
        as_of="2020-01-01", source="csindex", fetched_at=current._now_iso(),
        members=tuple({"symbol": f"{600000+i}.SH", "name": "fixture"} for i in range(300)),
    )
    calls = []

    def fetch():
        calls.append(True)
        return membership

    assert current.load_current_members(
        cache_path=cache, refresh=True, fetcher=fetch,
    ) == membership
    assert calls == [True]
    assert current._read_cache(cache) == membership
