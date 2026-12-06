"""Who is acting and from where: passed to services so audit records and logs carry it."""

import uuid
from dataclasses import dataclass, field

from app.core.permissions import Perm, has, is_platform_role, is_tenant_wide


@dataclass(frozen=True)
class Actor:
    user_id: uuid.UUID | None
    tenant_id: uuid.UUID | None
    role: str | None
    label: str | None  # e-mail, snapshot for the audit log
    all_organizations: bool = False
    organization_ids: frozenset[uuid.UUID] = field(default_factory=frozenset)
    ip: str | None = None
    user_agent: str | None = None
    session_ref: str | None = None  # first characters of the session token hash
    request_id: str | None = None
    actor_type: str = "user"
    name: str | None = None  # display name, shown as the author of journal entries and analyses

    def can(self, perm: Perm) -> bool:
        return self.role is not None and has(self.role, perm)

    @property
    def is_platform(self) -> bool:
        return self.role is not None and is_platform_role(self.role)

    def organization_scope(self) -> frozenset[uuid.UUID] | None:
        """Organizations this actor may see, or None for every organization of its tenant."""
        if self.role is None:
            return frozenset()
        if self.is_platform or is_tenant_wide(self.role) or self.all_organizations:
            return None
        return self.organization_ids


def system_actor(request_id: str | None = None) -> Actor:
    return Actor(user_id=None, tenant_id=None, role=None, label="system", actor_type="system", request_id=request_id)


def anonymous(ip: str | None, user_agent: str | None, request_id: str | None) -> Actor:
    """Before authentication (sign-in, invitation, reset)."""
    return Actor(user_id=None, tenant_id=None, role=None, label=None, ip=ip, user_agent=user_agent,
                 request_id=request_id)
