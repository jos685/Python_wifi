from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.models import TimeLedger
from app.services import entitlements as svc


async def ledger_sum(session, entitlement_id):
    result = await session.execute(
        select(func.coalesce(func.sum(TimeLedger.delta_seconds), 0)).where(
            TimeLedger.entitlement_id == entitlement_id
        )
    )
    return result.scalar_one()


async def test_full_life_matches_your_postman_walkthrough(session, customer):
    ent = await svc.grant(session, customer.id, 3600, "promo")
    await session.commit()

    await svc.consume(session, ent.id, 2600)
    await svc.pause(session, ent.id)
    await svc.resume(session, ent.id)
    await session.commit()
    await session.refresh(ent)

    assert ent.seconds_remaining == 1000
    assert ent.state == "active"
    assert ent.paused_at is None
    # The invariant: balance always equals the sum of the ledger
    assert await ledger_sum(session, ent.id) == ent.seconds_remaining


async def test_consuming_more_than_remaining_only_charges_what_is_left(session, customer):
    ent = await svc.grant(session, customer.id, 1000, "promo")
    await session.commit()

    await svc.consume(session, ent.id, 3000)
    await session.commit()
    await session.refresh(ent)

    assert ent.seconds_remaining == 0
    assert ent.state == "exhausted"
    assert await ledger_sum(session, ent.id) == 0  # +1000 grant, -1000 usage


async def test_cannot_pause_twice(session, customer):
    ent = await svc.grant(session, customer.id, 3600, "promo")
    await session.commit()
    await svc.pause(session, ent.id)
    await session.commit()

    with pytest.raises(svc.EntitlementError):
        await svc.pause(session, ent.id)


async def test_cannot_consume_while_paused(session, customer):
    ent = await svc.grant(session, customer.id, 3600, "promo")
    await session.commit()
    await svc.pause(session, ent.id)
    await session.commit()

    with pytest.raises(svc.EntitlementError):
        await svc.consume(session, ent.id, 60)


async def test_expired_pause_cannot_resume_and_is_swept(session, customer):
    ent = await svc.grant(session, customer.id, 3600, "promo")
    await session.commit()
    await svc.pause(session, ent.id)
    # Simulate 8 days passing by moving the pause deadline into the past
    ent.pause_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await session.commit()

    with pytest.raises(svc.EntitlementError):
        await svc.resume(session, ent.id)

    expired = await svc.expire_stale(session)
    await session.commit()
    await session.refresh(ent)

    assert expired == 1
    assert ent.state == "expired"
    assert ent.seconds_remaining == 0
    assert await ledger_sum(session, ent.id) == 0  # +3600 grant, -3600 pause_expired


async def test_non_pausable_package_cannot_be_paused(session, customer, non_pausable_package):
    # Arrange: grant time that came from the non-pausable package
    ent = await svc.grant(
        session, customer.id, 86400, "purchase", package_id=non_pausable_package.id
    )
    await session.commit()

    # Act + Assert: pausing must be refused
    with pytest.raises(svc.EntitlementError):
        await svc.pause(session, ent.id)

# async def test_paused_customer_rejeted( session, customer)