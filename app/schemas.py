import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class OperatorCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class OperatorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    status: str
    created_at: datetime


class PackageCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    price_kes: int = Field(ge=0)
    duration_seconds: int = Field(gt=0)
    speed_down_kbps: int | None = Field(default=None, gt=0)
    speed_up_kbps: int | None = Field(default=None, gt=0)
    is_pausable: bool = True


class PackageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    operator_id: uuid.UUID
    name: str
    price_kes: int
    duration_seconds: int
    speed_down_kbps: int | None
    speed_up_kbps: int | None
    is_pausable: bool
    active: bool

class CustomerCreate(BaseModel):
    # Kenyan numbers in international format, e.g. +254712345678
    phone_e164: str = Field(pattern=r"^\+254[17]\d{8}$")


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    phone_e164: str
    created_at: datetime


class GrantIn(BaseModel):
    seconds: int = Field(gt=0)
    source: str = "promo"
    package_id: uuid.UUID | None = None


class ConsumeIn(BaseModel):
    seconds: int = Field(gt=0)


class EntitlementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    source: str
    seconds_total: int
    seconds_remaining: int
    state: str
    expires_at: datetime
    paused_at: datetime | None
    pause_expires_at: datetime | None


class LedgerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    delta_seconds: int
    reason: str
    created_at: datetime   


class RadiusAuthIn(BaseModel):
    username: str  # the phone number, e.g. +254712345678
    mac: str | None = None


class RadiusAuthOut(BaseModel):
    accept: bool
    reason: str | None = None
    session_timeout: int | None = None
    interim_interval: int | None = None
    rate_limit: str | None = None 

class RadiusAcctIn(BaseModel):
    username: str
    acct_status_type: str
    acct_session_id: str
    nas_ip: str = ""
    mac: str | None = None
    acct_session_time: int = 0
    bytes_in: int = 0
    bytes_out: int = 0
    terminate_cause: str = ""

class PackageUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    price_kes: int | None = Field(default=None, ge=0)
    duration_seconds: int | None = Field(default=None, gt=0)
    speed_down_kbps: int | None = Field(default=None, gt=0)
    speed_up_kbps: int | None = Field(default=None, gt=0)
    is_pausable: bool | None = None
    active: bool | None = None    
