from app.services import entitlements as ent_svc
from app.services import radius as radius_svc


async def test_customer_with_time_is_accepted(session, customer):
    await ent_svc.grant(session, customer.id, 3600, "promo")
    await session.commit()

    d = await radius_svc.authorize(session, customer.phone_e164)

    assert d.accept is True
    assert 3590 <= d.session_timeout <= 3600
    assert d.interim_interval == radius_svc.INTERIM_SECONDS


async def test_unknown_number_is_rejected(session):
    d = await radius_svc.authorize(session, "+254700000000")

    assert d.accept is False
    assert d.reason == "unknown_customer"