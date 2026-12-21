"""Google Security Operations SOAR (formerly Siemplify): list the playbooks, attach one to the alarm's case.

API: the SOAR external API with an API key (header AppKey). Listing is `POST playbooks/GetWorkflowMenuCards`
(a read); starting attaches the playbook to the case (`POST playbooks/AttachWorkflowToCase`), which runs it.
Only for alarms that come from Google SecOps: the case is the alarm's source incident (a number).
"""

import re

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
    base_url,
    capped,
    clip,
    origin_of,
    status_error,
)

PRODUCT = "Google SecOps SOAR"
API = "/api/external/v1"


class SecOpsSoar(Connector):
    manifest = Manifest(name="secops_soar", label=PRODUCT, version="1.0.0", type=SOAR, vendor="Google",
                        description="Attach Google SecOps SOAR playbooks to the alarm's case.")
    config_schema = {
        "type": "object",
        "required": ["url", "api_key"],
        "properties": {
            "url": {"type": "string", "format": "uri", "title": "SOAR address", "maxLength": 300,
                    "description": "e.g. https://example.siemplify-soar.com"},
            "api_key": {"type": "string", "title": "API key", "secret": True, "maxLength": 300},
        },
    }
    operations = (Operation("playbooks", "Playbooks", "The enabled playbooks.", PLAYBOOK),)
    actions = (
        Action("run_playbook", "Start playbook", "Attach a playbook to the alarm's case, which runs it.",
               {"playbook": Param("playbook name", pattern=r"[^\x00-\x1f\"\\\\]{1,200}", max_length=200)}),
    )

    def _base(self, config: dict) -> str:
        url = base_url(config.get("url") or "")
        origin_of(url)
        return url

    def origins(self, config: dict) -> list[str]:
        return [origin_of(self._base(config))]

    def read_posts(self, config: dict) -> list[str]:
        return [self._base(config) + API + "/playbooks/GetWorkflowMenuCards"]

    def write_posts(self, config: dict) -> list[str]:
        return [self._base(config) + API + "/playbooks/AttachWorkflowToCase"]

    def test_connection(self, ctx: Context) -> str:
        return f"Connected: {len(self._cards(ctx))} playbooks readable"

    def run(self, ctx: Context, operation: str, args: dict) -> list[Record]:
        if operation != "playbooks":
            raise ConnectorError(f"Unknown operation {operation}", retryable=False)
        rows = [p for p in self._cards(ctx) if p.get("isEnabled", True) and p.get("name")]
        rows.sort(key=lambda p: str(p.get("name")).lower())
        # The API attaches a playbook by name: the name is the id.
        return capped([Record(kind=PLAYBOOK, id=clip(p.get("name"), 200), title=clip(p.get("name"), 160),
                              fields={k: v for k, v in {"Description": clip(p.get("description"), 300),
                                                        "Category": clip(p.get("categoryName"), 60)}.items() if v})
                       for p in rows], 100)

    def act(self, ctx: Context, action: str, args: dict) -> Record:
        if action != "run_playbook":
            raise ConnectorError(f"Unknown action {action}", retryable=False)
        case = (args.get("source_incident_id") or "").strip()
        if not re.fullmatch(r"\d{1,18}", case):
            raise ConnectorError("Google SecOps SOAR: the alarm has no SecOps case", retryable=False, public=True)
        self._req(ctx, "/playbooks/AttachWorkflowToCase", {"cyberCaseId": int(case), "wfName": args["playbook"],
                                                           "shouldRunAutomatic": True}, action=True)
        return Record(kind=RUN, id="", title="Started", url=f"{self._base(ctx.config)}/cases/dynamic-view/{case}",
                      fields={"State": "Started", "Case": case})

    def _cards(self, ctx: Context) -> list[dict]:
        body = self._req(ctx, "/playbooks/GetWorkflowMenuCards", [1])
        rows = body if isinstance(body, list) else (body or {}).get("items") if isinstance(body, dict) else []
        return [p for p in rows or [] if isinstance(p, dict)]

    def _req(self, ctx: Context, path: str, payload, action: bool = False):
        key = ctx.secrets.get("api_key")
        if not key:
            raise ConnectorError("Google SecOps SOAR: API key missing", retryable=False, public=True)
        r = ctx.http.request("POST", self._base(ctx.config) + API + path, json=payload,
                             headers={"Accept": "application/json", "AppKey": key})
        if r.status not in (200, 201, 204):
            e = status_error(PRODUCT, r.status)
            raise ConnectorError(str(e), retryable=e.retryable and not action, public=e.public)
        if r.status == 204 or not (r.text or "").strip():
            return {}
        try:
            return r.json()
        except (ValueError, ConnectorError):
            if action:  # done: a body that is not JSON does not undo it (never reported as failed, never sent twice)
                return {}
            raise


connector = SecOpsSoar()
