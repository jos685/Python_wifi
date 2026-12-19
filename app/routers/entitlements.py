import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Customer, Entitlement, TimeLedger
from app.schemas import (
    ConsumeIn, CustomerCreate, CustomerOut, EntitlementOut, GrantIn, LedgerOut,
)
from app.services import entitlements as svc

router = APIRouter(tags=["entitlements"])


@router.post("/customers", response_model=CustomerOut)
async def get_or_create_customer(
    data: CustomerCreate, session: AsyncSession = Depends(get_session)
):
    result = await session.execute(
        select(Customer).where(Customer.phone_e164 == data.phone_e164)
    )
    customer = result.scalar_one_or_none()
    if customer is None:
        customer = Customer(phone_e164=data.phone_e164)
        session.add(customer)
        await session.commit()
        await session.refresh(customer)
    return customer


@router.post("/dev/customers/{customer_id}/grant", response_model=EntitlementOut, status_code=201)
async def dev_grant(
    customer_id: uuid.UUID, data: GrantIn, session: AsyncSession = Depends(get_session)
):
    if await session.get(Customer, customer_id) is None:
        raise HTTPException(404, "Customer not found")
    ent = await svc.grant(session, customer_id, data.seconds, data.source, data.package_id)
    await session.commit()
    return ent


@router.get("/customers/{customer_id}/entitlements", response_model=list[EntitlementOut])
async def list_entitlements(
    customer_id: uuid.UUID, session: AsyncSession = Depends(get_session)
):
    result = await session.execute(
        select(Entitlement).where(Entitlement.customer_id == customer_id)
    )
    return result.scalars().all()


@router.get("/entitlements/{entitlement_id}/ledger", response_model=list[LedgerOut])
async def get_ledger(
    entitlement_id: uuid.UUID, session: AsyncSession = Depends(get_session)
):
    result = await session.execute(
        select(TimeLedger)
        .where(TimeLedger.entitlement_id == entitlement_id)
        .order_by(TimeLedger.id)
    )
    return result.scalars().all()


async def _run(session: AsyncSession, action):
    try:
        ent = await action
        await session.commit()
        return ent
    except svc.EntitlementError as e:
        await session.rollback()
        raise HTTPException(409, str(e))


@router.post("/entitlements/{entitlement_id}/pause", response_model=EntitlementOut)
async def pause(entitlement_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    return await _run(session, svc.pause(session, entitlement_id))


@router.post("/entitlements/{entitlement_id}/resume", response_model=EntitlementOut)
async def resume(entitlement_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    return await _run(session, svc.resume(session, entitlement_id))


@router.post("/dev/entitlements/{entitlement_id}/consume", response_model=EntitlementOut)
async def dev_consume(
    entitlement_id: uuid.UUID, data: ConsumeIn, session: AsyncSession = Depends(get_session)
):
    return await _run(session, svc.consume(session, entitlement_id, data.seconds))


@router.post("/dev/expire-stale")
async def dev_expire_stale(session: AsyncSession = Depends(get_session)):
    count = await svc.expire_stale(session)
    await session.commit()
    return {"expired": count}