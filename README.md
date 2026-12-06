<p align="center"><img src="assets/logo/nexum-wordmark-dark.svg" alt="Nexum" width="280"></p>

# Nexum

One console for SOC alarms and incidents from every SIEM.

Nexum imports alarms from the SIEMs and EDR/XDR platforms of every organization a SOC serves (Microsoft Sentinel, Google SecOps, Splunk ES, CrowdStrike Falcon, Microsoft Defender XDR, Trend Vision One, SentinelOne, IBM QRadar, Elastic Security, Cortex XDR) into a single queue, where analysts take ownership, analyse, keep a journal, escalate and close with an outcome, with SLA tracking and two-way sync back to the source. AI assistance comes from [Mentis](https://github.com/thevidocq/mentis).

> **Status:** 0.2 – alarm core: Microsoft Sentinel connector, ingestion worker, alarm queue and incident handling (journal, analysis, outcomes) on top of the 0.1 foundations. Next: extracted fields, observables, source events and themes (0.3); real-time updates and sync back to the SIEM (0.4); Mentis triage (0.5). See [`docs/DESIGN.md`](docs/DESIGN.md) and [`INSTALL.md`](INSTALL.md). No SIEM to connect yet? The [source simulator](docs/SIMULATOR.md) provides realistic organizations, alarms and faults.

## Highlights

- Multi-tenant: platform → tenant (SOC) → organizations → connectors, isolated server-side with PostgreSQL row-level security.
- Full incident-handling workflow: state machine, append-only journal, structured analysis, incidents, outcomes, SLA policies.
- Built for teams: atomic take-ownership, optimistic locking, real-time updates over WebSocket, presence.
- Connector plugins with idempotent ingestion over Redis Streams, cross-source linking, transactional outbox for sync back.
- Complete logging: structured application log, hash-chained audit log, per-run integration log, platform events, metrics.
- Password + TOTP, server-side sessions, audit log.
- UI in English and Italian; codebase in English.

## Stack

FastAPI · PostgreSQL 16 · Redis 7 · React + TypeScript · Docker Compose

## Documentation

| Document | Content |
| --- | --- |
| [`docs/DESIGN.md`](docs/DESIGN.md) | Scope, roles, tenancy, alarm lifecycle, connectors, Mentis integration, security, architecture, roadmap |
| [`docs/LOGGING.md`](docs/LOGGING.md) | Logging, audit, integration log, metrics, event reference |
| [`docs/RELIABILITY.md`](docs/RELIABILITY.md) | Guarantees and mechanisms for ingestion, sync, UI and data |
| [`INSTALL.md`](INSTALL.md) | Installation, configuration, upgrade |
| [`docs/releases/`](docs/releases/) | Release notes with server commands |
| [`CLAUDE.md`](CLAUDE.md) | Development conventions |
| [`CHANGELOG.md`](CHANGELOG.md) | Changes |

## License

Proprietary. All rights reserved.
