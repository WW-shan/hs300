"""Custom data source extension points."""
from app.data_providers.custom.loader import (
    create_provider,
    data_sources_dir,
    delete_config,
    errors,
    get_config_dict,
    get_provider,
    install_plugin,
    is_builtin,
    is_custom_provider,
    list_plugins,
    list_sources,
    load_all,
    minute_config_fingerprint,
    names,
    plugin_manifest,
    probe_plugin_key,
    provider_has_dataset,
    refresh_plugin,
    save_config,
    uninstall_plugin,
)


def requested_scope_kwargs(provider) -> dict[str, bool]:
    """系统已选定本次标的，显式关闭支持该选项的插件的默认 HS300 限制。"""
    return {"hs300_only": False} if getattr(provider, "supports_hs300_only", False) is True else {}


__all__ = [
    "create_provider",
    "data_sources_dir",
    "delete_config",
    "errors",
    "get_config_dict",
    "get_provider",
    "install_plugin",
    "is_builtin",
    "is_custom_provider",
    "list_plugins",
    "list_sources",
    "load_all",
    "minute_config_fingerprint",
    "names",
    "plugin_manifest",
    "probe_plugin_key",
    "provider_has_dataset",
    "refresh_plugin",
    "requested_scope_kwargs",
    "save_config",
    "uninstall_plugin",
]
