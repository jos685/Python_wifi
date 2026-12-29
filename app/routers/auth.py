#authentication of the system 

import re
import secrets
import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta, timezone

from app import otp
from app.config import settings
from app.db import get_session
from app.deps import current_user
from app.models import Operator, OperatorUser, OtpCode
from app.phone import normalize_ke_phone
from app.ratelimit import login_limiter, otp_limiter
from app.security import COOKIE_NAME, MAX_AGE, hash_password, make_token, verify_password

router = APIRouter(prefix="/operator", tags=["operator-auth"])


def _cookie(response: Response, user_id) -> None:
    response.set_cookie(COOKIE_NAME, make_token(user_id), max_age=MAX_AGE,
                        httponly=True, samesite="lax", secure=settings.cookie_secure)

@router.post("/login")
async def login_start(
    request: Request,
    email: str = Form(),
    password: str = Form(),
    session: AsyncSession = Depends(get_session),
):
    email = email.strip().lower()
    key = f"{request.client.host if request.client else '-'}|{email}"
    if login_limiter.blocked(key):
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")

    user = (await session.execute(
        select(OperatorUser).where(OperatorUser.email == email)
    )).scalar_one_or_none()

    ok = verify_password(user.password_hash if user else None, password)
    if not ok or not user.is_active:
        login_limiter.fail(key)
        raise HTTPException(401, "Invalid email or password")

    if not user.phone_e164:
        raise HTTPException(400, "No phone number on file. Contact support.")

    try:
        ch = await otp.create_challenge(session, "login", user.phone_e164, user_id=user.id)
    except otp.OtpError as e:
        raise HTTPException(429, str(e))
    await session.commit()

    return {"challenge_id": str(ch.id), "phone_hint": otp.mask(user.phone_e164)}                        


@router.post("/login/resend")
async def login_resend(challenge_id: uuid.UUID = Form(), channel: str = Form("sms"),
                       session: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    old = await session.get(OtpCode, challenge_id)
    if (old is None or old.purpose != "login" or old.used_at is not None
            or old.user_id is None or old.created_at < now - timedelta(minutes=15)):
        raise HTTPException(400, "Please log in again")
    if (now - old.created_at).total_seconds() < 30:
        raise HTTPException(429, "Wait a few seconds before requesting another code")
    user = await session.get(OperatorUser, old.user_id)
    if user is None or not user.is_active:
        raise HTTPException(400, "Please log in again")
    dest = user.email if channel == "email" else user.phone_e164
    old.used_at = now            # the old code stops working
    try:
        ch = await otp.create_challenge(session, "login", dest, user_id=user.id)
    except otp.OtpError as e:
        raise HTTPException(429, str(e))
    await session.commit()
    return {"challenge_id": str(ch.id), "phone_hint": otp.mask(dest)}


@router.post("/login/verify")
async def login_verify(response: Response, challenge_id: uuid.UUID = Form(), code: str = Form(),
                       session: AsyncSession = Depends(get_session)):
    try:
        ch = await otp.verify_challenge(session, challenge_id, "login", code.strip())
    except otp.OtpError as e:
        raise HTTPException(401, str(e))
    user = await session.get(OperatorUser, ch.user_id)
    if user is None or not user.is_active:
        raise HTTPException(401, "Invalid or expired code")
    await session.commit()
    _cookie(response, user.id)
    return {"ok": True}


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "network"


async def _unique_slug(session: AsyncSession, name: str) -> str:
    base = _slugify(name)
    for i in range(6):
        candidate = base if i == 0 else f"{base}-{secrets.token_hex(2)}"
        taken = (await session.execute(
            select(Operator.id).where(Operator.slug == candidate))).first()
        if not taken:
            return candidate
    return f"{base}-{secrets.token_hex(4)}"


@router.post("/signup")
async def signup(business_name: str = Form(), email: str = Form(), phone: str = Form(),
                 password: str = Form(), session: AsyncSession = Depends(get_session)):
    name, email, msisdn = business_name.strip(), email.strip().lower(), normalize_ke_phone(phone)
    if not 2 <= len(name) <= 120:
        raise HTTPException(422, "Enter your business name")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 255:
        raise HTTPException(422, "Enter a valid email address")
    if msisdn is None:
        raise HTTPException(422, "Enter a valid Kenyan phone number")
    if len(password) < 10:
        raise HTTPException(422, "Password must be at least 10 characters")

    taken = (await session.execute(select(OperatorUser.id).where(
        (OperatorUser.email == email) | (OperatorUser.phone_e164 == msisdn)))).first()
    if taken:
        raise HTTPException(409, "An account with that email or phone already exists")

    try:
        ch = await otp.create_challenge(session, "signup", msisdn, payload={
            "business_name": name, "email": email, "phone": msisdn,
            "password_hash": hash_password(password)})
    except otp.OtpError as e:
        raise HTTPException(429, str(e))
    await session.commit()
    return {"challenge_id": str(ch.id), "phone_hint": otp.mask(msisdn)}


@router.post("/signup/verify")
async def signup_verify(response: Response, challenge_id: uuid.UUID = Form(), code: str = Form(),
                        session: AsyncSession = Depends(get_session)):
    try:
        ch = await otp.verify_challenge(session, challenge_id, "signup", code.strip())
    except otp.OtpError as e:
        raise HTTPException(401, str(e))
    p = ch.payload or {}
    try:
        op = Operator(name=p["business_name"], status="pending",
                      slug=await _unique_slug(session, p["business_name"]))
        session.add(op)
        await session.flush()
        user = OperatorUser(operator_id=op.id, email=p["email"], phone_e164=p["phone"],
                            phone_verified=True, password_hash=p["password_hash"], role="owner")
        session.add(user)
        await session.flush()
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "An account with that email or phone already exists")
    _cookie(response, user.id)
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/me")
async def me(user: OperatorUser = Depends(current_user)):
    return {"email": user.email, "operator_id": str(user.operator_id), "role": user.role}


@router.post("/forgot")
async def forgot(request: Request, email: str = Form(),
                 session: AsyncSession = Depends(get_session)):
    ip = request.client.host if request.client else "-"
    if otp_limiter.blocked(ip):
        raise HTTPException(429, "Too many requests. Try again later.")
    otp_limiter.fail(ip)

    user = (await session.execute(
        select(OperatorUser).where(OperatorUser.email == email.strip().lower())
    )).scalar_one_or_none()

    if user is None or not user.is_active or not user.phone_e164:
        # same shape of answer as success, with a throwaway id
        return {"challenge_id": str(uuid.uuid4()), "phone_hint": "your phone"}
    try:
        ch = await otp.create_challenge(session, "reset", user.phone_e164, user_id=user.id)
    except otp.OtpError as e:
        raise HTTPException(429, str(e))
    await session.commit()
    return {"challenge_id": str(ch.id), "phone_hint": otp.mask(user.phone_e164)}


@router.post("/forgot/verify")
async def forgot_verify(challenge_id: uuid.UUID = Form(), code: str = Form(),
                        password: str = Form(),
                        session: AsyncSession = Depends(get_session)):
    if len(password) < 10:
        raise HTTPException(422, "Password must be at least 10 characters")
    try:
        ch = await otp.verify_challenge(session, challenge_id, "reset", code.strip())
    except otp.OtpError as e:
        raise HTTPException(401, str(e))
    user = await session.get(OperatorUser, ch.user_id)
    if user is None or not user.is_active:
        raise HTTPException(401, "Invalid or expired code")
    user.password_hash = hash_password(password)
    await session.commit()
    return {"ok": True}