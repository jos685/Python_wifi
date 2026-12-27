import ipaddress
import secrets
import uuid
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.crypto import encrypt
from app.db import get_session
from app.deps import owner_user
from app.models import NasDevice, OperatorUser

router = APIRouter(prefix="/operator/routers", tags=["operator-routers"])


class RouterIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    nas_ip: str


def build_script(dev: NasDevice, secret: str) -> str:
    host = urlparse(settings.public_base_url).hostname or settings.public_base_url
    return f"""# Setup for "{dev.name}"  (run in the MikroTik terminal)
/system identity set name="{dev.nas_identifier}"
/radius add service=hotspot address={settings.radius_host} secret="{secret}" timeout=3s comment="wifi-platform"
/radius incoming set accept=yes port=3799
/ip hotspot walled-garden add dst-host={host} comment="wifi-platform"
/ip hotspot profile set [find] use-radius=yes
"""


def _row(d: NasDevice) -> dict:
    return {"id": str(d.id), "name": d.name, "nas_identifier": d.nas_identifier,
            "nas_ip": d.nas_ip, "is_active": d.is_active,
            "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None}


@router.get("")
async def list_routers(user: OperatorUser = Depends(owner_user),
                       session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(NasDevice).where(
        NasDevice.operator_id == user.operator_id, NasDevice.is_active.is_(True)))
    return [_row(d) for d in rows.scalars().all()]


@router.post("", status_code=201)
async def add_router(data: RouterIn, user: OperatorUser = Depends(owner_user),
                     session: AsyncSession = Depends(get_session)):
    try:
        ip = str(ipaddress.ip_address(data.nas_ip.strip()))
    except ValueError:
        raise HTTPException(422, "Enter a valid IP address")
    secret = secrets.token_hex(16)
    dev = NasDevice(operator_id=user.operator_id, name=data.name.strip(),
                    nas_identifier=f"nas-{secrets.token_hex(4)}", nas_ip=ip,
                    secret_enc=encrypt(secret))
    session.add(dev)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "A router with that IP is already registered")
    return {**_row(dev), "script": build_script(dev, secret)}      # the secret is shown only now


@router.post("/{router_id}/rotate")
async def rotate(router_id: uuid.UUID, user: OperatorUser = Depends(owner_user),
                 session: AsyncSession = Depends(get_session)):
    dev = await session.get(NasDevice, router_id)
    if dev is None or dev.operator_id != user.operator_id:
        raise HTTPException(404)
    secret = secrets.token_hex(16)
    dev.secret_enc = encrypt(secret)
    await session.commit()
    return {**_row(dev), "script": build_script(dev, secret)}


@router.delete("/{router_id}")
async def remove(router_id: uuid.UUID, user: OperatorUser = Depends(owner_user),
                 session: AsyncSession = Depends(get_session)):
    dev = await session.get(NasDevice, router_id)
    if dev is None or dev.operator_id != user.operator_id:
        raise HTTPException(404)
    dev.is_active = False
    await session.commit()
    return {"ok": True}