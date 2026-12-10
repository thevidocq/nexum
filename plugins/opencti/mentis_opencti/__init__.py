"""OpenCTI connector (read-only): what the organization's threat intelligence knows of an observable (IP,
domain, hash, URL, e-mail address) and the indicators that match a value.

API: the OpenCTI GraphQL API (`<address>/graphql`) with the API token of a user that can read the knowledge
(Bearer). Queries are POSTs that only read. Links open the OpenCTI platform.
"""

from app.connectors.contract import (
    INDICATOR,
    THREAT_INTEL,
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

PRODUCT = "OpenCTI"
VALUE = r"[^\s\"\\]{3,2000}"

OBSERVABLES = """query Observables($search: String!, $first: Int!) {
  stixCyberObservables(search: $search, first: $first, orderBy: updated_at, orderMode: desc) {
    edges { node { id entity_type observable_value x_opencti_score created_at updated_at
      createdBy { name } objectLabel { value } objectMarking { definition }
      indicators(first: 5) { edges { node { name x_opencti_score valid_until } } }
      reports(first: 1) { pageInfo { globalCount } } } }
  }
}"""

INDICATORS = """query Indicators($search: String!, $first: Int!) {
  indicators(search: $search, first: $first, orderBy: updated_at, orderMode: desc) {
    edges { node { id name pattern pattern_type indicator_types x_opencti_score valid_from valid_until revoked
      updated_at createdBy { name } objectLabel { value } objectMarking { definition }
      killChainPhases { phase_name } } }
  }
}"""


class OpenCti(Connector):
    manifest = Manifest(name="opencti", label=PRODUCT, version="1.0.0", type=THREAT_INTEL, vendor="Filigran",
                        description="Observables and indicators from the organization's OpenCTI: score, labels, source, reports.")
    config_schema = {
        "type": "object",
        "required": ["url", "api_token"],
        "properties": {
            "url": {"type": "string", "format": "uri", "title": "OpenCTI address", "maxLength": 300,
                    "description": "e.g. https://opencti.example.com"},
            "api_token": {"type": "string", "title": "API token", "secret": True, "maxLength": 200,
                          "description": "Token of a user with read access to the knowledge (profile › API access)"},
        },
    }
    operations = (
        Operation("observable", "Observable", "What the threat intelligence knows of an IP address, domain, file hash, URL or e-mail "
                  "address: score, labels, source, matching indicators, reports that mention it.",
                  INDICATOR, {"value": Param("the value: IP, domain, hash, URL or e-mail address", pattern=VALUE, max_length=2000)}),
        Operation("indicators", "Indicators", "Detection indicators whose name or pattern contains a value: pattern, score, validity, "
                  "kill chain phases.", INDICATOR, {"value": Param("value or words to search", pattern=VALUE, max_length=200, identifier=False)}),
    )

    def _base(self, config: dict) -> str:
        url = base_url(config.get("url") or "")
        origin_of(url)  # checks the scheme
        return url

    def origins(self, config: dict) -> list[str]:
        return [origin_of(self._base(config))]

    def read_posts(self, config: dict) -> list[str]:
        return [self._base(config) + "/graphql"]

    def test_connection(self, ctx: Context) -> str:
        about = (self._query(ctx, "query { about { version } }", {}) or {}).get("about") or {}
        return f"Connected: OpenCTI {clip(about.get('version'), 20)}".strip()

    def run(self, ctx: Context, operation: str, args: dict) -> list[Record]:
        base = self._base(ctx.config)
        if operation == "observable":
            data = self._query(ctx, OBSERVABLES, {"search": args["value"], "first": 6})
            nodes = _nodes(data.get("stixCyberObservables"))
            # The exact value first: the search also matches values that only contain it.
            nodes.sort(key=lambda n: str(n.get("observable_value") or "").lower() != args["value"].lower())
            return capped([_observable(base, n) for n in nodes], 5)
        if operation == "indicators":
            data = self._query(ctx, INDICATORS, {"search": args["value"], "first": 6})
            return capped([_indicator(base, n) for n in _nodes(data.get("indicators"))], 5)
        raise ConnectorError(f"Unknown operation {operation}", retryable=False)

    def _query(self, ctx: Context, query: str, variables: dict) -> dict:
        token = ctx.secrets.get("api_token")
        if not token:
            raise ConnectorError("OpenCTI: API token missing", retryable=False, public=True)
        r = ctx.http.request("POST", self._base(ctx.config) + "/graphql", json={"query": query, "variables": variables},
                             headers={"Accept": "application/json", "Authorization": f"Bearer {token}"})
        if r.status != 200:
            raise status_error(PRODUCT, r.status)
        body = r.json()
        if not isinstance(body, dict):
            raise ConnectorError("OpenCTI returned an unexpected answer")
        if body.get("errors"):
            # The messages may quote the query or the token: only say that it was refused.
            raise ConnectorError("OpenCTI refused the query (check the user's access to the knowledge)", retryable=False, public=True)
        return body.get("data") if isinstance(body.get("data"), dict) else {}


def _nodes(conn) -> list[dict]:
    edges = conn.get("edges") if isinstance(conn, dict) else None
    return [e["node"] for e in edges or [] if isinstance(e, dict) and isinstance(e.get("node"), dict)]


def _names(items, key: str) -> str:
    return clip(", ".join(str(i.get(key)) for i in items or [] if isinstance(i, dict) and i.get(key)), 200)


def _score(value) -> str:
    return f"{value}/100" if isinstance(value, int) else ""


def _observable(base: str, n: dict) -> Record:
    indicators = _nodes(n.get("indicators"))
    reports = ((n.get("reports") or {}).get("pageInfo") or {}).get("globalCount") if isinstance(n.get("reports"), dict) else None
    fields = {"Type": clip(n.get("entity_type"), 60), "Score": _score(n.get("x_opencti_score")),
              "Labels": _names(n.get("objectLabel"), "value"), "Marking": _names(n.get("objectMarking"), "definition"),
              "Source": clip((n.get("createdBy") or {}).get("name") if isinstance(n.get("createdBy"), dict) else None, 120),
              "Reports": clip(reports, 10) if reports else "", "First seen": clip(n.get("created_at"), 40)}
    text = "\n".join(f"- {clip(i.get('name'), 200)} (score {_score(i.get('x_opencti_score')) or '—'}, valid until "
                     f"{clip(i.get('valid_until'), 40) or '—'})" for i in indicators)
    return Record(kind=INDICATOR, id=clip(n.get("observable_value"), 200), title=clip(n.get("entity_type"), 60) or "Observable",
                  url=_link(base, "observables", n.get("id")), fields={k: v for k, v in fields.items() if v},
                  text=("Indicators:\n" + text) if text else None, updated=clip(n.get("updated_at"), 40) or None)


def _indicator(base: str, n: dict) -> Record:
    fields = {"Pattern": clip(n.get("pattern"), 300), "Pattern type": clip(n.get("pattern_type"), 30),
              "Types": clip(", ".join(map(str, n.get("indicator_types") or [])), 120), "Score": _score(n.get("x_opencti_score")),
              "Valid from": clip(n.get("valid_from"), 40), "Valid until": clip(n.get("valid_until"), 40),
              "Revoked": "yes" if n.get("revoked") else "", "Labels": _names(n.get("objectLabel"), "value"),
              "Kill chain": _names(n.get("killChainPhases"), "phase_name"), "Marking": _names(n.get("objectMarking"), "definition"),
              "Source": clip((n.get("createdBy") or {}).get("name") if isinstance(n.get("createdBy"), dict) else None, 120)}
    return Record(kind=INDICATOR, id=clip(n.get("name"), 200), title="Indicator", url=_link(base, "indicators", n.get("id")),
                  fields={k: v for k, v in fields.items() if v}, updated=clip(n.get("updated_at"), 40) or None)


def _link(base: str, section: str, ident) -> str | None:
    ident = str(ident or "")
    if not ident or not all(c.isalnum() or c == "-" for c in ident):
        return None
    return f"{base}/dashboard/observations/{section}/{ident}"


connector = OpenCti()
