from app.services import entitlements as ent_svc
from app.services import radius as radius_svc


async def test_start_interim_stop_charges_each_second_once(session, customer):
    ent = await ent_svc.grant(session, customer.id, 3600, "promo")
    await session.commit()
    kw = dict(username=customer.phone_e164, nas_id="10.0.0.1",
              acct_session_id="s1", mac="AA:BB:CC:DD:EE:01")

    await radius_svc.handle_accounting(session, "Start", **kw)
    await radius_svc.handle_accounting(session, "Interim-Update", acct_session_time=120, **kw)
    await radius_svc.handle_accounting(session, "Interim-Update", acct_session_time=120, **kw)  # duplicate
    await radius_svc.handle_accounting(session, "Stop", acct_session_time=300,
                                       terminate_cause="User-Request", **kw)
    await session.commit()
    await session.refresh(ent)

    assert ent.seconds_remaining == 3300   # 300 seconds charged, not 420


async def test_second_device_is_rejected_while_first_is_online(session, customer):
    await ent_svc.grant(session, customer.id, 3600, "promo")
    await session.commit()
    await radius_svc.handle_accounting(
        session, "Start", username=customer.phone_e164, nas_id="10.0.0.1",
        acct_session_id="s1", mac="AA:BB:CC:DD:EE:01",
    )
    await session.commit()

    other = await radius_svc.authorize(session, customer.phone_e164, "AA:BB:CC:DD:EE:02")
    same = await radius_svc.authorize(session, customer.phone_e164, "AA:BB:CC:DD:EE:01")

    assert other.accept is False and other.reason == "already_in_use"
    assert same.accept is True   # reconnecting on the same device is fine