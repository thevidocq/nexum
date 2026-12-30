"""Splunk SOAR: list the active playbooks, start one on a container made for the alarm.

API: the Splunk SOAR REST API with the token of an automation user (header ph-auth-token). Starting a playbook
creates a container (event) for the alarm, or reuses the one made earlier (same source data identifier), with
the alarm's entities as its description, then runs the playbook on it (`/rest/playbook_run`, scope new).
"""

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

PRODUCT = "Splunk SOAR"
SEVERITY = {"informational": "low", "low": "low", "medium": "medium", "high": "high", "critical": "high"}


class SplunkSoar(Connector):
    manifest = Manifest(name="splunk_soar", label=PRODUCT, version="1.0.1", type=SOAR, vendor="Splunk",
                        description="Start Splunk SOAR playbooks on a container made for the alarm.")
    config_schema = {
        "type": "object",
        "required": ["url", "token"],
        "properties": {
            "url": {"type": "string", "format": "uri", "title": "Splunk SOAR address", "maxLength": 300},
            "token": {"type": "string", "title": "Automation user token", "secret": True, "maxLength": 300},
            "label": {"type": "string", "title": "Container label", "maxLength": 60, "default": "events",
                      "description": "Label of the containers made for alarms (it must exist in Splunk SOAR)"},
        },
    }
    operations = (Operation("playbooks", "Playbooks", "The active playbooks.", PLAYBOOK),)
    actions = (
        Action("run_playbook", "Start playbook", "Start a playbook on a container made for the alarm.",
               {"playbook": Param("playbook id", pattern=r"\d{1,12}", max_length=12)}),
    )

    def _base(self, config: dict) -> str:
        url = base_url(config.get("url") or "")
        origin_of(url)
        return url

    def origins(self, config: dict) -> list[str]:
        return [origin_of(self._base(config))]

    def write_posts(self, config: dict) -> list[str]:
        b = self._base(config)
        return [b + "/rest/container", b + "/rest/playbook_run"]

    def test_connection(self, ctx: Context) -> str:
        self._req(ctx, "GET", "/rest/playbook", params={"page_size": "1"})
        return "Connected: playbooks readable"

    def run(self, ctx: Context, operation: str, args: dict) -> list[Record]:
        if operation != "playbooks":
            raise ConnectorError(f"Unknown operation {operation}", retryable=False)
        body = self._req(ctx, "GET", "/rest/playbook", params={"_filter_active": "true", "page_size": "100", "sort": "name"})
        rows = [p for p in body.get("data") or [] if isinstance(p, dict) and isinstance(p.get("id"), int)]
        return capped([Record(kind=PLAYBOOK, id=str(p["id"]), title=clip(f"{p.get('_pretty_scm') or p.get('scm') or 'local'}/{p.get('name')}", 160),
                              url=f"{self._base(ctx.config)}/playbook/{p['id']}",
                              fields={k: v for k, v in {"Category": clip(p.get("category"), 60),
                                                        "Tags": clip(", ".join(map(str, p.get("tags") or [])), 120)}.items() if v})
                       for p in rows], 100)

    def act(self, ctx: Context, action: str, args: dict) -> Record:
        if action != "run_playbook":
            raise ConnectorError(f"Unknown action {action}", retryable=False)
        try:
            container = self._container(ctx, args)
        except ConnectorError as e:  # no playbook runs before the container is there
            e.not_started = True
            raise
        body = self._req(ctx, "POST", "/rest/playbook_run", json={"container_id": container, "playbook_id": int(args["playbook"]),
                                                                  "scope": "new", "run": True}, action=True)
        run_id = body.get("playbook_run_id")
        return Record(kind=RUN, id=str(run_id or ""), title="Started", url=f"{self._base(ctx.config)}/mission/{container}",
                      fields={"State": "Started", "Container": str(container)})

    def _container(self, ctx: Context, args: dict) -> int:
        description = "\n".join(x for x in (args.get("alarm_url"), args.get("entities")) if x)
        body = self._req(ctx, "POST", "/rest/container", json={
            "name": clip(f"{args.get('alarm_ref')} {args.get('alarm_title')}".strip(), 200) or "Nexum alarm",
            "label": str(ctx.config.get("label") or "events")[:60], "severity": SEVERITY.get(args.get("alarm_severity") or "", "medium"),
            # Unique per Nexum alarm (its URL holds its id): an incident number repeats across organizations.
            "source_data_identifier": f"nexum-{args.get('alarm_url') or args.get('alarm_ref')}"[:200],
            "description": description[:2000]}, action=True)
        ident = body.get("id") or body.get("existing_container_id")
        if not isinstance(ident, int):
            raise ConnectorError("Splunk SOAR: the container could not be made", retryable=False, public=True)
        return ident

    def _req(self, ctx: Context, method: str, path: str, *, params: dict | None = None, json: dict | None = None,
             action: bool = False) -> dict:
        token = ctx.secrets.get("token")
        if not token:
            raise ConnectorError("Splunk SOAR: token missing", retryable=False, public=True)
        r = ctx.http.request(method, self._base(ctx.config) + path, params=params, json=json,
                             headers={"Accept": "application/json", "ph-auth-token": token})
        if r.status not in (200, 201):
            e = status_error(PRODUCT, r.status)
            raise ConnectorError(str(e), retryable=e.retryable and not action, public=e.public)
        body = r.json()
        if not isinstance(body, dict):
            raise ConnectorError("Splunk SOAR: unexpected answer", retryable=not action)
        return body


connector = SplunkSoar()
