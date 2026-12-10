"""Microsoft Sentinel playbooks (Logic Apps) as SOAR: list the playbooks, start one on the alarm's Sentinel incident.

API: Azure Resource Manager with an Entra ID app (client credentials). Permissions: *Logic App Contributor* on the
playbooks' resource group (to list and start them; Sentinel needs *Microsoft Sentinel Playbook Operator* too) and
*Microsoft Sentinel Responder* on the workspace. Starting is `incidents/{id}/runPlaybook`: the playbook receives the
incident as with a manual run in the Sentinel portal. Only for alarms that come from this Sentinel workspace.
"""

import re
import time
from urllib.parse import quote

from app.connectors.contract import (
    PLAYBOOK,
    RUN,
    SOAR,
    Action,
    Connector,
    ConnectorError,
    Context,
    Manifest,
    Operation,
    Param,
    Record,
    capped,
    clip,
    status_error,
)

PRODUCT = "Microsoft Sentinel playbooks"
LOGIN = "https://login.microsoftonline.com"
ARM = "https://management.azure.com"
PORTAL = "https://portal.azure.com"
SCOPE = "https://management.azure.com/.default"
GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
NAME = r"[A-Za-z0-9._()-]{1,90}"
PLAYBOOK_ID = r"/subscriptions/" + GUID + r"/resourceGroups/" + NAME + r"/providers/Microsoft\.Logic/workflows/" + NAME
LOGIC_API = "2019-05-01"
SENTINEL_API = "2023-06-01-preview"


class SentinelPlaybooks(Connector):
    manifest = Manifest(name="sentinel_playbooks", label=PRODUCT, version="1.0.0", type=SOAR, vendor="Microsoft",
                        description="Start Logic Apps playbooks on the alarm's Microsoft Sentinel incident.")
    config_schema = {
        "type": "object",
        "required": ["tenant_id", "client_id", "client_secret", "subscription_id", "resource_group", "workspace"],
        "properties": {
            "tenant_id": {"identity": True, "type": "string", "title": "Entra tenant ID", "pattern": GUID},
            "client_id": {"identity": True, "type": "string", "title": "Application (client) ID", "maxLength": 64},
            "client_secret": {"type": "string", "title": "Client secret", "secret": True, "maxLength": 500},
            "subscription_id": {"identity": True, "type": "string", "title": "Subscription ID", "pattern": GUID},
            "resource_group": {"identity": True, "type": "string", "title": "Workspace resource group", "maxLength": 90},
            "workspace": {"identity": True, "type": "string", "title": "Log Analytics workspace name", "maxLength": 90},
            "playbooks_resource_group": {"identity": True, "type": "string", "title": "Playbooks resource group",
                                         "maxLength": 90, "description": "Leave empty when it is the workspace's"},
        },
    }
    operations = (
        Operation("playbooks", "Playbooks", "The enabled Logic Apps playbooks of the resource group.", PLAYBOOK),
    )
    actions = (
        Action("run_playbook", "Start playbook", "Start a playbook on the alarm's Sentinel incident.",
               {"playbook": Param("resource ID of the Logic App", pattern=PLAYBOOK_ID, max_length=400)}),
    )

    def _cfg(self, config: dict, key: str, pattern: str = NAME) -> str:
        value = str(config.get(key) or "").strip()
        if not re.fullmatch(pattern, value):
            raise ConnectorError(f"Sentinel playbooks: invalid {key.replace('_', ' ')}", retryable=False, public=True)
        return value

    def _token_url(self, config: dict) -> str:
        return f"{LOGIN}/{self._cfg(config, 'tenant_id', GUID)}/oauth2/v2.0/token"

    def _workspace(self, config: dict) -> str:
        return (f"{ARM}/subscriptions/{self._cfg(config, 'subscription_id', GUID)}/resourceGroups/"
                f"{self._cfg(config, 'resource_group')}/providers/Microsoft.OperationalInsights/workspaces/"
                f"{self._cfg(config, 'workspace')}/providers/Microsoft.SecurityInsights")

    def _playbooks_group(self, config: dict) -> str:
        group = str(config.get("playbooks_resource_group") or "").strip() or self._cfg(config, "resource_group")
        if not re.fullmatch(NAME, group):
            raise ConnectorError("Sentinel playbooks: invalid playbooks resource group", retryable=False, public=True)
        return f"/subscriptions/{self._cfg(config, 'subscription_id', GUID)}/resourceGroups/{group}"

    def origins(self, config: dict) -> list[str]:
        return [LOGIN, ARM]

    def read_posts(self, config: dict) -> list[str]:
        return [self._token_url(config)]

    def write_posts(self, config: dict) -> list[str]:
        return [self._workspace(config) + "/incidents"]

    def test_connection(self, ctx: Context) -> str:
        n = len(self._list(ctx))
        return f"Connected: {n} playbooks readable"

    def run(self, ctx: Context, operation: str, args: dict) -> list[Record]:
        if operation != "playbooks":
            raise ConnectorError(f"Unknown operation {operation}", retryable=False)
        rows = [w for w in self._list(ctx) if (w.get("properties") or {}).get("state", "Enabled") == "Enabled"]
        rows.sort(key=lambda w: str(w.get("name") or "").lower())
        return capped([Record(kind=PLAYBOOK, id=str(w.get("id")), title=clip(w.get("name"), 120),
                              url=_portal(ctx.config, str(w.get("id"))),
                              fields={k: v for k, v in {"State": clip((w.get("properties") or {}).get("state"), 20),
                                                        "Location": clip(w.get("location"), 40)}.items() if v})
                       for w in rows if re.fullmatch(PLAYBOOK_ID, str(w.get("id") or ""))], 50)

    def act(self, ctx: Context, action: str, args: dict) -> Record:
        if action != "run_playbook":
            raise ConnectorError(f"Unknown action {action}", retryable=False)
        playbook = args["playbook"]
        sub = self._cfg(ctx.config, "subscription_id", GUID)
        if not playbook.lower().startswith(f"/subscriptions/{sub}/".lower()):
            raise ConnectorError("Sentinel playbooks: the playbook is not in the configured subscription",
                                 retryable=False, public=True)
        incident = (args.get("source_incident_id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9-]{1,100}", incident):
            raise ConnectorError("Sentinel playbooks: the alarm has no Sentinel incident", retryable=False, public=True)
        url = f"{self._workspace(ctx.config)}/incidents/{quote(incident, safe='')}/runPlaybook"
        r = ctx.http.request("POST", url, params={"api-version": SENTINEL_API},
                             headers={"Accept": "application/json", "Authorization": f"Bearer {self._token(ctx)}"},
                             json={"logicAppsResourceId": playbook, "tenantId": self._cfg(ctx.config, "tenant_id", GUID)})
        if r.status not in (200, 202, 204):
            raise _refused(r.status)
        return Record(kind=RUN, id="", title="Started", url=_portal(ctx.config, playbook) + "/logicApp_runs"
                      if _portal(ctx.config, playbook) else None, fields={"State": "Started", "Incident": incident})

    # --- Requests --------------------------------------------------------------------------

    def _list(self, ctx: Context) -> list[dict]:
        body = self._get(ctx, f"{ARM}{self._playbooks_group(ctx.config)}/providers/Microsoft.Logic/workflows",
                         {"api-version": LOGIC_API, "$top": "100"})
        return [w for w in body.get("value") or [] if isinstance(w, dict)]

    def _token(self, ctx: Context) -> str:
        st = ctx.state
        if st.get("token") and st.get("expires", 0) > time.time() + 60:
            return st["token"]
        if not ctx.config.get("client_id") or not ctx.secrets.get("client_secret"):
            raise ConnectorError("Sentinel playbooks: client ID or secret missing", retryable=False, public=True)
        r = ctx.http.request("POST", self._token_url(ctx.config), headers={"Accept": "application/json"},
                             data={"grant_type": "client_credentials", "client_id": ctx.config["client_id"],
                                   "client_secret": ctx.secrets["client_secret"], "scope": SCOPE})
        if r.status != 200:
            raise status_error(PRODUCT + " (sign-in)", r.status)
        body = r.json() or {}
        if not isinstance(body.get("access_token"), str):
            raise ConnectorError("Sentinel playbooks: no token in the answer", retryable=False)
        st["token"], st["expires"] = body["access_token"], time.time() + float(body.get("expires_in") or 3599)
        return st["token"]

    def _get(self, ctx: Context, url: str, params: dict) -> dict:
        r = ctx.http.request("GET", url, params=params,
                             headers={"Accept": "application/json", "Authorization": f"Bearer {self._token(ctx)}"})
        if r.status != 200:
            raise status_error(PRODUCT, r.status)
        body = r.json()
        if not isinstance(body, dict):
            raise ConnectorError("Sentinel playbooks: unexpected answer")
        return body


def _refused(status: int) -> ConnectorError:
    e = status_error(PRODUCT, status)
    return ConnectorError(str(e), retryable=False, public=e.public)  # an action is never repeated on its own


def _portal(config: dict, resource_id: str) -> str | None:
    tenant = str(config.get("tenant_id") or "")
    if not re.fullmatch(GUID, tenant) or not re.fullmatch(PLAYBOOK_ID, resource_id):
        return None
    return f"{PORTAL}/#@{tenant}/resource{resource_id}"


connector = SentinelPlaybooks()
