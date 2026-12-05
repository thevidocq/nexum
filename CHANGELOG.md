# Changelog

All notable changes to this project are documented here. Every commit updates this file so that work can be resumed from any session.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow [SemVer](https://semver.org/).

## [Unreleased]

### Added
- Project design document (`docs/DESIGN.md`): scope, roles and permissions, tenancy, alarm lifecycle, connectors, ingestion pipeline, Mentis integration, UI and i18n, authentication, performance targets, architecture, roadmap.
- Development conventions (`CLAUDE.md`), README, logo (`assets/logo/`).
- Logging and observability specification (`docs/LOGGING.md`): application log, audit log with hash chain, integration log, platform events, correlation ids, redaction, metrics, health endpoints, forwarding, retention, event reference.
- Reliability specification (`docs/RELIABILITY.md`): guarantees, exactly-once ingestion effect, reconciliation, quarantine, cross-source linking, transactional outbox and dead letter, connector resilience and health, UI resilience, backups, test levels, SLOs.
- EDR/XDR sources in the connector plan: CrowdStrike Falcon, Microsoft Defender XDR, Trend Vision One, SentinelOne, Palo Alto Cortex XDR; roadmap updated.
