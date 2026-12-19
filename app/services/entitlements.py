import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Entitlement, Package, TimeLedger

PAUSE_DAYS = 7
USE_BY_DAYS = 30


class EntitlementError(Exception):
    """A business rule was broken (e.g. pausing something already paused)."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _get_locked(session: AsyncSession, entitlement_id: uuid.UUID) -> Entitlement:
    # with_for_update() locks the row until we commit, so two requests
    # (say pause + consume) can't change the same entitlement at once.
    result = await session.execute(
        select(Entitlement).where(Entitlement.id == entitlement_id).with_for_update()
    )
    ent = result.scalar_one_or_none()
    if ent is None:
        raise EntitlementError("Entitlement not found")
    return ent


def _log(session: AsyncSession, ent: Entitlement, delta: int, reason: str) -> None:
    session.add(TimeLedger(entitlement_id=ent.id, delta_seconds=delta, reason=reason))


async def grant(
    session: AsyncSession,
    customer_id: uuid.UUID,
    seconds: int,
    source: str,
    package_id: uuid.UUID | None = None,
) -> Entitlement:
    ent = Entitlement(
        customer_id=customer_id,
        package_id=package_id,
        source=source,
        seconds_total=seconds,
        seconds_remaining=seconds,
        state="active",
        expires_at=_now() + timedelta(days=USE_BY_DAYS),
    )
    session.add(ent)
    await session.flush()  # assigns ent.id so the ledger row can reference it
    _log(session, ent, +seconds, "grant")
    return ent


async def consume(session: AsyncSession, entitlement_id: uuid.UUID, seconds: int) -> Entitlement:
    ent = await _get_locked(session, entitlement_id)
    if ent.state != "active":
        raise EntitlementError(f"Cannot use time while {ent.state}")
    used = min(seconds, ent.seconds_remaining)  # never go below zero
    ent.seconds_remaining -= used
    _log(session, ent, -used, "usage")
    if ent.seconds_remaining == 0:
        ent.state = "exhausted"
    return ent


async def pause(session: AsyncSession, entitlement_id: uuid.UUID) -> Entitlement:
    ent = await _get_locked(session, entitlement_id)
    if ent.state != "active":
        raise EntitlementError(f"Cannot pause while {ent.state}")
    if ent.package_id is not None:
        package = await session.get(Package, ent.package_id)
        if package is not None and not package.is_pausable:
            raise EntitlementError("This package cannot be paused")

    now = _now()
    ent.state = "paused"
    ent.paused_at = now
    # 7 days from now, but never beyond the overall use-by date
    ent.pause_expires_at = min(now + timedelta(days=PAUSE_DAYS), ent.expires_at)
    _log(session, ent, 0, "pause")
    return ent


async def resume(session: AsyncSession, entitlement_id: uuid.UUID) -> Entitlement:
    ent = await _get_locked(session, entitlement_id)
    if ent.state != "paused":
        raise EntitlementError(f"Cannot resume while {ent.state}")
    if ent.pause_expires_at is not None and _now() >= ent.pause_expires_at:
        raise EntitlementError("Pause period has ended; this time has expired")

    ent.state = "active"
    ent.paused_at = None
    ent.pause_expires_at = None
    _log(session, ent, 0, "resume")
    return ent


async def expire_stale(session: AsyncSession) -> int:
    """Expire paused entitlements past their pause limit, and any past use-by date.
    Run on a schedule later; for now we call it from a dev endpoint."""
    now = _now()
    result = await session.execute(
        select(Entitlement)
        .where(Entitlement.state.in_(["active", "paused"]))
        .where(
            (Entitlement.expires_at <= now)
            | (Entitlement.pause_expires_at <= now)
        )
        .with_for_update()
    )
    count = 0
    for ent in result.scalars().all():
        reason = "pause_expired" if ent.state == "paused" else "expired"
        if ent.seconds_remaining > 0:
            _log(session, ent, -ent.seconds_remaining, reason)
        ent.seconds_remaining = 0
        ent.state = "expired"
        count += 1
    return count
