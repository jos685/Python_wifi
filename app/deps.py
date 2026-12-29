#defines FstAPI dependancy functions for authentication and authorization
# authenticates by checking incoming request (who are you and what are you allowed to do)

import uuid

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import OperatorUser, Customer
from app.security import COOKIE_NAME, read_token, CUST_COOKIE, read_customer_token


async def current_user(
    request: Request, session: AsyncSession = Depends(get_session)
) -> OperatorUser:
    token = request.cookies.get(COOKIE_NAME)
    user_id = read_token(token) if token else None
    if not user_id:
        raise HTTPException(401, "Please log in")
    user = await session.get(OperatorUser, uuid.UUID(user_id))
    if user is None or not user.is_active:
        raise HTTPException(401, "Please log in")
    return user

async def current_customer(
    request: Request, session: AsyncSession = Depends(get_session)
) -> Customer:
    token = request.cookies.get(CUST_COOKIE)
    cid = read_customer_token(token) if token else None
    customer = await session.get(Customer, uuid.UUID(cid)) if cid else None
    if customer is None:
        raise HTTPException(401, "Please log in")
    return customer    

async def owner_user(user: OperatorUser = Depends(current_user)) -> OperatorUser:
    if user.role != "owner":
        raise HTTPException(403, "Only the account owner can do this")
    return user    