import uuid

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import OperatorUser
from app.security import COOKIE_NAME, read_token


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

async def owner_user(user: OperatorUser = Depends(current_user)) -> OperatorUser:
    if user.role != "owner":
        raise HTTPException(403, "Only the account owner can do this")
    return user    