#this is the person purchasing the wifi package offered by operator

import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import otp
from app.config import settings
from app.db import get_session
from app.deps import current_customer
from app.models import Customer, Entitlement, Package
from app.phone import normalize_ke_phone
from app.ratelimit import otp_limiter
from app.security import CUST_COOKIE, CUST_MAX_AGE, make_customer_token
from app.services import entitlements as ent_svc
from app.services import radius as radius_svc

router = APIRouter(prefix="/account", tags=["customer-account"])
templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")


# ---------- pages ----------
@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request, "customer/account_login.html", {})


@router.get("", response_class=HTMLResponse)
async def home(request: Request, session: AsyncSession = Depends(get_session)):
    try:
        await current_customer(request, session)
    except HTTPException:
        return RedirectResponse("/account/login", status_code=303)
    return templates.TemplateResponse(request, "customer/account_home.html", {})


# ---------- login / signup (same flow) ----------
@router.post("/start")
async def start(request: Request, phone: str = Form(),
                session: AsyncSession = Depends(get_session)):
    ip = request.client.host if request.client else "-"
    if otp_limiter.blocked(ip):
        raise HTTPException(429, "Too many requests. Try again later.")
    otp_limiter.fail(ip)
    msisdn = normalize_ke_phone(phone)
    if msisdn is None:
        raise HTTPException(422, "Enter a valid Kenyan phone number")
    try:
        ch = await otp.create_challenge(session, "cust_login", msisdn)
    except otp.OtpError as e:
        raise HTTPException(429, str(e))
    await session.commit()
    return {"challenge_id": str(ch.id), "phone_hint": otp.mask(msisdn)}


@router.post("/verify")
async def verify(response: Response, challenge_id: uuid.UUID = Form(), code: str = Form(),
                 session: AsyncSession = Depends(get_session)):
    try:
        ch = await otp.verify_challenge(session, challenge_id, "cust_login", code.strip())
    except otp.OtpError as e:
        raise HTTPException(401, str(e))

    async def find():
        return (await session.execute(
            select(Customer).where(Customer.phone_e164 == ch.destination))).scalar_one_or_none()

    customer = await find()
    if customer is None:
        customer = Customer(phone_e164=ch.destination)
        session.add(customer)
    if customer.verified_at is None:
        customer.verified_at = datetime.now(timezone.utc)
    try:
        await session.commit()
    except IntegrityError:            # created at the same moment by a payment callback
        await session.rollback()
        customer = await find()
        if customer is None:
            raise HTTPException(409, "Please try again")
        customer.verified_at = customer.verified_at or datetime.now(timezone.utc)
        await session.commit()

    response.set_cookie(CUST_COOKIE, make_customer_token(customer.id), max_age=CUST_MAX_AGE,
                        httponly=True, samesite="lax", secure=settings.cookie_secure)
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(CUST_COOKIE)
    return {"ok": True}


# ---------- data and pause / resume ----------
@router.get("/api/me")
async def me(customer: Customer = Depends(current_customer),
             session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(
        select(Entitlement, Package)
        .outerjoin(Package, Package.id == Entitlement.package_id)
        .where(Entitlement.customer_id == customer.id)
        .order_by(Entitlement.created_at.desc())
    )).all()
    return {
        "phone": otp.mask(customer.phone_e164),
        "entitlements": [{
            "id": str(e.id),
            "title": p.name if p else {"promo": "Free minutes", "ad": "Ad reward",
                                       "gift": "Gift"}.get(e.source, "WiFi time"),
            "state": e.state, "seconds_total": e.seconds_total,
            "seconds_remaining": e.seconds_remaining,
            "expires_at": e.expires_at.isoformat(),
            "pause_expires_at": e.pause_expires_at.isoformat() if e.pause_expires_at else None,
            "can_pause": e.state == "active" and (p is None or p.is_pausable),
            "can_resume": e.state == "paused",
        } for e, p in rows],
    }


async def _owned(session: AsyncSession, customer: Customer, entitlement_id: uuid.UUID):
    ent = await session.get(Entitlement, entitlement_id)
    if ent is None or ent.customer_id != customer.id:
        raise HTTPException(404, "Not found")      # 404, so ids of other people's time aren't revealed
    return ent


@router.post("/api/entitlements/{entitlement_id}/pause")
async def pause(entitlement_id: uuid.UUID, customer: Customer = Depends(current_customer),
                session: AsyncSession = Depends(get_session)):
    await _owned(session, customer, entitlement_id)
    # Until the router can be told to disconnect someone (CoA), pausing while online would
    # let them keep browsing for free. So we ask them to disconnect first.
    if await radius_svc._open_session(session, customer.id, datetime.now(timezone.utc)):
        raise HTTPException(409, "You are connected to the WiFi right now. "
                                 "Log out of the hotspot first, then pause.")
    try:
        await ent_svc.pause(session, entitlement_id)
        await session.commit()
    except ent_svc.EntitlementError as e:
        await session.rollback()
        raise HTTPException(409, str(e))
    return {"ok": True}


@router.post("/api/entitlements/{entitlement_id}/resume")
async def resume(entitlement_id: uuid.UUID, customer: Customer = Depends(current_customer),
                 session: AsyncSession = Depends(get_session)):
    await _owned(session, customer, entitlement_id)
    try:
        await ent_svc.resume(session, entitlement_id)
        await session.commit()
    except ent_svc.EntitlementError as e:
        await session.rollback()
        raise HTTPException(409, str(e))
    return {"ok": True}