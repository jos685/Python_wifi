import hmac
import logging
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.crypto import decrypt
from app.models import Operator, Order, Package, Payment, PaymentAccount
from app.payments import mpesa
from app.services import payments as pay_svc

logger = logging.getLogger("uvicorn.error")
_last_query: dict[str, float] = {}


async def resolve_creds(session: AsyncSession, operator_id: uuid.UUID) -> mpesa.Creds | None:
    acct = (await session.execute(
        select(PaymentAccount).where(PaymentAccount.operator_id == operator_id,
                                     PaymentAccount.is_active.is_(True))
    )).scalar_one_or_none()
    if acct:
        return mpesa.Creds(
            settings.mpesa_env, decrypt(acct.consumer_key_enc), decrypt(acct.consumer_secret_enc),
            acct.shortcode, acct.party_b, decrypt(acct.passkey_enc), acct.transaction_type,
            f"{settings.mpesa_callback_base_url}/payments/mpesa/callback/{acct.callback_token}",
        )
    op = await session.get(Operator, operator_id)
    if op and op.use_platform_keys:
        return mpesa.platform_creds()
    return None


async def authenticate_callback(session: AsyncSession, token: str):
    """Returns (is_platform, operator_id) or None if the token is unknown."""
    expected = settings.mpesa_callback_secret
    if expected and hmac.compare_digest(token, expected):
        return True, None
    acct = (await session.execute(
        select(PaymentAccount).where(PaymentAccount.callback_token == token)
    )).scalar_one_or_none()
    return (False, acct.operator_id) if acct else None


async def start_checkout(session: AsyncSession, operator: Operator, package: Package,
                         phone: str, mac: str | None) -> Order:
    order = Order(operator_id=operator.id, package_id=package.id, phone_e164=phone,
                  mac=mac, amount_kes=package.price_kes)
    session.add(order)
    await session.commit()          # save the order BEFORE calling Safaricom
    await session.refresh(order)

    creds = await resolve_creds(session, operator.id)
    if creds is None:
        order.status = "failed"
        order.failure_reason = "This network has not set up payments"
        await session.commit()
        return order
    try:
        resp = await mpesa.stk_push(creds, phone, order.amount_kes, str(order.id), "WiFi")
    except mpesa.MpesaError as e:
        order.status = "failed"
        order.failure_reason = str(e)[:255]
        await session.commit()
        return order

    order.checkout_request_id = resp["CheckoutRequestID"]
    order.merchant_request_id = resp.get("MerchantRequestID")
    await session.commit()
    return order


async def handle_mpesa_callback(session: AsyncSession, payload: dict, *,
                                platform: bool, operator_id: uuid.UUID | None) -> None:
    cb = payload.get("Body", {}).get("stkCallback", {})
    checkout_id = cb.get("CheckoutRequestID")
    if not checkout_id:
        return
    order = (await session.execute(
        select(Order).where(Order.checkout_request_id == checkout_id).with_for_update()
    )).scalar_one_or_none()
    if order is None:
        return
    if platform:
        op = await session.get(Operator, order.operator_id)
        if not (op and op.use_platform_keys):
            return
    elif order.operator_id != operator_id:
        return                       # a token may only confirm its own operator's orders

    items = {i["Name"]: i.get("Value") for i in cb.get("CallbackMetadata", {}).get("Item", [])}

    if order.status == "paid" and cb.get("ResultCode") == 0:
        receipt = items.get("MpesaReceiptNumber")      # late callback: swap the placeholder code
        placeholder = (await session.execute(
            select(Payment).where(Payment.provider == "mpesa",
                                  Payment.provider_ref == f"QRY-{checkout_id}")
        )).scalar_one_or_none()
        if placeholder and receipt:
            placeholder.provider_ref = str(receipt).strip().upper()
            placeholder.raw_payload = payload
        return
    if order.status != "pending":
        return

    if cb.get("ResultCode") != 0:
        order.status = "failed"
        order.failure_reason = str(cb.get("ResultDesc", ""))[:255]
        return
    try:
        await pay_svc.confirm_payment(
            session, "mpesa", str(items.get("MpesaReceiptNumber")), order.phone_e164,
            int(float(items.get("Amount", 0))), order.package_id, payload)
        order.status = "paid"
    except pay_svc.PaymentError as e:
        order.status = "needs_review"
        order.failure_reason = str(e)[:255]


async def reconcile_pending(session: AsyncSession, order: Order) -> None:
    """If the callback never arrived, ask Daraja what happened."""
    if order.status != "pending" or not order.checkout_request_id:
        return
    age = (datetime.now(timezone.utc) - order.created_at).total_seconds()
    key = str(order.id)
    if age < 20 or time.time() - _last_query.get(key, 0) < 10:
        return
    _last_query[key] = time.time()

    creds = await resolve_creds(session, order.operator_id)
    if creds is None:
        return
    try:
        data = await mpesa.stk_query(creds, order.checkout_request_id)
    except Exception as e:
        logger.warning("STK query failed: %s", e)
        return
    logger.info("STK query for order %s -> %s", order.id, data)

    code = data.get("ResultCode")
    if code is None or str(code) == "4999":     # still processing: ask again later
        return
    if str(code) == "0":
        try:
            await pay_svc.confirm_payment(
                session, "mpesa", f"QRY-{order.checkout_request_id}", order.phone_e164,
                order.amount_kes, order.package_id, {"source": "stk_query", "response": data})
            order.status = "paid"
        except pay_svc.PaymentError as e:
            order.status = "needs_review"
            order.failure_reason = str(e)[:255]
    else:
        order.status = "failed"
        order.failure_reason = str(data.get("ResultDesc", "Payment not completed"))[:255]