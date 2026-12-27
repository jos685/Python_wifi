import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.db import get_session
from app.models import Order
from app.services import checkout

router = APIRouter(tags=["payments"])

@router.post("/payments/mpesa/callback/{token}")
async def mpesa_callback(token: str, request: Request,
                         session: AsyncSession = Depends(get_session)):
    owner = await checkout.authenticate_callback(session, token)
    if owner is None:
        raise HTTPException(404)
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "Invalid JSON")
    platform, operator_id = owner
    await checkout.handle_mpesa_callback(session, payload, platform=platform, operator_id=operator_id)
    await session.commit()
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.get("/orders/{order_id}/status")
async def order_status(order_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(404)
    if order.status == "pending":
        # lock the row so a late callback and this check can't both grant time
        order = (await session.execute(
            select(Order).where(Order.id == order_id)
            .with_for_update().execution_options(populate_existing=True)
        )).scalar_one()
        await checkout.reconcile_pending(session, order)
        await session.commit()
    return {"status": order.status}