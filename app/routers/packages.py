import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Operator, Package
from app.schemas import PackageCreate, PackageOut

router = APIRouter(prefix="/operators/{operator_id}/packages", tags=["packages"])


@router.post("", response_model=PackageOut, status_code=201)
async def create_package(
    operator_id: uuid.UUID,
    data: PackageCreate,
    session: AsyncSession = Depends(get_session),
):
    operator = await session.get(Operator, operator_id)
    if operator is None:
        raise HTTPException(status_code=404, detail="Operator not found")

    package = Package(operator_id=operator_id, **data.model_dump())
    session.add(package)
    await session.commit()
    await session.refresh(package)
    return package


@router.get("", response_model=list[PackageOut])
async def list_packages(
    operator_id: uuid.UUID, session: AsyncSession = Depends(get_session)
):
    result = await session.execute(
        select(Package).where(Package.operator_id == operator_id)
    )
    return result.scalars().all()
