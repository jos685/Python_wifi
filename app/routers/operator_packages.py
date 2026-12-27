import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import current_user
from app.models import OperatorUser, Package
from app.schemas import PackageCreate, PackageOut, PackageUpdate

router = APIRouter(prefix="/operator/packages", tags=["operator-packages"])


@router.get("", response_model=list[PackageOut])
async def list_mine(user: OperatorUser = Depends(current_user),
                    session: AsyncSession = Depends(get_session)):
    rows = await session.execute(
        select(Package).where(Package.operator_id == user.operator_id).order_by(Package.price_kes)
    )
    return rows.scalars().all()


@router.post("", response_model=PackageOut, status_code=201)
async def create_mine(data: PackageCreate, user: OperatorUser = Depends(current_user),
                      session: AsyncSession = Depends(get_session)):
    package = Package(operator_id=user.operator_id, **data.model_dump())
    session.add(package)
    await session.commit()
    await session.refresh(package)
    return package


@router.patch("/{package_id}", response_model=PackageOut)
async def update_mine(package_id: uuid.UUID, data: PackageUpdate,
                      user: OperatorUser = Depends(current_user),
                      session: AsyncSession = Depends(get_session)):
    package = await session.get(Package, package_id)
    if package is None or package.operator_id != user.operator_id:
        raise HTTPException(404, "Package not found")   # 404, not 403: don't reveal it exists
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(package, field, value)
    await session.commit()
    await session.refresh(package)
    return package