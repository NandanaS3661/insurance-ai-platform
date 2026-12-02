"""Request/response models for the Identity and User Service (SDD §2.8)."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.models import User

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+[1-9][0-9]{7,14}$")


def _email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not _EMAIL_RE.match(value):
        raise ValueError("must be a valid email address")
    return value


def _phone(value: str | None) -> str | None:
    if value is not None and not _PHONE_RE.match(value):
        raise ValueError("must be in international format, e.g. +919800000010")
    return value


def _past_date(value: date | None) -> date | None:
    if value is not None and value >= date.today():
        raise ValueError("must be in the past")
    return value


def _country(value: str | None) -> str | None:
    if value is not None and not re.fullmatch(r"[A-Z]{2}", value):
        raise ValueError("must be a 2-letter ISO country code")
    return value


Email = Annotated[str, AfterValidator(_email)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Phone = Annotated[str | None, AfterValidator(_phone)]
Password = Annotated[str, StringConstraints(min_length=1, max_length=256)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]
Line200 = Annotated[str | None, StringConstraints(max_length=200)]
Line100 = Annotated[str | None, StringConstraints(max_length=100)]

Role = Literal["CLIENT", "AGENT", "ADMIN"]
Status = Literal["ACTIVE", "LOCKED", "DISABLED"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- requests --------------------------------------------------------------------------------
class RegisterRequest(StrictModel):
    email: Email
    password: Password
    full_name: FullName
    phone: Phone = None


class LoginRequest(StrictModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=254)]
    password: Password


class ChangePasswordRequest(StrictModel):
    current_password: Password
    new_password: Password


class ServiceTokenRequest(StrictModel):
    client_id: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    client_secret: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    scopes: list[Annotated[str, StringConstraints(min_length=1, max_length=100)]] = Field(min_length=1, max_length=20)


class ProfileFields(StrictModel):
    """Editable profile fields (ID-11, ID-23); all optional for PATCH semantics."""

    full_name: FullName | None = None
    phone: Phone = None
    date_of_birth: Annotated[date | None, AfterValidator(_past_date)] = None
    address_line1: Line200 = None
    address_line2: Line200 = None
    city: Line100 = None
    state: Line100 = None
    postal_code: Annotated[str | None, StringConstraints(max_length=20)] = None
    country_code: Annotated[str | None, AfterValidator(_country)] = None


class ProfilePatch(ProfileFields):
    version: int = Field(ge=1)


class CreateUserRequest(StrictModel):
    email: Email
    role: Role
    full_name: FullName
    phone: Phone = None


class StatusChangeRequest(StrictModel):
    status: Literal["ACTIVE", "DISABLED"]
    reason: Reason
    version: int = Field(ge=1)


class BatchRequest(StrictModel):
    ids: list[UUID] = Field(min_length=1, max_length=100)


# ---- responses -------------------------------------------------------------------------------
class SessionUser(BaseModel):
    id: UUID
    role: Role
    full_name: str
    must_change_password: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105 - token type label, not a secret
    expires_in: int
    user: SessionUser


class ProfileOut(BaseModel):
    phone: str | None
    date_of_birth: date | None
    address_line1: str | None
    address_line2: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    country_code: str | None


class UserSummary(BaseModel):
    id: UUID
    email: str
    role: Role
    status: Status
    full_name: str
    must_change_password: bool
    created_at: datetime


class UserDetail(UserSummary):
    profile: ProfileOut
    last_login_at: datetime | None
    version: int
    updated_at: datetime
    deleted: bool


def user_summary(u: User) -> UserSummary:
    return UserSummary(
        id=u.id,
        email=u.email,
        role=u.role,
        status=u.status,
        full_name=u.profile.full_name,
        must_change_password=u.must_change_password,
        created_at=u.created_at,
    )


def user_detail(u: User) -> UserDetail:
    p = u.profile
    return UserDetail(
        **user_summary(u).model_dump(),
        profile=ProfileOut(
            phone=p.phone,
            date_of_birth=p.date_of_birth,
            address_line1=p.address_line1,
            address_line2=p.address_line2,
            city=p.city,
            state=p.state,
            postal_code=p.postal_code,
            country_code=p.country_code,
        ),
        last_login_at=u.last_login_at,
        version=u.version,
        updated_at=u.updated_at,
        deleted=u.deleted_at is not None,
    )


def session_user(u: User) -> SessionUser:
    return SessionUser(
        id=u.id,
        role=u.role,
        full_name=u.profile.full_name,
        must_change_password=u.must_change_password,
    )
