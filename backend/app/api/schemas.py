"""Request and response models."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Language = Literal["en", "it"]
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


class TokenPasswordIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=1, max_length=256)


class InvitationInfoOut(BaseModel):
    email: str
    display_name: str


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
    all_customers: bool
    customer_ids: list[uuid.UUID]
    mfa_enabled: bool
    mfa_required: bool


# --- Account ------------------------------------------------------------------

class AccountUpdateIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    language: Language | None = None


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
    status: Literal["active", "suspended"] | None = None


class TenantOut(Out):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    default_language: str
    version: int
    created_at: datetime
    users: int = 0
    customers: int = 0


class LinkOut(BaseModel):
    url: str
    expires_at: datetime


class TenantCreatedOut(BaseModel):
    tenant: TenantOut
    admin_invitation: LinkOut


# --- Customers ----------------------------------------------------------------

class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=24)
    description: str | None = Field(default=None, max_length=2000)


class CustomerUpdateIn(BaseModel):
    version: int
    name: str | None = Field(default=None, min_length=1, max_length=120)
    code: str | None = Field(default=None, min_length=1, max_length=24)
    description: str | None = Field(default=None, max_length=2000)
    active: bool | None = None


class CustomerOut(Out):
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
    all_customers: bool = False
    customer_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    language: Language | None = None


class AdminInviteIn(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)


class UserUpdateIn(BaseModel):
    version: int
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: TenantRole | None = None
    all_customers: bool | None = None
    customer_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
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
    all_customers: bool
    customer_ids: list[uuid.UUID] = Field(default_factory=list)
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
