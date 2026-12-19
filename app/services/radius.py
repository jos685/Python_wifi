import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Customer, Entitlement, HotspotSession, Package
from app.services import entitlements as ent_svc
from app.schemas import RadiusAcctIn, RadiusAuthIn, RadiusAuthOut

INTERIM_SECONDS = 120


def normalize_mac(raw: str | None) -> str | None:
    if not raw:
        return None
    return raw.strip().upper().replace("-", ":")


@dataclass
class AuthDecision:
    accept: bool
    reason: str | None = None
    session_timeout: int | None = None
    interim_interval: int | None = None
    rate_limit: str | None = None
    entitlement_id: uuid.UUID | None = None


async def pick_entitlement(session: AsyncSession, customer_id: uuid.UUID, now: datetime):
    """Usable time, earliest expiry first, so time that dies soonest is spent first."""
    result = await session.execute(
        select(Entitlement)
        .where(Entitlement.customer_id == customer_id)
        .where(Entitlement.state == "active")
        .where(Entitlement.seconds_remaining > 0)
        .where(Entitlement.expires_at > now)
        .order_by(Entitlement.expires_at)
    )
    return result.scalars().first()


async def _open_session(session: AsyncSession, customer_id: uuid.UUID, now: datetime):
    """Open = not ended AND heard from recently (a silent session is treated as dead)."""
    fresh = now - timedelta(seconds=2 * INTERIM_SECONDS)
    result = await session.execute(
        select(HotspotSession)
        .where(HotspotSession.customer_id == customer_id)
        .where(HotspotSession.ended_at.is_(None))
        .where(HotspotSession.last_seen_at > fresh)
    )
    return result.scalars().first()


async def authorize(session: AsyncSession, phone: str, mac: str | None = None) -> AuthDecision:
    customer = (await session.execute(
        select(Customer).where(Customer.phone_e164 == phone)
    )).scalar_one_or_none()
    if customer is None:
        return AuthDecision(accept=False, reason="unknown_customer")

    now = datetime.now(timezone.utc)
    ent = await pick_entitlement(session, customer.id, now)

    if ent is None:
        paused = await session.execute(
            select(Entitlement.id)
            .where(Entitlement.customer_id == customer.id)
            .where(Entitlement.state == "paused")
            .limit(1)
        )
        return AuthDecision(accept=False, reason="time_paused" if paused.first() else "no_time")

    # One device at a time. Everyone is a guest until accounts exist.
    open_s = await _open_session(session, customer.id, now)
    if open_s and mac and open_s.mac != mac:
        return AuthDecision(accept=False, reason="already_in_use")

    until_expiry = int((ent.expires_at - now).total_seconds())
    timeout = min(ent.seconds_remaining, until_expiry)

    rate_limit = None
    if ent.package_id is not None:
        package = await session.get(Package, ent.package_id)
        if package and package.speed_down_kbps and package.speed_up_kbps:
            rate_limit = f"{package.speed_up_kbps}k/{package.speed_down_kbps}k"

    return AuthDecision(
        accept=True, session_timeout=timeout, interim_interval=INTERIM_SECONDS,
        rate_limit=rate_limit, entitlement_id=ent.id,
    )


async def handle_accounting(
    session: AsyncSession,
    status: str,
    *,
    username: str,
    acct_session_id: str,
    nas_id: str = "",
    mac: str | None = None,
    acct_session_time: int = 0,
    bytes_in: int = 0,
    bytes_out: int = 0,
    terminate_cause: str = "",
) -> None:
    now = datetime.now(timezone.utc)
    hs = (await session.execute(
        select(HotspotSession)
        .where(HotspotSession.nas_id == nas_id, HotspotSession.acct_session_id == acct_session_id)
        .with_for_update()
    )).scalar_one_or_none()

    if status == "Start":
        if hs is not None:
            return  # duplicate Start
        customer = (await session.execute(
            select(Customer).where(Customer.phone_e164 == username)
        )).scalar_one_or_none()
        if customer is None:
            return
        ent = await pick_entitlement(session, customer.id, now)
        if ent is None:
            return
        session.add(HotspotSession(
            customer_id=customer.id, entitlement_id=ent.id, mac=mac or "",
            nas_id=nas_id, acct_session_id=acct_session_id,
        ))
        return

    if hs is None:
        return  # Interim or Stop for a session we never saw Start for

    if status in ("Interim-Update", "Stop"):
        delta = max(0, acct_session_time - hs.seconds_charged)
        if delta > 0:
            try:
                await ent_svc.consume(session, hs.entitlement_id, delta)
            except ent_svc.EntitlementError:
                pass  # paused or exhausted: time used past that point is absorbed by the operator
            hs.seconds_charged = acct_session_time
        hs.bytes_in = max(hs.bytes_in, bytes_in)
        hs.bytes_out = max(hs.bytes_out, bytes_out)
        hs.last_seen_at = now

    if status == "Stop":
        hs.ended_at = now
        hs.terminate_cause = terminate_cause[:40] or None

