"""Permissions and roles: the only place where roles are defined.

Code checks permissions (`require(user, Perm.USER_MANAGE)`), never role names. A role is a named
set of permissions; moving a permission between roles never touches an endpoint.
"""

from enum import StrEnum


class Perm(StrEnum):
    # Platform
    PLATFORM_MANAGE = "platform.manage"        # tenants, platform settings, super admins
    PLATFORM_AUDIT_READ = "platform.audit.read"
    # Tenant administration
    ORGANIZATION_READ = "organization.read"
    ORGANIZATION_MANAGE = "organization.manage"
    USER_READ = "user.read"
    USER_MANAGE = "user.manage"
    SETTINGS_MANAGE = "settings.manage"
    AUDIT_READ = "audit.read"
    CONNECTOR_READ = "connector.read"
    CONNECTOR_MANAGE = "connector.manage"
    # Operations
    ALARM_READ = "alarm.read"
    ALARM_HANDLE = "alarm.handle"              # take ownership, journal, analysis, state changes on own alarms
    ALARM_ASSIGN_ANY = "alarm.assign_any"
    ALARM_CLOSE = "alarm.close"
    ALARM_REOPEN = "alarm.reopen"
    INCIDENT_MANAGE = "incident.manage"
    REPORT_READ = "report.read"
    AI_USE = "ai.use"
    PLAYBOOK_RUN = "playbook.run"              # start a SOAR playbook of the organization on an alarm (approved action)


class Role(StrEnum):
    SUPER_ADMIN = "super_admin"
    TENANT_ADMIN = "tenant_admin"
    SOC_LEAD = "soc_lead"
    ANALYST = "analyst"
    VIEWER = "viewer"


_OPERATIONS_FULL = {
    Perm.ALARM_READ, Perm.ALARM_HANDLE, Perm.ALARM_ASSIGN_ANY, Perm.ALARM_CLOSE, Perm.ALARM_REOPEN,
    Perm.INCIDENT_MANAGE, Perm.REPORT_READ, Perm.AI_USE, Perm.PLAYBOOK_RUN,
}

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    # Platform operator: no alarm handling.
    Role.SUPER_ADMIN: frozenset({Perm.PLATFORM_MANAGE, Perm.PLATFORM_AUDIT_READ}),
    Role.TENANT_ADMIN: frozenset({
        Perm.ORGANIZATION_READ, Perm.ORGANIZATION_MANAGE, Perm.USER_READ, Perm.USER_MANAGE, Perm.SETTINGS_MANAGE,
        Perm.AUDIT_READ, Perm.CONNECTOR_READ, Perm.CONNECTOR_MANAGE, *_OPERATIONS_FULL,
    }),
    Role.SOC_LEAD: frozenset({Perm.ORGANIZATION_READ, Perm.USER_READ, Perm.CONNECTOR_READ, *_OPERATIONS_FULL}),
    Role.ANALYST: frozenset({
        Perm.ORGANIZATION_READ, Perm.CONNECTOR_READ, Perm.ALARM_READ, Perm.ALARM_HANDLE, Perm.ALARM_CLOSE,
        Perm.AI_USE, Perm.PLAYBOOK_RUN,
    }),
    Role.VIEWER: frozenset({Perm.ORGANIZATION_READ, Perm.ALARM_READ, Perm.REPORT_READ}),
}

# Roles whose organization scope is always the whole tenant.
TENANT_WIDE_ROLES = frozenset({Role.TENANT_ADMIN, Role.SOC_LEAD})

# Roles a tenant user manager may grant (super admins are created on the platform side only).
TENANT_ROLES = (Role.TENANT_ADMIN, Role.SOC_LEAD, Role.ANALYST, Role.VIEWER)


def permissions_of(role: str) -> frozenset[Perm]:
    return ROLE_PERMISSIONS.get(Role(role), frozenset())


def has(role: str, perm: Perm) -> bool:
    return perm in permissions_of(role)


def is_platform_role(role: str) -> bool:
    return Perm.PLATFORM_MANAGE in permissions_of(role)


def is_tenant_wide(role: str) -> bool:
    return Role(role) in TENANT_WIDE_ROLES
