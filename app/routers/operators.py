from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Operator
from app.schemas import OperatorCreate, OperatorOut

router = APIRouter(prefix="/operators", tags=["operators"])


@router.post("", response_model=OperatorOut, status_code=201)
async def create_operator(
    data: OperatorCreate, session: AsyncSession = Depends(get_session)
):
    operator = Operator(name=data.name)
    session.add(operator)
    await session.commit()
    await session.refresh(operator)
    return operator


@router.get("", response_model=list[OperatorOut])
async def list_operators(session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(Operator).order_by(Operator.created_at))
    return result.scalars().all()
