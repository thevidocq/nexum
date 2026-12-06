"""Discovers connector plugins in the top-level `connectors` package (one sub-package per source)."""

import importlib
import pkgutil
from functools import lru_cache

from app.connectors.base import ConnectorType


@lru_cache
def plugins() -> dict[str, ConnectorType]:
    import connectors  # the plugin package, outside `app`

    found: dict[str, ConnectorType] = {}
    for info in pkgutil.iter_modules(connectors.__path__):
        module = importlib.import_module(f"connectors.{info.name}")
        plugin = getattr(module, "PLUGIN", None)
        if isinstance(plugin, ConnectorType):
            if plugin.type_id in found:
                raise RuntimeError(f"two connector plugins declare type '{plugin.type_id}'")
            found[plugin.type_id] = plugin
    return dict(sorted(found.items()))


def get(type_id: str) -> ConnectorType | None:
    return plugins().get(type_id)
