<p align="center"><img src="assets/logo/nexum-wordmark-dark.svg" alt="Nexum" width="280"></p>

# Nexum

One console for SOC alarms and incidents from every SIEM.

Nexum imports alarms from the SIEMs of every customer a SOC serves (Microsoft Sentinel, Google SecOps, Splunk ES, IBM QRadar, Elastic Security) into a single queue, where analysts take ownership, analyse, keep a journal, escalate and close with an outcome, with SLA tracking and two-way sync back to the source SIEM. AI assistance comes from [Mentis](https://github.com/thevidocq/mentis).

> **Status:** design phase. No code yet. See [`docs/DESIGN.md`](docs/DESIGN.md).

## Highlights

- Multi-tenant: platform → tenant (SOC) → customers → connectors, isolated server-side with PostgreSQL row-level security.
- Full incident-handling workflow: state machine, append-only journal, structured analysis, incidents, outcomes, SLA policies.
- Built for teams: atomic take-ownership, optimistic locking, real-time updates over WebSocket, presence.
- Connector plugins with idempotent ingestion over Redis Streams.
- Password + TOTP, server-side sessions, audit log.
- UI in English and Italian; codebase in English.

## Stack

FastAPI · PostgreSQL 16 · Redis 7 · React + TypeScript · Docker Compose

## Documentation

| Document | Content |
| --- | --- |
| [`docs/DESIGN.md`](docs/DESIGN.md) | Scope, roles, tenancy, alarm lifecycle, connectors, Mentis integration, security, architecture, roadmap |
| [`CLAUDE.md`](CLAUDE.md) | Development conventions |
| [`CHANGELOG.md`](CHANGELOG.md) | Changes |

## License

Proprietary. All rights reserved.
