"""Cortex XSOAR: list the playbooks, start one on an incident made for the alarm.

API: the XSOAR REST API with an API key (header Authorization; for XSOAR 8 also the key ID, header
x-xdr-auth-id, and the API address `https://api-<tenant>/xsoar`). Listing is `POST /playbook/search` (a read);
starting creates an incident with the alarm's details and the playbook (`POST /incident`, createInvestigation).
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

PRODUCT = "Cortex XSOAR"
SEVERITY = {"informational": 0.5, "low": 1, "medium": 2, "high": 3, "critical": 4}


class CortexXsoar(Connector):
    manifest = Manifest(name="cortex_xsoar", label=PRODUCT, version="1.0.0", type=SOAR, vendor="Palo Alto Networks",
                        description="Start Cortex XSOAR playbooks on an incident made for the alarm.")
    config_schema = {
        "type": "object",
        "required": ["url", "api_key"],
        "properties": {
            "url": {"type": "string", "format": "uri", "title": "API address", "maxLength": 300,
                    "description": "XSOAR 6: https://xsoar.example.com; XSOAR 8: https://api-<tenant>/xsoar"},
            "api_key": {"type": "string", "title": "API key", "secret": True, "maxLength": 500},
            "api_key_id": {"identity": True, "type": "string", "title": "API key ID (XSOAR 8)", "maxLength": 20},
            "console_url": {"type": "string", "format": "uri", "title": "Console address", "maxLength": 300,
                            "description": "For the links to incidents (optional)"},
            "incident_type": {"type": "string", "title": "Incident type", "maxLength": 80, "default": "Unclassified"},
        },
    }
    operations = (Operation("playbooks", "Playbooks", "The playbooks that are not hidden.", PLAYBOOK),)
    actions = (
        Action("run_playbook", "Start playbook", "Start a playbook on an incident made for the alarm.",
               {"playbook": Param("playbook id", pattern=r"[A-Za-z0-9 _.:()-]{1,200}", max_length=200)}),
    )

    def _base(self, config: dict) -> str:
        url = base_url(config.get("url") or "")
        origin_of(url)
        return url

    def origins(self, config: dict) -> list[str]:
        return [origin_of(self._base(config))]

    def read_posts(self, config: dict) -> list[str]:
        return [self._base(config) + "/playbook/search"]

    def write_posts(self, config: dict) -> list[str]:
        return [self._base(config) + "/incident"]

    def test_connection(self, ctx: Context) -> str:
        n = len(self._search(ctx))
        return f"Connected: {n} playbooks readable"

    def run(self, ctx: Context, operation: str, args: dict) -> list[Record]:
        if operation != "playbooks":
            raise ConnectorError(f"Unknown operation {operation}", retryable=False)
        rows = sorted(self._search(ctx), key=lambda p: str(p.get("name") or "").lower())
        return capped([Record(kind=PLAYBOOK, id=clip(p.get("id"), 200), title=clip(p.get("name"), 160),
                              fields={k: v for k, v in {"Description": clip(p.get("comment"), 300),
                                                        "Tags": clip(", ".join(map(str, p.get("tags") or [])), 120)}.items() if v})
                       for p in rows if p.get("id")], 100)

    def act(self, ctx: Context, action: str, args: dict) -> Record:
        if action != "run_playbook":
            raise ConnectorError(f"Unknown action {action}", retryable=False)
        details = "\n".join(x for x in (f"Nexum alarm: {args.get('alarm_url')}", args.get("entities")) if x)
        body = self._req(ctx, "/incident", {
            "name": clip(f"{args.get('alarm_ref')} {args.get('alarm_title')}".strip(), 200) or "Nexum alarm",
            "type": str(ctx.config.get("incident_type") or "Unclassified")[:80],
            "severity": SEVERITY.get(args.get("alarm_severity") or "", 2), "details": details[:4000],
            "playbookId": args["playbook"], "createInvestigation": True,
            "labels": [{"type": "Nexum", "value": args.get("alarm_url") or ""},
                       {"type": "Source incident", "value": args.get("source_incident_id") or ""}]}, action=True)
        ident = str(body.get("id") or "")
        console = base_url(ctx.config.get("console_url") or "")
        url = f"{console}/#/Details/{ident}" if console.lower().startswith("https://") and ident.isalnum() else None
        return Record(kind=RUN, id=ident, title="Started", url=url, fields={"State": "Started", "Incident": ident})

    def _search(self, ctx: Context) -> list[dict]:
        body = self._req(ctx, "/playbook/search", {"query": "hidden:F", "page": 0, "size": 100})
        return [p for p in body.get("playbooks") or [] if isinstance(p, dict)]

    def _req(self, ctx: Context, path: str, payload: dict, action: bool = False) -> dict:
        key = ctx.secrets.get("api_key")
        if not key:
            raise ConnectorError("Cortex XSOAR: API key missing", retryable=False, public=True)
        headers = {"Accept": "application/json", "Authorization": key}
        if ctx.config.get("api_key_id"):
            headers["x-xdr-auth-id"] = str(ctx.config["api_key_id"])
        r = ctx.http.request("POST", self._base(ctx.config) + path, json=payload, headers=headers)
        if r.status not in (200, 201):
            e = status_error(PRODUCT, r.status)
            raise ConnectorError(str(e), retryable=e.retryable and not action, public=e.public)
        body = r.json()
        if not isinstance(body, dict):
            raise ConnectorError("Cortex XSOAR: unexpected answer", retryable=not action)
        return body


connector = CortexXsoar()
