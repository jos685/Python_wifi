import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func, BigInteger, UniqueConstraint, false, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB


class Base(DeclarativeBase):
    """Every model inherits from this. Alembic reads Base.metadata
    to learn what tables should exist."""


class Operator(Base):  #this owns a mikrotik, daraja credentials, signups and want wifi selling
    __tablename__ = "operators"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    slug: Mapped[str | None] = mapped_column(String(60), unique=True, index=True)
    logo_url: Mapped[str | None] = mapped_column(String(500))
    brand_color: Mapped[str] = mapped_column(
        String(7), default="#0a7d3b", server_default="#0a7d3b"
    )
    theme: Mapped[str] = mapped_column(String(20), default="fresh", server_default="fresh")
    kra_pin: Mapped[str | None] = mapped_column(String(11))
    id_number: Mapped[str | None] = mapped_column(String(20))
    status_note: Mapped[str | None] = mapped_column(String(255))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    use_platform_keys: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class Hotspot(Base): # this are now the wifi points for the operator who has signed up
    __tablename__ = "hotspots"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    operator_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("operators.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    location: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Customer(Base):  # these are people buying hourly, daily, weekly wifi from the operator
    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    phone_e164: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Package(Base): # these are the wifi packages that the operator creates for his customer and inside his account
    __tablename__ = "packages"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    operator_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("operators.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    price_kes: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[int] = mapped_column(Integer)
    speed_down_kbps: Mapped[int | None] = mapped_column(Integer)
    speed_up_kbps: Mapped[int | None] = mapped_column(Integer)
    is_pausable: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Entitlement(Base): # Assume a customer buys a wifi package, how many minutes or hours or lets milliseconds is he worth like entile to, is it paused or not?
    __tablename__ = "entitlements"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id"), index=True
    )
    package_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("packages.id"))
    source: Mapped[str] = mapped_column(String(20))  # purchase, ad, gift, promo
    seconds_total: Mapped[int] = mapped_column(Integer)
    seconds_remaining: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), default="active", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pause_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TimeLedger(Base): # here we shall be moinitoring how minutes are being used for a customer
    __tablename__ = "time_ledger"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entitlement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("entitlements.id"), index=True
    )
    delta_seconds: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

class Payment(Base): # hapa pesa ndo inabonga
    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("provider", "provider_ref"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(20))        # mpesa, airtel, kcb...
    provider_ref: Mapped[str] = mapped_column(String(64))    # the receipt code
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    package_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("packages.id"))
    entitlement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("entitlements.id"))
    amount_kes: Mapped[int] = mapped_column(Integer)
    raw_payload: Mapped[dict] = mapped_column(JSONB)         # exactly what the provider sent
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )    

class Order(Base): # placed packagess orders by cutomers, be it pending, paid
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), index=True)
    package_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("packages.id"))
    phone_e164: Mapped[str] = mapped_column(String(20))
    mac: Mapped[str | None] = mapped_column(String(17))
    amount_kes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, paid, failed, needs_review
    checkout_request_id: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    merchant_request_id: Mapped[str | None] = mapped_column(String(64))
    failure_reason: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

class HotspotSession(Base): #wifi sessions/ The photspot points
    __tablename__ = "sessions"
    __table_args__ = (UniqueConstraint("nas_id", "acct_session_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    entitlement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entitlements.id"))
    mac: Mapped[str] = mapped_column(String(17))
    nas_id: Mapped[str] = mapped_column(String(45), default="")   # router's IP for now
    acct_session_id: Mapped[str] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seconds_charged: Mapped[int] = mapped_column(Integer, default=0)
    bytes_in: Mapped[int] = mapped_column(BigInteger, default=0)
    bytes_out: Mapped[int] = mapped_column(BigInteger, default=0)
    terminate_cause: Mapped[str | None] = mapped_column(String(40))

class OperatorUser(Base): # this is the customer 
    __tablename__ = "operator_users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="owner")   # owner, staff
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    phone_e164: Mapped[str] = mapped_column(String(20), unique=True)
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    
class OtpCode(Base):
    __tablename__ = "otp_codes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    purpose: Mapped[str] = mapped_column(String(20))            # login, signup
    destination: Mapped[str] = mapped_column(String(255), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("operator_users.id"))
    payload: Mapped[dict | None] = mapped_column(JSONB)         # pending signup details
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class OperatorDocument(Base):
    __tablename__ = "operator_documents"
    __table_args__ = (UniqueConstraint("operator_id", "doc_type"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(20))      # id_front, id_back, kra_cert
    file_path: Mapped[str] = mapped_column(String(255))    # relative to the private folder
    content_type: Mapped[str] = mapped_column(String(30))
    size_bytes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending, approved, rejected
    note: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PaymentAccount(Base):
    __tablename__ = "payment_accounts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), unique=True)
    provider: Mapped[str] = mapped_column(String(20), default="mpesa")
    kind: Mapped[str] = mapped_column(String(10))           # till, paybill
    shortcode: Mapped[str] = mapped_column(String(10))      # store number, or the paybill
    party_b: Mapped[str] = mapped_column(String(10))        # till number, or the paybill
    transaction_type: Mapped[str] = mapped_column(String(30))
    consumer_key_enc: Mapped[str] = mapped_column(Text)
    consumer_secret_enc: Mapped[str] = mapped_column(Text)
    passkey_enc: Mapped[str] = mapped_column(Text)
    callback_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NasDevice(Base):
    __tablename__ = "nas_devices"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    nas_identifier: Mapped[str] = mapped_column(String(40), unique=True)
    nas_ip: Mapped[str] = mapped_column(String(45), unique=True)   # the IP our server sees it from
    secret_enc: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())    