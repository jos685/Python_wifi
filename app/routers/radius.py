from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas import RadiusAcctIn, RadiusAuthIn, RadiusAuthOut
from app.services import radius as svc

router = APIRouter(prefix="/radius", tags=["radius"])


def _attr(list_name: str, name: str, value):
    return {f"{list_name}:{name}": {"value": [value], "op": ":="}}


@router.post("/authorize", response_model=RadiusAuthOut)
async def authorize(data: RadiusAuthIn, session: AsyncSession = Depends(get_session)):
    return await svc.authorize(session, data.username, svc.normalize_mac(data.mac))


@router.post("/freeradius/authorize")
async def freeradius_authorize(
    data: RadiusAuthIn, session: AsyncSession = Depends(get_session)
):
    d = await svc.authorize(session, data.username, svc.normalize_mac(data.mac))

    if not d.accept:
        # 401 makes rlm_rest return "reject" to FreeRADIUS
        return JSONResponse(status_code=401, content={"reason": d.reason})

    body = {}
    body.update(_attr("control", "Auth-Type", "Accept"))  # DEV ONLY: skips password check
    body.update(_attr("reply", "Session-Timeout", d.session_timeout))
    body.update(_attr("reply", "Acct-Interim-Interval", d.interim_interval))
    if d.rate_limit:
        body.update(_attr("reply", "Mikrotik-Rate-Limit", d.rate_limit))
    return body


@router.post("/freeradius/accounting")
async def freeradius_accounting(
    data: RadiusAcctIn, session: AsyncSession = Depends(get_session)
):
    await svc.handle_accounting(
        session, data.acct_status_type,
        username=data.username, acct_session_id=data.acct_session_id,
        nas_id=data.nas_ip, mac=svc.normalize_mac(data.mac),
        acct_session_time=data.acct_session_time,
        bytes_in=data.bytes_in, bytes_out=data.bytes_out,
        terminate_cause=data.terminate_cause,
    )
    await session.commit()
    return {}