"""Request and response bodies."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .admin import Role
from .config import Value
from .passwords import MAX_LENGTH, MIN_LENGTH
from .permissions import Level

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?$")]
Email = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[^@\s]+@[^@\s]+$", max_length=254)]
NewPassword = Annotated[str, StringConstraints(min_length=MIN_LENGTH, max_length=MAX_LENGTH)]


class Body(BaseModel):
    # Unknown fields are refused, so a caller can't believe an ignored `org_id` took effect.
    model_config = ConfigDict(extra="forbid")


class SignIn(Body):
    email: Annotated[str, StringConstraints(max_length=254)]
    password: Annotated[str, StringConstraints(max_length=MAX_LENGTH)]


class Refresh(Body):
    refresh_token: Annotated[str, StringConstraints(max_length=200)]


class NewOrganisation(Body):
    slug: Slug
    name: Name
    admin_email: Email
    admin_name: Name
    admin_password: NewPassword


class OrganisationChange(Body):
    name: Name | None = None
    local_models_only: bool | None = None
    share_aggregates: bool | None = None


class NewMember(Body):
    email: Email
    name: Name
    password: NewPassword


class MemberChange(Body):
    name: Name


class RoleBody(Body):
    user_id: UUID
    role: Role
    domain_id: UUID | None = None


class NewGroup(Body):
    name: Name


class NewGrant(Body):
    admin_email: Email
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    hours: Annotated[int, Field(ge=1, le=168)]


class NewDomain(Body):
    slug: Slug
    name: Name


class PasswordChange(Body):
    current_password: Annotated[str, StringConstraints(max_length=MAX_LENGTH)]
    new_password: NewPassword


class ConfigChange(Body):
    value: Any


class Health(BaseModel):
    status: Literal["ok"]


class Created(BaseModel):
    id: UUID


class Organisation(BaseModel):
    org_id: UUID
    slug: str
    name: str
    local_models_only: bool
    share_aggregates: bool
    created_at: datetime


class OrganisationHealth(BaseModel):
    org_id: UUID
    slug: str
    name: str
    members: int
    domains: int
    documents: int
    bytes: int
    questions_30d: int
    failed_30d: int
    cost_nano_30d: int
    last_question_at: datetime | None  # None: no question in the last 30 days


class Domain(BaseModel):
    domain_id: UUID
    slug: str
    name: str
    created_at: datetime


class MeUser(BaseModel):
    user_id: UUID
    name: str
    email: str
    platform_admin: bool


class MeDomain(BaseModel):
    domain_id: UUID
    slug: str
    name: str
    roles: list[str]
    actions: dict[str, Level]


class Me(BaseModel):
    user: MeUser
    organisation: Organisation | None
    roles: list[str]
    actions: dict[str, Level]  # organisation-wide
    domains: list[MeDomain]


class Member(BaseModel):
    user_id: UUID
    email: str
    name: str
    active: bool
    created_at: datetime


class Assignment(BaseModel):
    user_id: UUID
    role: Role
    domain_id: UUID | None


class Group(BaseModel):
    group_id: UUID
    name: str
    members: list[UUID]


class Grant(BaseModel):
    grant_id: UUID
    admin_id: UUID
    admin_name: str | None
    granted_by: UUID
    reason: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    active: bool


class AuditEntry(BaseModel):
    entry_id: UUID
    at: datetime
    actor_id: UUID | None
    action: str
    object_kind: str
    object_id: str
    detail: dict[str, Any]
    grant_id: UUID | None


class Tokens(BaseModel):
    access_token: str
    gateway_token: str | None
    refresh_token: str
    expires_in: int


class ConfigLayer(BaseModel):
    level: Literal["platform", "organisation", "domain"]
    value: Value
    stored: bool
    set_by: UUID | None
    set_at: datetime | None


class ConfigValue(BaseModel):
    key: str
    value: Value
    origin: Literal["platform", "organisation", "domain"] | None
    overrides: list[ConfigLayer]
