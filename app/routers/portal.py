import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Operator, Package
from app.phone import normalize_ke_phone
from app.services import checkout
from app.services import payments as py_svc
from app.themes import FRESH_VARS, THEMES, get_theme


router = APIRouter(tags=["portal"])
templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")


def duration_label(seconds: int) -> str:
    if seconds >= 86400:
        return f"{seconds // 86400} day(s)"
    if seconds >= 3600:
        return f"{seconds // 3600} hour(s)"
    return f"{seconds // 60} min"


async def _operator(session: AsyncSession, slug: str) -> Operator:
    op = (await session.execute(select(Operator).where(Operator.slug == slug))).scalar_one_or_none()
    if op is None or op.status != "active":
        raise HTTPException(404, "Network not found")
    return op


async def _render(request, session, operator, mac=None, error=None, status_code=200,
                  notice=None, preview=None):
    rows = (await session.execute(
        select(Package)
        .where(Package.operator_id == operator.id, Package.active.is_(True))
        .order_by(Package.price_kes)
    )).scalars().all()
    packages = [{
        "id": p.id, "name": p.name, "price": p.price_kes,
        "duration": duration_label(p.duration_seconds),
        "speed": f"{p.speed_down_kbps // 1000} Mbps" if p.speed_down_kbps else None,
        "pausable": p.is_pausable,
    } for p in rows]

    theme = get_theme(preview if preview in THEMES else operator.theme)
    return templates.TemplateResponse(
        request, theme["template"],
        {"operator": operator, "packages": packages, "mac": mac or "",
         "error": error, "notice": notice, "theme": FRESH_VARS},
        status_code=status_code,
    )


@router.get("/w/{slug}", response_class=HTMLResponse)
async def portal(request: Request, slug: str, mac: str | None = Query(None),
                 theme: str | None = Query(None),
                 session: AsyncSession = Depends(get_session)):
    return await _render(request, session, await _operator(session, slug), mac, preview=theme)


@router.post("/w/{slug}/pay", response_class=HTMLResponse)
async def pay(request: Request, slug: str, package_id: uuid.UUID = Form(),
              phone: str = Form(), mac: str = Form(""),
              session: AsyncSession = Depends(get_session)):
    wants_json = "application/json" in request.headers.get("accept", "")
    operator = await _operator(session, slug)

    def fail(message: str, code: int):
        if wants_json:
            return JSONResponse({"error": message}, status_code=code)
        return None

    msisdn = normalize_ke_phone(phone)
    if msisdn is None:
        msg = "Enter a valid Safaricom number, e.g. 0712345678"
        return fail(msg, 422) or await _render(request, session, operator, mac, msg, 422)

    package = await session.get(Package, package_id)
    if package is None or package.operator_id != operator.id or not package.active:
        msg = "That package is not available"
        return fail(msg, 422) or await _render(request, session, operator, mac, msg, 422)

    order = await checkout.start_checkout(session, operator, package, msisdn, mac or None)
    if order.status == "failed":
        msg = "Could not start the payment. Please try again."
        return fail(msg, 502) or await _render(request, session, operator, mac, msg, 502)

    if wants_json:
        return JSONResponse({"order_id": str(order.id), "amount": order.amount_kes})
    return templates.TemplateResponse(
        request, "customer/waiting.html", {"operator": operator, "order": order, "slug": slug})


@router.post("/w/{slug}/redeem", response_class=HTMLResponse)
async def redeem(request: Request, slug: str, phone: str = Form(), code: str = Form(),
                 mac: str = Form(""), session: AsyncSession = Depends(get_session)):
    operator = await _operator(session, slug)
    msisdn = normalize_ke_phone(phone)
    payment = None
    if msisdn:
        payment = await pay_svc.find_for_redeem(session, "mpesa", code, msisdn)
        if payment is not None:
            package = await session.get(Package, payment.package_id)
            if package is None or package.operator_id != operator.id:
                payment = None
    if payment is None:
        return await _render(
            request, session, operator, mac,
            "We could not find that payment. Check the code and number, or try again in a minute.", 404)
    return await _render(request, session, operator, mac,
                         notice="Payment found. Your time is active and you will be reconnected.")