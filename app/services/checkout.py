from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Operator, Order, Package
from app.payments import mpesa
from app.services import payments as pay_svc
import logging
import time
from datetime import datetime, timezone


async def start_checkout(
    session: AsyncSession, operator: Operator, package: Package, phone: str, mac: str | None
) -> Order:
    order = Order(
        operator_id=operator.id, package_id=package.id,
        phone_e164=phone, mac=mac, amount_kes=package.price_kes,
    )
    session.add(order)
    await session.commit()          # save the order BEFORE calling Safaricom
    await session.refresh(order)

    try:
        resp = await mpesa.stk_push(phone, order.amount_kes, str(order.id), "WiFi")
    except mpesa.MpesaError as e:
        order.status = "failed"
        order.failure_reason = str(e)[:255]
        await session.commit()
        return order

    order.checkout_request_id = resp["CheckoutRequestID"]
    order.merchant_request_id = resp.get("MerchantRequestID")
    await session.commit()
    return order


async def handle_mpesa_callback(session: AsyncSession, payload: dict) -> None:
    cb = payload.get("Body", {}).get("stkCallback", {})
    if not cb.get("CheckoutRequestID"):
        return
    order = (await session.execute(
        select(Order).where(Order.checkout_request_id == cb.get("CheckoutRequestID")).with_for_update()
    )).scalar_one_or_none()

    if order is None or order.status != "pending":
        return  # unknown, or already handled (Safaricom may retry)

    if cb.get("ResultCode") != 0:       # cancelled, wrong PIN, timeout...
        order.status = "failed"
        order.failure_reason = str(cb.get("ResultDesc", ""))[:255]
        return

    items = {i["Name"]: i.get("Value") for i in cb.get("CallbackMetadata", {}).get("Item", [])}
    try:
        await pay_svc.confirm_payment(
            session, "mpesa", str(items.get("MpesaReceiptNumber")),
            order.phone_e164, int(float(items.get("Amount", 0))), order.package_id, payload,
        )
        order.status = "paid"
    except pay_svc.PaymentError as e:
        # Money arrived but we couldn't grant (e.g. underpayment). A human must look.
        order.status = "needs_review"
        order.failure_reason = str(e)[:255]

logger = logging.getLogger("uvicorn.error")
_last_query: dict[str, float] = {}   # order id -> last time we asked Daraja


async def reconcile_pending(session: AsyncSession, order: Order) -> None:
    """If the callback never arrived, ask Daraja what happened."""
    if order.status != "pending" or not order.checkout_request_id:
        return
    age = (datetime.now(timezone.utc) - order.created_at).total_seconds()
    key = str(order.id)
    if age < 20 or time.time() - _last_query.get(key, 0) < 10:
        return
    _last_query[key] = time.time()

    try:
        data = await mpesa.stk_query(order.checkout_request_id)
        logger.warning("STK query for order %s -> %s", order.id, data)
    except Exception as e:
        logger.warning("STK query failed: %s", e)
        return

    code = data.get("ResultCode")
    if code is None:          # still being processed, or an error reply: try again later
        return

    if str(code) == "0":
        # The query confirms payment but gives no receipt code, so use a placeholder
        try:
            await pay_svc.confirm_payment(
                session, "mpesa", f"QRY-{order.checkout_request_id}",
                order.phone_e164, order.amount_kes, order.package_id,
                {"source": "stk_query", "response": data},
            )
            order.status = "paid"
        except pay_svc.PaymentError as e:
            order.status = "needs_review"
            order.failure_reason = str(e)[:255]
    else:
        order.status = "failed"
        order.failure_reason = str(data.get("ResultDesc", "Payment not completed"))[:255]