"""Request and response models."""

import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.core.errors import Invalid
from app.models import Alarm
from app.services import list_order

Language = Literal["en", "it"]
HourFormat = Literal["24h", "12h"]
Theme = Literal["dark", "grey", "light"]
# Deliberately permissive: SOCs use internal domains (.local, .corp, .test) that strict validators refuse.
EmailStr = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth ---------------------------------------------------------------------

class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MfaIn(BaseModel):
    challenge: str = Field(min_length=10, max_length=600)
    code: str = Field(min_length=6, max_length=8)


class LoginOut(BaseModel):
    step: Literal["mfa", "done"]
    challenge: str | None = None
    enroll: bool = False
    otpauth_uri: str | None = None
    secret: str | None = None
    qr_svg: str | None = None


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class TokenPasswordIn(TokenIn):
    password: str = Field(min_length=1, max_length=256)


class InvitationAcceptIn(TokenPasswordIn):
    # Chosen on the first access; None keeps the tenant default.
    language: Language | None = None


class InvitationInfoOut(BaseModel):
    email: str
    display_name: str


class BulkAction(BaseModel):
    """What to do with a selection of alarms or of cases."""
    action: Literal["investigate", "assign", "close"]
    user_id: uuid.UUID | None = None            # assign
    outcome: str | None = None                  # close
    note: str | None = Field(None, max_length=20_000)  # close

    @model_validator(mode="after")
    def _complete(self):
        self.note = (self.note or "").strip()
        if self.action == "assign" and self.user_id is None:
            raise Invalid("user_required", "Choose an analyst to assign to.")
        if self.action == "close" and not (self.outcome and self.note):
            raise Invalid("outcome_and_note_required", "An outcome and a note are required.")
        return self


class BulkActOut(BaseModel):
    done: int
    skipped: dict[str, str]  # id -> error code


class NotAnalysedOut(BaseModel):
    """Alarms about to be closed that no investigation has been about."""
    refs: list[str]

    @classmethod
    def of(cls, alarms: Iterable[Alarm]) -> "NotAnalysedOut":
        return cls(refs=[a.external_ref or a.title for a in alarms])


class AlarmQueueState(BaseModel):
    """The alarm queue as the user left it: view, sort and filters (not the search text, nor a related-alarms list)."""

    model_config = ConfigDict(extra="forbid")
    view: Literal["awaiting", "needs_analyst", "failed", "running", "open", "unassigned", "mine", "stalled",
                  "waiting_organization", "escalated", "closed_recent", "all"] = "open"
    sort: str = list_order.DEFAULT  # a column of the queue, "-" before it when descending
    severity: list[Literal["critical", "high", "medium", "low"]] = Field(default_factory=list, max_length=4)
    organization_id: uuid.UUID | None = None
    connector_id: uuid.UUID | None = None
    pool: uuid.UUID | None = None  # a personal organization pool, when one is the active filter
    # The time range when relative ("rel:24h", "today"...); a range of fixed dates is not kept (at the next sign-in it
    # would hide every new alarm).
    time: str | None = Field(default=None, pattern=r"^(rel:\d{1,4}[mhd]|today|yesterday|week)$")

    @field_validator("sort")
    @classmethod
    def _sort(cls, value: str) -> str:
        value = list_order.FORMER.get(value, value)
        if value.removeprefix("-") not in list_order.ALARM_COLUMNS:
            raise ValueError("unknown sort column")
        return value


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    permissions: list[str]
    tenant_id: uuid.UUID | None
    tenant_name: str | None
    # The user's choice, else the tenant default; None: the browser's language applies.
    language: str | None
    # The user's choice, else the tenant default ("dark" for Super Admins).
    theme: Theme
    # How dates and times are shown: a time zone name, or "auto" for the browser's.
    time_zone: str
    hour_format: HourFormat
    all_organizations: bool
    organization_ids: list[uuid.UUID]
    mfa_enabled: bool
    mfa_required: bool
    # The alarm queue as the user last left it; None: the Open view.
    alarm_queue_state: AlarmQueueState | None = None


# --- Account ------------------------------------------------------------------

class AccountUpdateIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    language: Language | None = None
    theme: Theme | None = None
    time_zone: str | None = Field(default=None, max_length=64)
    hour_format: HourFormat | None = None

    @field_validator("time_zone")
    @classmethod
    def known_time_zone(cls, v: str | None) -> str | None:
        if v is not None and v != "auto" and v not in available_timezones():
            raise ValueError("unknown time zone")
        return v


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class SessionOut(Out):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip: str | None
    user_agent: str | None
    current: bool = False


# --- Tenants ------------------------------------------------------------------

class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(min_length=3, max_length=40)
    default_language: Language = "en"
    admin_email: EmailStr
    admin_name: str = Field(min_length=1, max_length=120)


class TenantUpdateIn(BaseModel):
    version: int
    name: str | None = Field(default=None, min_length=2, max_length=120)
    default_language: Language | None = None
    default_theme: Theme | None = None
    status: Literal["active", "suspended"] | None = None


class TenantSettingsOut(BaseModel):
    """Settings of the caller's own tenant, editable by its Tenant Admins."""

    name: str
    default_language: Language
    default_theme: Theme
    stalled_warn_hours: int
    stalled_release_hours: int
    version: int


class TenantSettingsIn(BaseModel):
    version: int
    default_language: Language | None = None
    default_theme: Theme | None = None
    stalled_warn_hours: int | None = Field(None, ge=0, le=720)       # 0 = stalled view off
    stalled_release_hours: int | None = Field(None, ge=0, le=720)    # 0 = never auto-release


class TenantOut(Out):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    default_language: str
    default_theme: str = "dark"
    simulated: bool = False
    version: int
    created_at: datetime
    users: int = 0
    organizations: int = 0


class LinkOut(BaseModel):
    url: str
    expires_at: datetime


class TenantCreatedOut(BaseModel):
    tenant: TenantOut
    admin_invitation: LinkOut


# --- Organizations ----------------------------------------------------------------

class OrganizationIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=24)
    description: str | None = Field(default=None, max_length=2000)


class OrganizationUpdateIn(BaseModel):
    version: int
    name: str | None = Field(default=None, min_length=1, max_length=120)
    code: str | None = Field(default=None, min_length=1, max_length=24)
    description: str | None = Field(default=None, max_length=2000)
    active: bool | None = None


class OrganizationOut(Out):
    id: uuid.UUID
    name: str
    code: str
    description: str | None
    active: bool
    version: int
    created_at: datetime


# --- Users --------------------------------------------------------------------

TenantRole = Literal["tenant_admin", "soc_lead", "analyst", "viewer"]


class UserInviteIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    role: TenantRole
    all_organizations: bool = False
    organization_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    language: Language | None = None


class AdminInviteIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)


class AdminStatusIn(BaseModel):
    version: int
    status: Literal["active", "disabled"]


class UserUpdateIn(BaseModel):
    version: int
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: TenantRole | None = None
    all_organizations: bool | None = None
    organization_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    language: Language | None = None
    mfa_required: bool | None = None
    status: Literal["active", "disabled"] | None = None


class UserOut(Out):
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    status: str
    language: str | None
    all_organizations: bool
    organization_ids: list[uuid.UUID] = Field(default_factory=list)
    mfa_required: bool
    mfa_enabled: bool
    locked: bool
    last_login_at: datetime | None
    created_at: datetime
    version: int


class UserInvitedOut(BaseModel):
    user: UserOut
    invitation: LinkOut


# --- Audit --------------------------------------------------------------------

class AuditOut(Out):
    id: int
    ts: datetime
    tenant_id: uuid.UUID | None
    actor_type: str
    actor_id: uuid.UUID | None
    actor_label: str | None
    actor_ip: str | None
    action: str
    target_type: str | None
    target_id: str | None
    target_label: str | None
    outcome: str
    changes: dict | None
    request_id: str | None


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_before_id: int | None


class ClientErrorIn(BaseModel):
    route: str = Field(max_length=300)
    message: str = Field(max_length=1000)
    kind: str = Field(max_length=60)
    request_id: str | None = Field(default=None, max_length=64)
    build: str | None = Field(default=None, max_length=40)


# --- Alarms -------------------------------------------------------------------

Severity = Literal["critical", "high", "medium", "low"]
AlarmState = Literal["new", "in_series", "acknowledged", "waiting_organization", "escalated", "closed"]
Outcome = Literal["true_positive_malicious", "true_positive_authorized", "benign", "false_positive", "duplicate"]


class Ref(BaseModel):
    id: uuid.UUID
    name: str


class OrganizationRef(Ref):
    code: str


class ConnectorRef(Ref):
    type: str


class InvestigationSummary(BaseModel):
    """The alarm's latest investigation, for the queue (with AI use)."""
    status: str  # queued | running | succeeded | failed
    review_state: str | None  # awaiting | needs_analyst | approved | rejected
    error_code: str | None
    outcome: str | None
    confidence: float | None
    open_questions: int


class CaseRef(BaseModel):
    id: uuid.UUID
    ref: str


class AlarmRef(BaseModel):
    id: uuid.UUID
    ref: str | None


class AlarmListItem(BaseModel):
    id: uuid.UUID
    severity: Severity
    title: str
    state: AlarmState
    outcome: Outcome | None
    organization: OrganizationRef
    connector: ConnectorRef
    external_ref: str | None
    owner: Ref | None
    created_at: datetime
    source_created_at: datetime | None
    version: int
    investigation: InvestigationSummary | None = None
    case: CaseRef | None = None
    duplicate: AlarmRef | None = None  # the alarm this one repeats (the original of its series)
    occurrences: int = 0  # the alarms that repeat this one (its series)
    last_occurrence_at: datetime | None = None
    follows: CaseRef | None = None  # in no case: the closed, old or full one it is related to (detail only)
    case_role: str | None = None  # the alarm's role in its case's chain (detail only)
    stalled_hours: int | None = None  # hours the owner has left it untouched, when past the tenant's threshold


class AlarmPage(BaseModel):
    items: list[AlarmListItem]
    next_cursor: str | None
    total: int | None  # with the first page only


class EntityOut(BaseModel):
    type: str
    value: str
    details: dict | None


class AlarmOut(AlarmListItem):
    description: str | None
    source_type: str
    source_severity: str | None
    source_status: str | None
    rule_name: str | None
    external_url: str | None
    mitre_tactics: list[str]
    mitre_techniques: list[str]
    products: list[str]
    duplicate_of: uuid.UUID | None
    acknowledged_at: datetime | None
    closed_at: datetime | None
    first_event_at: datetime | None
    last_event_at: datetime | None
    source_updated_at: datetime
    entities: list[EntityOut]
    series: list["OccurrenceOut"] = []  # the occurrences that repeat this alarm, oldest first


class OccurrenceOut(BaseModel):
    id: uuid.UUID
    ref: str | None
    external_url: str | None
    state: AlarmState
    created_at: datetime


class VersionIn(BaseModel):
    version: int


class AssignIn(VersionIn):
    user_id: uuid.UUID


class StateIn(VersionIn):
    state: Literal["acknowledged", "waiting_organization", "escalated"]
    note: str | None = Field(default=None, max_length=20000)


class CloseIn(VersionIn):
    outcome: Outcome
    note: str = Field(min_length=1, max_length=20000)
    duplicate_of: uuid.UUID | None = None


class ReopenIn(VersionIn):
    note: str = Field(min_length=1, max_length=20000)


class JournalIn(BaseModel):
    type: Literal["note", "action", "organization_communication"]
    body: str = Field(min_length=1, max_length=20000)
    organization_visible: bool = False


class JournalOut(Out):
    id: uuid.UUID
    type: str
    body: str
    author_id: uuid.UUID | None
    author_label: str
    organization_visible: bool
    details: dict | None
    created_at: datetime


class CaseJournalOut(JournalOut):
    """An entry of the timeline of a case: with the alarm it is about."""

    alarm_id: uuid.UUID
    alarm_ref: str | None = None


class RelatedAlarmOut(BaseModel):
    id: uuid.UUID
    external_ref: str | None
    title: str
    severity: str
    state: str
    outcome: str | None
    created_at: datetime
    shared: list[str]  # entity types the two alarms have in common


class RelatedOut(BaseModel):
    total: int
    days: int
    items: list[RelatedAlarmOut]


class AssigneeOut(BaseModel):
    id: uuid.UUID
    display_name: str
    role: str


# --- Connectors ---------------------------------------------------------------

class ConnectorFieldOut(BaseModel):
    name: str
    kind: str
    required: bool
    options: list[str]
    default: str | int | bool | None
    max_length: int


class ConnectorTypeOut(BaseModel):
    type: str
    category: str
    fields: list[ConnectorFieldOut]
    source_severities: list[str]
    default_severity_map: dict[str, str]


class ConnectorIn(BaseModel):
    type: str = Field(min_length=1, max_length=40)
    organization_id: uuid.UUID
    name: str = Field(min_length=1, max_length=60)
    settings: dict[str, str | int | bool | None] = Field(default_factory=dict)
    poll_interval_s: int = Field(default=60, ge=15, le=86400)
    min_severity: Severity = "low"
    severity_map: dict[str, Severity] | None = None
    import_closed: bool = False
    initial_lookback_hours: int = Field(default=24, ge=0, le=720)
    enabled: bool = True


class ConnectorUpdateIn(BaseModel):
    version: int
    organization_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=60)
    settings: dict[str, str | int | bool | None] | None = None
    poll_interval_s: int | None = Field(default=None, ge=15, le=86400)
    min_severity: Severity | None = None
    severity_map: dict[str, Severity] | None = None
    import_closed: bool | None = None
    initial_lookback_hours: int | None = Field(default=None, ge=0, le=720)
    enabled: bool | None = None


class ConnectorHealthOut(BaseModel):
    health: str
    last_run_at: datetime | None
    last_success_at: datetime | None
    consecutive_failures: int
    circuit_open_until: datetime | None
    last_error_code: str | None
    last_error_message: str | None
    last_ingestion_lag_ms: int | None


class ConnectorOut(BaseModel):
    id: uuid.UUID
    type: str
    name: str
    organization: Ref
    enabled: bool
    simulated: bool = False
    settings: dict
    secrets_set: list[str]
    secret_hints: dict[str, str] = {}
    poll_interval_s: int
    min_severity: str
    severity_map: dict[str, str]
    import_closed: bool
    initial_lookback_hours: int
    version: int
    created_at: datetime
    state: ConnectorHealthOut | None
    alarms_24h: int = 0


class RunOut(Out):
    id: uuid.UUID
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    fetched: int
    created: int
    updated: int
    unchanged: int
    filtered: int
    quarantined: int
    http_calls: int
    rate_limited: int
    retries: int
    ingestion_lag_ms: int | None
    error_code: str | None
    error_message: str | None


class RunErrorOut(Out):
    id: int
    run_id: uuid.UUID
    ts: datetime
    operation: str
    endpoint: str | None
    http_status: int | None
    vendor_code: str | None
    error_code: str
    attempt: int
    will_retry: bool
    message: str | None


class QuarantineOut(Out):
    id: int
    run_id: uuid.UUID | None
    ts: datetime
    external_id: str | None
    error: str
    occurrences: int
    last_seen_at: datetime


class ComponentOut(Out):
    name: str
    status: str
    detail: str | None = None


class InstanceOut(Out):
    service: str
    instance: str
    version: str
    seen_at: datetime
    leader: bool | None = None
    running: int | None = None
    concurrency: int | None = None


class TenantHealthOut(Out):
    id: uuid.UUID
    name: str
    simulated: bool
    sources: int
    healthy: int
    degraded: int
    failing: int
    alarms_24h: int


class JobsOut(Out):
    queued: int | None
    pending: int | None


class StackComponentOut(Out):
    name: Literal["api", "worker", "scheduler", "database", "redis", "queue"]
    status: Literal["ok", "failing"]
    detail: str | None = None
    count: int | None = None  # instances (worker, scheduler)
    queued: int | None = None  # job queue: waiting, then delivered and not yet done
    pending: int | None = None


class StackServiceOut(Out):
    key: str
    kind: Literal["llm", "mentis"]
    uses: list[str]
    label: str
    status: Literal["ok", "errors", "failing", "idle", "unconfigured", "off"]
    last_ok_at: datetime | None
    last_error_at: datetime | None
    last_error_code: str | None
    requests_24h: int
    errors_24h: int
    p95_ms: int | None
    tokens_today: int


class StackTokensOut(Out):
    today: int
    limit: int | None


class StackIntegrationOut(Out):
    id: uuid.UUID
    name: str
    organization: Ref
    plugin_label: str
    status: Literal["ok", "errors", "failing", "idle", "unconfigured"]
    last_action_at: datetime | None
    sent_24h: int
    failed_24h: int
    last_error_code: str | None


class StackActivityOut(Out):
    name: Literal["analyses", "grouping", "source_updates", "playbooks", "quarantine"]
    status: Literal["ok", "degraded", "failing"]
    waiting: int
    running: int | None
    failed_24h: int
    last_at: datetime | None
    oldest_at: datetime | None


class TenantStatusOut(Out):
    generated_at: datetime
    overall: Literal["ok", "degraded", "failing"]
    platform: list[StackComponentOut]
    ai: list[StackServiceOut]
    tokens: StackTokensOut
    integrations: list[StackIntegrationOut]
    pipeline: list[StackActivityOut]


class PlatformStatusOut(Out):
    generated_at: datetime
    components: list[ComponentOut]
    instances: list[InstanceOut]
    jobs: JobsOut
    tenants: list[TenantHealthOut]
