"""SOAR webhook: start a playbook of any SOAR (or automation tool) that accepts a webhook.

The playbooks are listed in the configuration, one per line (`id | name`, or just a name). Starting one sends
`POST <webhook address>` with a JSON body: {"event": "nexum.playbook.run", "playbook": id, "alarm": {...}}, with
the shared token as `Authorization: Bearer <token>`. An answer {"id": ..., "url": ...} is shown as the run.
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
    clip,
    origin_of,
    status_error,
)

PRODUCT = "SOAR webhook"


class SoarWebhook(Connector):
    manifest = Manifest(name="soar_webhook", label=PRODUCT, version="1.0.0", type=SOAR, vendor="Generic",
                        description="Start the playbooks of any SOAR that accepts a webhook.")
    config_schema = {
        "type": "object",
        "required": ["url", "playbooks"],
        "properties": {
            "url": {"type": "string", "format": "uri", "title": "Webhook address", "maxLength": 500},
            "token": {"type": "string", "title": "Shared token", "secret": True, "maxLength": 500,
                      "description": "Sent as Authorization: Bearer <token>"},
            "playbooks": {"type": "string", "title": "Playbooks", "maxLength": 4000, "multiline": True,
                          "description": "One per line: id | name (or just a name)"},
        },
    }
    operations = (Operation("playbooks", "Playbooks", "The playbooks listed in the configuration.", PLAYBOOK),)
    actions = (
        Action("run_playbook", "Start playbook", "Send the webhook that starts the playbook.",
               {"playbook": Param("playbook id", pattern=r"[^\x00-\x1f|]{1,200}", max_length=200)}),
    )

    def _url(self, config: dict) -> str:
        url = base_url(config.get("url") or "")
        origin_of(url)
        return url

    def origins(self, config: dict) -> list[str]:
        return [origin_of(self._url(config))]

    def write_posts(self, config: dict) -> list[str]:
        return [self._url(config).split("?", 1)[0]]

    def test_connection(self, ctx: Context) -> str:
        n = len(_listed(ctx.config))
        if n == 0:
            raise ConnectorError("SOAR webhook: no playbooks listed", retryable=False, public=True)
        return f"Configured: {n} playbooks (the webhook is called only when a playbook is started)"

    def run(self, ctx: Context, operation: str, args: dict) -> list[Record]:
        if operation != "playbooks":
            raise ConnectorError(f"Unknown operation {operation}", retryable=False)
        return [Record(kind=PLAYBOOK, id=i, title=n) for i, n in _listed(ctx.config)]

    def act(self, ctx: Context, action: str, args: dict) -> Record:
        if action != "run_playbook":
            raise ConnectorError(f"Unknown action {action}", retryable=False)
        if args["playbook"] not in {i for i, _ in _listed(ctx.config)}:
            raise ConnectorError("SOAR webhook: this playbook is not listed", retryable=False, public=True)
        headers = {"Accept": "application/json"}
        if ctx.secrets.get("token"):
            headers["Authorization"] = f"Bearer {ctx.secrets['token']}"
        alarm = {k: args.get(k) or "" for k in ("alarm_ref", "alarm_title", "alarm_severity", "alarm_url",
                                                 "source_incident_id", "entities", "requested_by")}
        r = ctx.http.request("POST", self._url(ctx.config), json={"event": "nexum.playbook.run", "playbook": args["playbook"],
                                                                  "alarm": alarm}, headers=headers)
        if not 200 <= r.status < 300:
            e = status_error(PRODUCT, r.status)
            raise ConnectorError(str(e), retryable=False, public=e.public)
        # A 2xx is a start, whatever the body: an empty or plain-text answer ("OK") is not a failure (a failure here
        # would offer "Send again" and start it twice).
        try:
            body = r.json()
        except (ValueError, ConnectorError):
            body = None
        body = body if isinstance(body, dict) else {}
        url = body.get("url") if isinstance(body.get("url"), str) and body["url"].startswith("https://") else None
        return Record(kind=RUN, id=clip(body.get("id"), 120), title="Sent", url=url, fields={"State": "Sent"})


def _listed(config: dict) -> list[tuple[str, str]]:
    out = []
    for line in str(config.get("playbooks") or "").splitlines()[:100]:
        if not line.strip():
            continue
        ident, _, name = (x.strip() for x in line.partition("|"))
        out.append((clip(ident, 200), clip(name or ident, 160)))
    return out


connector = SoarWebhook()
