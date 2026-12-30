<p align="center"><img src="assets/logo/nexum-wordmark-dark.svg" alt="Nexum" width="280"></p>

# Nexum

AI investigation gateway for managed SOCs, with an analyst in the loop.

Nexum reads the alarms of every organization a SOC serves from their SIEM (Microsoft Sentinel, Splunk Enterprise Security, Google SecOps), lets an AI investigation agent query those sources and the organization's procedures in [Mentis](https://github.com/thevidocq/mentis), and proposes a verdict with its evidence and the update for the source incident. An analyst reviews, asks for follow-ups and approves: nothing is written to a source without that approval, unless the organization's policy allows it for a narrow case.

> **Status:** towards the first release; the version is in [`CHANGELOG.md`](CHANGELOG.md). Installation: [`INSTALL.md`](INSTALL.md). No SIEM to connect yet? The [source simulator](docs/SIMULATOR.md) provides realistic organizations, alarms and faults.

## Highlights

- Multi-tenant: platform → tenant (SOC) → organizations → connectors, isolated server-side with PostgreSQL row-level security.
- Investigation agent: read-only queries on each organization's own source within per-organization limits, organization context from Mentis, numbered evidence with links to the source.
- Cases: alarms of one attack grouped, with one verdict.
- Analyst in the loop: proposed verdict and source update, approve / edit / reject, follow-up requests; approval policy per organization.
- Connector plugins with idempotent ingestion over Redis Streams; source updates only through a transactional outbox.
- Complete logging: structured application log, hash-chained audit log, per-run integration log, platform events.
- Password + TOTP, server-side sessions, audit log.
- UI in English and Italian; codebase in English.

## Stack

FastAPI · PostgreSQL 16 · Redis 7 · React + TypeScript · Docker Compose

## Documentation

| Document | Content |
| --- | --- |
| [`docs/DESIGN.md`](docs/DESIGN.md) | Direction (investigation gateway), scope, roles, tenancy, alarm lifecycle, connectors, Mentis, security, architecture, planned |
| [`docs/LOGGING.md`](docs/LOGGING.md) | Logging, audit, integration log, event reference |
| [`docs/SIMULATOR.md`](docs/SIMULATOR.md) | Source simulator: scenarios, faults, evaluation of the investigations |
| [`docs/RELIABILITY.md`](docs/RELIABILITY.md) | Guarantees and mechanisms for ingestion, sync, UI and data |
| [`INSTALL.md`](INSTALL.md) | Installation, configuration, upgrade |
| [`docs/releases/`](docs/releases/) | Release notes with server commands |
| [`CLAUDE.md`](CLAUDE.md) | Development conventions |
| [`CHANGELOG.md`](CHANGELOG.md) | Changes |

## License

Proprietary. All rights reserved.
