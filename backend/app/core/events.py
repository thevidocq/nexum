"""The event catalogue: every event name the application may log or audit.

Single source of truth, kept identical to the *Event reference* table in docs/LOGGING.md
(tests/test_event_catalogue.py checks both directions). Code never logs an event name that is
not here: `app.core.logging.emit` refuses unknown names.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    name: str
    level: str  # debug, info, warning, error, critical
    audit: bool  # recorded in the audit log as well
    description: str


_DEFS: list[tuple[str, str, bool, str]] = [
    # Authentication and access
    ("auth.login.succeeded", "info", True, "Password and second factor accepted, session created"),
    ("auth.login.failed", "warning", True, "Wrong password or code"),
    ("auth.login.locked", "warning", True, "Account locked after repeated failures"),
    ("auth.mfa.enrolled", "info", True, "TOTP activated"),
    ("auth.mfa.reset", "info", True, "Admin reset a user's second factor"),
    ("auth.session.revoked", "info", True, "Session ended by user, admin or password change"),
    ("auth.password.changed", "info", True, "Password changed"),
    ("auth.password.reset_requested", "info", True, "Password reset link created"),
    ("auth.invitation.accepted", "info", True, "Invitation accepted and password set"),
    ("access.denied", "warning", True, "Permission check failed"),
    # Administration
    ("tenant.created", "info", True, "Tenant created"),
    ("tenant.updated", "info", True, "Tenant updated"),
    ("tenant.suspended", "info", True, "Tenant suspended"),
    ("organization.created", "info", True, "Organization created"),
    ("organization.updated", "info", True, "Organization updated"),
    ("data.purged", "warning", True, "All the alarms, or the cases, of a tenant or of some organizations deleted by an admin"),
    ("organization.deleted", "info", True, "Organization deleted"),
    ("user.invited", "info", True, "User invited"),
    ("user.updated", "info", True, "User updated"),
    ("user.disabled", "info", True, "User disabled"),
    ("user.deleted", "info", True, "User deleted"),
    ("user.role.changed", "info", True, "User role changed"),
    ("user.scope.changed", "info", True, "User organization scope changed"),
    ("settings.changed", "info", True, "Tenant or platform setting changed"),
    # Connectors and sync
    ("connector.created", "info", True, "Connector created"),
    ("connector.updated", "info", True, "Connector updated"),
    ("connector.deleted", "info", True, "Connector deleted"),
    ("connector.enabled", "info", True, "Connector enabled"),
    ("connector.disabled", "info", True, "Connector disabled"),
    ("connector.test.succeeded", "info", True, "Connector test succeeded"),
    ("connector.test.failed", "warning", True, "Connector test failed"),
    ("connector.run.started", "debug", False, "Connector run started"),
    ("connector.run.completed", "info", False, "Connector run completed"),
    ("connector.run.failed", "error", False, "Connector run failed"),
    ("connector.fetch.rate_limited", "warning", False, "Source answered with a rate limit"),
    ("connector.fetch.retry", "warning", False, "Source call retried"),
    ("connector.record.quarantined", "warning", False, "Malformed source record kept for inspection"),
    ("connector.circuit.opened", "warning", False, "Circuit breaker opened"),
    ("connector.circuit.closed", "info", False, "Circuit breaker closed"),
    ("connector.state.changed", "warning", False, "Connector health state got worse (degraded or failing)"),
    ("connector.state.recovered", "info", False, "Connector health state is back to healthy"),
    ("simulator.cleared", "warning", True, "Simulated alarms and cases deleted, configuration kept, sources read again"),
    ("simulator.evaluation.removed", "info", True, "Organizations of the evaluations deleted with their data"),
    ("simulator.evaluation.started", "info", False, "Evaluation of the investigations started on alarms whose truth is known"),
    ("simulator.loaded", "info", True, "Simulated tenant created from a scenario and the scenario started"),
    ("simulator.reset", "warning", True, "Simulated tenants and all their data deleted, scenario stopped"),
    ("connector.reconciliation.mismatch", "warning", False, "Source and Nexum counts differ"),
    ("sync.job.failed", "warning", False, "Outbound sync attempt failed, will retry"),
    ("sync.job.dead_lettered", "error", False, "Outbound sync gave up after max attempts"),
    ("sync.job.retried", "info", True, "Dead-letter job retried by a user"),
    # Alarms, incidents, journal
    ("alarm.created", "info", False, "New alarm stored"),
    ("alarm.updated_from_source", "info", False, "Alarm updated from its source"),
    ("alarm.linked", "info", True, "Same detection from another source linked"),
    ("alarm.ownership.taken", "info", True, "Analyst took ownership"),
    ("alarm.ownership.released", "info", True, "Ownership released"),
    ("alarm.ownership.assigned", "info", True, "Alarm assigned to a user"),
    ("alarm.ownership.conflict", "info", False, "Another analyst took the alarm first"),
    ("alarm.version.conflict", "info", False, "Stale write rejected"),
    ("alarm.state.changed", "info", True, "Alarm state changed"),
    ("alarm.closed", "info", True, "Alarm closed with an outcome"),
    ("alarm.ownership.released_stalled", "info", True, "Stalled alarm released back to the queue"),
    ("alarm.reopened", "info", True, "Alarm reopened"),
    ("alarm.sla.breached", "warning", True, "SLA breached"),
    ("journal.entry.added", "info", True, "Journal entry added"),
    ("incident.created", "info", True, "Incident created"),
    ("incident.updated", "info", True, "Incident updated"),
    ("incident.closed", "info", True, "Incident closed"),
    ("incident.alarm_added", "info", True, "Alarm added to an incident"),
    ("ai.analysis.requested", "info", True, "AI analysis of an alarm requested"),
    ("ai.analysis.completed", "info", False, "AI analysis finished with a proposal"),
    ("ai.analysis.postponed", "info", False, "An automatic investigation waits for room within the usage limits"),
    ("ai.analysis.failed", "warning", False, "AI analysis ended without a proposal"),
    ("ai.run.interrupted", "warning", False, "AI run lost by its worker (stopped or restarted mid-run)"),
    ("ai.run.failed", "error", False, "An AI run ended on an unexpected internal error (stack logged)"),
    ("ai.language.failed", "error", False, "The language of a request could not be identified (the analyst's own is used)"),
    ("ai.run.result_discarded", "warning", False, "A run's result arrived after the run was ended as interrupted"),
    ("ai.verdict.checked", "info", False, "A proposed verdict was checked (rules and checker model): mode, status, issues"),
    ("ai.verdict.correction_failed", "warning", False, "The model failed while correcting a checked verdict: the verdict stands"),
    ("ai.verdict.check_unavailable", "warning", False, "The checker model could not check a verdict (the rules still did)"),
    ("ai.mentis.failed", "warning", False, "Mentis gave no answer to an investigation's question (code, reason, duration)"),
    ("ai.model.adapted", "info", False, "A model refuses a request setting: left out, or changed, from now on"),
    ("ai.model.retried", "warning", False, "A model turn failed (server or connection error, rate limit) and is asked again"),
    ("ai.reply.truncated", "warning", False, "A model's reply was cut at its length limit (what filled it: reasoning, answer)"),
    ("ai.context.shortened", "warning", False, "Oldest tool results shortened to fit the model's context window"),
    ("ai.context.exceeded", "warning", False, "AI run stopped: the conversation exceeds the model's context window"),
    ("ai.context.cut_by_server", "warning", False, "Run stopped: the model's server cuts the conversation (smaller context)"),
    ("ai.context.truncated", "warning", False, "The model read its whole context window: its server likely cut the conversation"),
    ("ai.settings.updated", "info", True, "AI analysis settings changed (platform, tenant or organization)"),
    ("guardrail.changed", "info", True, "A guardrail was changed or restored (platform, tenant or organization)"),
    ("guardrail.rule.created", "info", True, "A rule was added to an organization's guardrails"),
    ("guardrail.rule.updated", "info", True, "A rule of an organization was changed, turned on or off"),
    ("guardrail.rule.deleted", "info", True, "A rule of an organization was deleted"),
    ("guardrail.intervened", "info", False, "A guardrail stopped or flagged something on an alarm"),
    ("ai.prompt.saved", "info", True, "A new version of a prompt was saved and is in use (platform or tenant)"),
    ("ai.prompt.activated", "info", True, "An earlier version of a prompt, or the inherited text, was put back in use"),
    ("ai.provider.created", "info", True, "Language model provider added"),
    ("ai.provider.updated", "info", True, "Language model provider changed"),
    ("ai.provider.deleted", "info", True, "Language model provider removed"),
    # Investigation: queries on the organization's source
    ("source.query.run", "info", True, "A read-only query ran on an alarm's source"),
    ("source.query.held", "info", False, "A query outside the organization's limits waits for an analyst's approval"),
    ("source.query.refused", "warning", False, "A query was refused: the source cannot run it or it is not a plain read"),
    ("source.query.failed", "warning", False, "A query on the source failed"),
    ("investigation.verdict.approved", "info", True, "An analyst approved the proposed verdict and source update"),
    ("investigation.verdict.rejected", "info", True, "An analyst rejected the proposed verdict, with a reason"),
    ("investigation.query.dismissed", "info", True, "An analyst dismissed a query held for approval"),
    ("investigation.stopped", "info", True, "An analyst stopped an investigation in progress"),
    ("integration.created", "info", True, "An integration of an organization was added"),
    ("integration.updated", "info", True, "An integration of an organization was changed"),
    ("integration.deleted", "info", True, "An integration of an organization was deleted"),
    ("integration.tested", "info", True, "An integration's connection was tested"),
    ("integration.called", "info", False, "A read operation ran on an organization's integration"),
    ("integration.failing", "error", False, "An integration refuses its credentials"),
    ("alarm.duplicate.detected", "info", True, "A new alarm repeats an open one (same detection, same entity, 24 hours)"),
    ("alarm.duplicate.failed", "error", False, "Detecting duplicates among new alarms failed; the alarms were imported"),
    ("alarm.duplicate.closed", "info", True, "Duplicates were closed when the verdict of the alarm they repeat was approved"),
    ("alarm.duplicate.separated", "info", True, "An analyst separated an occurrence from its series: it is an alarm of its own"),
    ("case.created", "info", True,
     "A new case to verify: grouped at arrival, linked by an investigation, or created by an analyst"),
    ("case.alarm.added", "info", True, "An alarm joined a case (investigation or analyst)"),
    ("case.alarm.removed", "info", True, "An alarm left its case (taken out by an analyst or by the approved verdict)"),
    ("case.merged", "info", True, "An analyst merged two cases"),
    ("case.dissolved", "info", True, "A case not decided yet, left with one alarm, was dissolved"),
    ("case.analyses.started", "info", False, "The investigation of a case started those of its other alarms and waits for them"),
    ("case.analyses.failed", "error", False, "The investigations of a case's alarms failed to start; the case's goes on"),
    ("case.chain.failed", "error", False, "Turning an investigation's chain into a case failed; the verdict was stored"),
    ("case.verdict.propagated", "info", True, "An approved verdict's source update was queued for the other alarms of the case"),
    ("case.grouped", "info", False, "Alarms that share an entity were grouped at arrival into a new case to verify"),
    ("case.merge.proposed", "info", True, "An alarm matched two cases: merging them was proposed to the analyst"),
    ("case.merge.dismissed", "info", True, "An analyst dismissed a proposal to merge two cases"),
    ("case.alarms.aligned", "info", True, "The owner or the state of a case went to its open alarms"),
    ("case.confirmed", "info", True, "The approval of its verdict confirmed the case and its alarms"),
    ("case.grouping.failed", "error", False, "Grouping a new alarm at arrival failed; the alarm stays alone"),
    ("ai.auto_approval.failed", "error", False, "Approving a verdict by the approval policy failed; it waits for an analyst"),
    ("tuning.proposal.created", "info", True, "Nexum proposed a tuning of a detection rule after repeated false positives"),
    ("tuning.proposal.accepted", "info", True, "An analyst accepted a detection tuning proposal"),
    ("tuning.proposal.dismissed", "info", True, "An analyst dismissed a detection tuning proposal"),
    ("tuning.run.failed", "error", False, "The search for detection tuning proposals failed"),
    ("integration.action", "info", False, "An approved action ran on an organization's integration (SOAR playbook)"),
    ("playbook.run.requested", "info", True, "An analyst approved starting a SOAR playbook on an alarm"),
    ("playbook.run.started", "info", True, "A SOAR playbook was started on an alarm"),
    ("playbook.run.failed", "error", True, "A SOAR playbook did not start, or its start has no known outcome (dead letter)"),
    ("playbook.run.resent", "info", True, "An analyst asked again to start a playbook that failed"),
    ("platform.integrations.changed", "warning", True, "The Super Admin changed the enabled integration types"),
    ("source.schema.refreshed", "info", False, "The schema of a source was read"),
    ("source.schema.failed", "warning", False, "The schema of a source could not be read"),
    # Updates to the sources (outbox)
    ("source.update.queued", "info", False, "An approved update of a source incident was queued"),
    ("source.update.sent", "info", True, "An update was written to the source incident"),
    ("source.update.retry", "warning", False, "Writing an update to the source failed; it will be retried"),
    ("source.update.failed", "error", True, "An update could not be written to the source (dead letter)"),
    ("source.update.resent", "info", True, "An analyst sent a failed update again"),
    # Real time and UI
    ("ws.connected", "debug", False, "WebSocket connected"),
    ("ws.disconnected", "debug", False, "WebSocket disconnected"),
    ("ws.resync", "info", False, "Client caught up after reconnect"),
    ("ui.error.reported", "warning", False, "Frontend error report"),
    # HTTP
    ("http.request.completed", "info", False, "HTTP request served"),
    ("http.request.failed", "error", False, "Unhandled error while serving a request"),
    # Platform
    ("audit.chain.verified", "info", False, "Audit chain verified"),
    ("audit.chain.broken", "critical", False, "Audit chain verification failed"),
    ("retention.purge.completed", "info", False, "Retention purge completed"),
    ("scheduler.job.completed", "debug", False, "Scheduled job completed"),
    ("scheduler.job.failed", "error", False, "Scheduled job failed"),
    ("scheduler.leadership.acquired", "info", False, "This scheduler became the active one"),
    ("system.startup", "info", False, "Service started"),
    ("system.shutdown", "info", False, "Service stopped"),
    ("system.migration.applied", "info", False, "Database migrations applied"),
    ("system.dependency.unavailable", "critical", False, "Database or Redis unreachable"),
    ("system.ratelimit.degraded", "warning", False, "Rate limiter unavailable, requests allowed"),
]

EVENTS: dict[str, Event] = {name: Event(name, level, audit, desc) for name, level, audit, desc in _DEFS}

LEVELS = ("debug", "info", "warning", "error", "critical")
assert all(e.level in LEVELS for e in EVENTS.values())


def get(name: str) -> Event:
    try:
        return EVENTS[name]
    except KeyError:
        raise KeyError(f"Unknown event '{name}': add it to app/core/events.py and docs/LOGGING.md") from None
