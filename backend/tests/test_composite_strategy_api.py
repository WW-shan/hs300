"""叠加策略 API 与删除防护测试 (M2)。

覆盖:
- _render_composite_code 渲染声明式 .py 正确
- _save_composite_strategy 创建/更新/校验(前缀/嵌套/子策略不存在/重复创建)
- _strategy_detail 回显 composite_children
- delete_strategy 删除被引用子策略时 409 fail-closed

复用 test_strategy_code_save.py 的 SimpleNamespace 构造模式。
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import strategy as strategy_api
from app.api.strategy import (
    CompositeChildItem,
    StrategyCompositeSaveRequest,
    _render_composite_code,
    _save_composite_strategy,
    _strategy_detail,
)
from app.services import strategy_cache
from app.strategy import config as strategy_config
from app.strategy.engine import StrategyEngine


def _filter_code(strategy_id: str) -> str:
    meta = (
        f'{{"id": "{strategy_id}", "name": "{strategy_id}", '
        '"asset_types": ["stock"], "timeframes": ["1d"]}'
    )
    return f'''import polars as pl
META = {meta}
EXECUTION_BACKEND = "polars_expr"
def filter(df, params):
    return pl.lit(True)
'''


def _setup_engine(tmp_path):
    """构造含 custom + composite 目录的 engine 和假 request。"""
    custom_dir = tmp_path / "strategies" / "custom"
    comp_dir = tmp_path / "strategies" / "composite"
    custom_dir.mkdir(parents=True)
    comp_dir.mkdir(parents=True)
    engine = StrategyEngine(strategy_dirs=[custom_dir, comp_dir])
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(repo=repo, strategy_engine=engine))
    )
    return engine, request, custom_dir, comp_dir


def _composite_req(sid, children, **kw):
    return StrategyCompositeSaveRequest(
        strategy_id=sid,
        name=kw.get("name", sid),
        description=kw.get("description", ""),
        children=[CompositeChildItem(strategy_id=c, weight=w) for c, w in children],
        merge_mode=kw.get("merge_mode", "union"),
        min_confirm=kw.get("min_confirm", 0),
        mode=kw.get("mode", "create"),
    )


# ───────────────────────── 渲染 ─────────────────────────


def test_render_composite_code_contains_children_and_backend():
    code = _render_composite_code(
        "composite_blend", "我的叠加", "描述",
        [{"strategy_id": "child_a", "weight": 0.4}, {"strategy_id": "child_b", "weight": 0.6}],
        "union", 0,
    )
    assert 'EXECUTION_BACKEND = "composite"' in code
    assert "composite_blend" in code
    assert "child_a" in code
    assert "child_b" in code
    assert "0.4" in code


# ───────────────────────── 保存 ─────────────────────────


def test_save_composite_creates_and_loads(tmp_path):
    engine, request, custom_dir, _ = _setup_engine(tmp_path)
    (custom_dir / "child_a.py").write_text(_filter_code("child_a"), encoding="utf-8")
    engine.reload()

    result = _save_composite_strategy(
        _composite_req("composite_blend", [("child_a", 1.0)]), request
    )
    assert result["ok"] is True
    assert result["source"] == "composite"
    assert engine.has("composite_blend")
    blend = engine.get("composite_blend")
    assert blend.execution_backend == "composite"
    assert blend.composite.children[0].strategy_id == "child_a"


def test_save_composite_rejects_missing_composite_prefix(tmp_path):
    engine, request, custom_dir, _ = _setup_engine(tmp_path)
    (custom_dir / "child_a.py").write_text(_filter_code("child_a"), encoding="utf-8")
    engine.reload()

    with pytest.raises(ValueError, match="composite_"):
        _save_composite_strategy(
            _composite_req("bad_prefix", [("child_a", 1.0)]), request
        )


def test_save_composite_rejects_missing_child(tmp_path):
    _engine, request, _, _ = _setup_engine(tmp_path)

    with pytest.raises(ValueError, match="不存在"):
        _save_composite_strategy(
            _composite_req("composite_blend", [("ghost", 1.0)]), request
        )


def test_save_composite_rejects_nested_composite(tmp_path):
    engine, request, custom_dir, _comp_dir = _setup_engine(tmp_path)
    (custom_dir / "leaf.py").write_text(_filter_code("leaf"), encoding="utf-8")
    engine.reload()
    # 先创建一个合法 composite
    _save_composite_strategy(
        _composite_req("composite_inner", [("leaf", 1.0)]), request
    )

    with pytest.raises(ValueError, match="嵌套"):
        _save_composite_strategy(
            _composite_req("composite_outer", [("composite_inner", 1.0)]), request
        )


def test_save_composite_update_mode(tmp_path):
    engine, request, custom_dir, _ = _setup_engine(tmp_path)
    (custom_dir / "child_a.py").write_text(_filter_code("child_a"), encoding="utf-8")
    (custom_dir / "child_b.py").write_text(_filter_code("child_b"), encoding="utf-8")
    engine.reload()
    _save_composite_strategy(
        _composite_req("composite_blend", [("child_a", 1.0)]), request
    )

    # 更新: 改子策略
    result = _save_composite_strategy(
        _composite_req("composite_blend", [("child_a", 0.5), ("child_b", 0.5)], mode="update"),
        request,
    )
    assert result["ok"]
    blend = engine.get("composite_blend")
    assert {c.strategy_id for c in blend.composite.children} == {"child_a", "child_b"}


def test_reload_same_length_same_second_uses_latest_strategy_source(tmp_path):
    engine, _, custom_dir, _ = _setup_engine(tmp_path)
    path = custom_dir / "child_a.py"
    for name in ("first", "later"):
        path.write_text(_filter_code("child_a").replace('"name": "child_a"', f'"name": "{name}"'), encoding="utf-8")
        os.utime(path, (1234567890, 1234567890))
        engine.reload()
        assert engine.get("child_a").meta["name"] == name


@pytest.mark.parametrize("weight", [True, False, -0.1, float("inf"), float("nan")])
def test_composite_editor_rejects_invalid_weight(weight):
    with pytest.raises(ValueError):
        CompositeChildItem(strategy_id="child_a", weight=weight)


def test_save_composite_update_rejects_non_composite(tmp_path):
    engine, request, custom_dir, _ = _setup_engine(tmp_path)
    # 一个普通(polars_expr)策略, 用 composite_ 前缀以通过 id 校验进入后续检查
    (custom_dir / "composite_plain.py").write_text(_filter_code("composite_plain"), encoding="utf-8")
    engine.reload()

    with pytest.raises(ValueError, match="不是叠加策略"):
        _save_composite_strategy(
            _composite_req("composite_plain", [], mode="update"), request
        )


# ───────────────────────── _strategy_detail ─────────────────────────


def test_strategy_detail_shows_composite_children(tmp_path):
    engine, request, custom_dir, _ = _setup_engine(tmp_path)
    (custom_dir / "child_a.py").write_text(_filter_code("child_a"), encoding="utf-8")
    (custom_dir / "child_b.py").write_text(_filter_code("child_b"), encoding="utf-8")
    engine.reload()
    _save_composite_strategy(
        _composite_req("composite_blend", [("child_a", 0.4), ("child_b", 0.6)]), request
    )

    detail = _strategy_detail(engine.get("composite_blend"))
    assert detail["execution_backend"] == "composite"
    assert detail["composite_children"] is not None
    children_map = {c["id"]: c["weight"] for c in detail["composite_children"]}
    assert children_map == {"child_a": 0.4, "child_b": 0.6}


def test_strategy_detail_non_composite_has_null_children(tmp_path):
    engine, _request, custom_dir, _ = _setup_engine(tmp_path)
    (custom_dir / "child_a.py").write_text(_filter_code("child_a"), encoding="utf-8")
    engine.reload()

    detail = _strategy_detail(engine.get("child_a"))
    assert detail["composite_children"] is None


# ───────────────────────── 删除防护 ─────────────────────────


@pytest.fixture
def configured_blend(tmp_path):
    engine, request, custom_dir, _ = _setup_engine(tmp_path)
    for name in ("child_a", "child_b"):
        (custom_dir / f"{name}.py").write_text(_filter_code(name), encoding="utf-8")
    engine.reload()
    _save_composite_strategy(_composite_req("composite_blend", [("child_a", 1.0)]), request)
    strategy_api.patch_config(strategy_api.SaveConfigRequest(
        strategy_id="composite_blend", overrides={"children": [{"strategy_id": "child_b", "weight": 0.75}]},
    ), request)
    return request, custom_dir


def test_composite_edit_replaces_configured_fields_and_keeps_other_preferences(tmp_path, configured_blend):
    request, _ = configured_blend
    sid = "composite_blend"
    strategy_api.patch_config(strategy_api.SaveConfigRequest(strategy_id=sid, overrides={
        "params": {"merge_mode": "intersect", "min_confirm": 2, "extra": 7},
        "name": "旧名称", "description": "旧说明", "stop_loss": -0.04, "display_limit": 19,
    }), request)
    _save_composite_strategy(_composite_req(
        sid, [("child_a", 0.25)], mode="update", name="新名称", description="新说明",
    ), request)
    detail = strategy_api.get_strategy(sid, request)
    assert detail["name"] == "新名称" and detail["description"] == "新说明"
    assert [(c["id"], c["weight"]) for c in detail["composite_children"]] == [("child_a", 0.25)]
    assert detail["params_defaults"] == {"merge_mode": "union", "min_confirm": 0, "extra": 7}
    assert strategy_config.load_override(tmp_path, sid) == {
        "params": {"extra": 7}, "stop_loss": -0.04, "display_limit": 19,
    }


def test_composite_edit_config_failure_restores_previous_source(tmp_path, configured_blend, monkeypatch):
    request, _ = configured_blend
    sid = "composite_blend"
    engine = request.app.state.strategy_engine
    path = engine.get(sid).file_path
    before = path.read_bytes(), strategy_config.load_override(tmp_path, sid)

    def unavailable(*args, **kwargs):
        raise OSError("write failed")

    monkeypatch.setattr(strategy_config, "save_override", unavailable)
    with pytest.raises(ValueError, match="write failed"):
        _save_composite_strategy(_composite_req(sid, [("child_a", 0.25)], mode="update", name="新"), request)
    assert (path.read_bytes(), strategy_config.load_override(tmp_path, sid)) == before
    assert engine.get(sid).meta["name"] == sid


@pytest.mark.parametrize("children", [{}, [{}], [{"strategy_id": "child_a", "weight": "NaN"}]])
def test_invalid_legacy_children_do_not_break_listing_or_use_defaults(tmp_path, configured_blend, children):
    request, _ = configured_blend
    sid = "composite_blend"
    strategy_config.save_override(tmp_path, sid, {"children": children})
    listed = {s["id"]: s for s in strategy_api.list_strategies(request)["strategies"]}
    assert set(listed) == {"child_a", "child_b", sid}
    assert listed[sid]["composite_children"] == []
    engine = request.app.state.strategy_engine
    with pytest.raises(ValueError):
        engine.resolve_composite_children(engine.get(sid), strategy_config.load_override(tmp_path, sid))


@pytest.mark.parametrize("save", [strategy_api.save_config, strategy_api.patch_config])
@pytest.mark.parametrize("children", [
    [], [{"strategy_id": "unknown"}], [{"strategy_id": "composite_blend"}],
    [{"strategy_id": "child_a"}, {"strategy_id": "child_a"}],
    [{"strategy_id": "child_a", "weight": "NaN"}], [{"strategy_id": "child_a", "weight": True}],
])
def test_composite_override_validation_precedes_write(tmp_path, configured_blend, save, children):
    request, _ = configured_blend
    original = strategy_config.load_override(tmp_path, "composite_blend")
    with pytest.raises(HTTPException) as exc:
        save(strategy_api.SaveConfigRequest(strategy_id="composite_blend", overrides={"children": children}), request)
    assert exc.value.status_code == 400
    assert strategy_config.load_override(tmp_path, "composite_blend") == original


@pytest.mark.parametrize("sid", ["child_a", "child_b"])
def test_delete_protects_declared_and_configured_children(configured_blend, sid):
    request, custom_dir = configured_blend
    with pytest.raises(HTTPException) as exc:
        strategy_api.delete_strategy(sid, request)
    assert exc.value.status_code == 409
    assert "composite_blend" in exc.value.detail
    assert (custom_dir / f"{sid}.py").is_file()


def test_configured_child_invalidates_own_and_parent_results(tmp_path, configured_blend):
    request, _ = configured_blend
    strategy_cache.write_cache(tmp_path, "2026-07-20", {
        sid: {"total": 1, "rows": [{"symbol": "600000.SH"}]} for sid in ("child_a", "child_b", "composite_blend")
    })
    strategy_api.patch_config(strategy_api.SaveConfigRequest(
        strategy_id="child_b", overrides={"params": {"factor": 2}},
    ), request)
    cached = strategy_cache.read_cache(tmp_path)
    for key in ("results", "today_ever_matched", "today_ever_rows"):
        assert set(cached[key]) == {"child_a"}


def test_delete_referenced_child_blocked(tmp_path):
    """删除被 composite 引用的子策略 → 409 fail-closed。"""
    engine, request, custom_dir, _ = _setup_engine(tmp_path)
    (custom_dir / "child_a.py").write_text(_filter_code("child_a"), encoding="utf-8")
    engine.reload()
    _save_composite_strategy(
        _composite_req("composite_blend", [("child_a", 1.0)]), request
    )

    # 直接调端点函数(delete_strategy 需要 request)
    from app.api.strategy import delete_strategy

    with pytest.raises(HTTPException) as exc_info:
        delete_strategy("child_a", request)
    assert exc_info.value.status_code == 409
    assert "composite_blend" in exc_info.value.detail


def test_delete_composite_itself_succeeds(tmp_path):
    """删除 composite 本身(不被引用)应成功。"""
    engine, request, custom_dir, _ = _setup_engine(tmp_path)
    (custom_dir / "child_a.py").write_text(_filter_code("child_a"), encoding="utf-8")
    engine.reload()
    _save_composite_strategy(
        _composite_req("composite_blend", [("child_a", 1.0)]), request
    )

    from app.api.strategy import delete_strategy

    result = delete_strategy("composite_blend", request)
    assert result["ok"] is True
    assert not engine.has("composite_blend")
