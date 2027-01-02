# Nexum – development conventions

Read `docs/DESIGN.md` before changing anything. It is the source of truth for scope and decisions.

## Rules

- **English only** in the repository: code, comments, docs, commit messages, API messages, logs.
- **No hard-coded UI strings.** Every user-facing text is a key in `frontend/src/i18n/<lang>.json`; English and Italian are kept complete. The backend returns error codes plus English text; the UI translates the code.
- **Update `CHANGELOG.md` on every commit** (under `[Unreleased]`), so another session can resume the work.
- **Keep docs current:** `docs/DESIGN.md`, `INSTALL.md` and the in-app help (`frontend/src/help/<lang>/*.md`, in every language) must reflect the latest implementation. A feature is not done until its documentation is updated.
- **Pull requests only:** work on a branch, open a PR, the owner merges. Never push to `main` directly.
- **Structural fixes only:** fix the root cause. If a change is a workaround, say so explicitly in the PR.
- **Modular code:** no monolithic files; one responsibility per module or component.
- **Tenant isolation is server-side:** every query filters by the tenant of the request context, never by client input alone; row-level security stays enabled on tenant-owned tables.
- **Check permissions, not roles:** endpoints and services call the permission checks in `backend/app/core/permissions.py`; never compare role names.
- **New behaviours are tenant settings,** editable or switchable off by Tenant Admins and Super Admin.
- **No hidden controls:** a deterministic control on what the agent or Nexum decides, limits or blocks has its entry in `backend/app/guardrails/catalog.py` (a setting, or *fixed* with its reason) and its texts, so the Guardrails page shows it.
- **Prompts are general:** a text for a model never refers to a given alarm, case or simulated activity. A mistake seen in one investigation becomes a rule that holds for any alarm, source and organization.
- **Connectors are plugins:** they live in `connectors/<name>/` and implement the contract in `backend/app/connectors/base.py`; the core never imports a specific plugin. **Every connector comes with its emulation in the source simulator** (`simulator/`, see `docs/SIMULATOR.md`).
- **Concurrency:** state-changing writes use atomic conditional updates or optimistic locking (`version`); never read-modify-write without a guard.
- **Secrets:** encrypted at rest, write-only in the API, never logged.
- **Logging:** structured logger only (no `print`); event names only from `backend/app/core/events.py`, kept identical to `docs/LOGGING.md`; context bound at the edge of a request or job; allow-listed fields, never payloads or secrets. Every state change has its audit record in the same transaction.
- **Reliability:** follow `docs/RELIABILITY.md`: idempotent ingestion, cursor committed with the data, outbound sync only through the outbox, no silent failure (every failure ends in a log line, a run/error record and, when people must act, a platform event).
- **UI:** professional and dense; one inline-SVG icon family (24 px grid, 1.75 stroke, `currentColor`); no emoji, no decorative elements; severity colours used only for severity.
- **Releases:** the owner tests and tags versions (first: `0.1.0`). Each release note includes the full upgrade command block for the server and a post-upgrade check. Load test before every release.

## Layout

```
backend/      FastAPI API, domain, services, workers, scheduler
connectors/   Connector plugins (sentinel/, secops/, splunk/)
plugins/      Integration plugins shared with Mentis (ticketing, EDR, identity): the same packages in both repositories
simulator/    Source simulator: vendor API emulations and scenarios (development and demos only)
frontend/     React app
assets/       Logo and brand assets
docs/         DESIGN.md, LOGGING.md, RELIABILITY.md, release notes, manuals
```
