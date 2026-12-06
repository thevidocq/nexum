"""Instantiate a connector plugin from a stored connector (settings and decrypted secrets)."""

import json

from app.connectors import registry
from app.connectors.base import Connector as SourceConnector
from app.connectors.base import ConnectorType
from app.connectors.http import ConnectorError, SourceHttp
from app.core import crypto
from app.models import Connector


def build_connector(connector: Connector, http: SourceHttp) -> tuple[ConnectorType, SourceConnector]:
    plugin = registry.get(connector.type)
    if plugin is None:
        raise ConnectorError("configuration", f"no plugin for connector type '{connector.type}'")
    secrets = json.loads(crypto.decrypt(connector.secrets_enc)) if connector.secrets_enc else {}
    return plugin, plugin.factory(connector.config, secrets, http)
