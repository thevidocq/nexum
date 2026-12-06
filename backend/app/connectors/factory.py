"""Instantiate a connector plugin from a stored connector (settings and decrypted secrets)."""

import json

from app.connectors import registry
from app.connectors.base import Connector as SourceConnector
from app.connectors.base import ConnectorType
from app.connectors.http import ConnectorError, SourceHttp
from app.core import crypto
from app.core.config import get_settings
from app.models import Connector


def build_connector(connector: Connector, http: SourceHttp) -> tuple[ConnectorType, SourceConnector]:
    plugin = registry.get(connector.type)
    if plugin is None:
        raise ConnectorError("configuration", f"no plugin for connector type '{connector.type}'")
    secrets = json.loads(crypto.decrypt(connector.secrets_enc)) if connector.secrets_enc else {}
    return plugin, plugin.factory(connector.config, secrets, http, simulator_endpoints(connector, plugin))


def simulator_endpoints(connector: Connector, plugin: ConnectorType) -> dict[str, str] | None:
    """Base URLs on the source simulator for a simulated connector; None for a real one.

    A simulated connector never falls back to the vendor: with the simulator off it does not run at all.
    """
    if not connector.simulated:
        return None
    settings = get_settings()
    if not settings.simulator_enabled:
        raise ConnectorError("simulator_disabled",
                             "simulated connector: the source simulator is off (NEXUM_SIMULATOR_ENABLED=false)")
    if not plugin.endpoints:
        raise ConnectorError("configuration", f"connector type '{plugin.type_id}' has no simulator emulation")
    base = settings.simulator_url.rstrip("/")
    return {name: f"{base}/{plugin.type_id}/{name}" for name in plugin.endpoints}
