import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select
from sqlalchemy import func, or_, select

from app.config import settings
from app.models import OtpCode

logger = logging.getLogger("uvicorn.error")
OTP_TTL = 300        # 5 minutes
MAX_ATTEMPTS = 5     # wrong guesses per code
MAX_SENDS = 5        # codes per phone per 10 minutes


class OtpError(Exception):
    pass


def _hash(code: str, challenge_id) -> str:
    # keyed hash: a leaked database alone can't be used to recover 6-digit codes
    return hmac.new(settings.secret_key.encode(), f"{challenge_id}:{code}".encode(),
                    hashlib.sha256).hexdigest()


async def send_sms(phone: str, text: str) -> None:
    if settings.dev_print_otp:
        logger.warning("DEV SMS to %s: %s", phone, text)
        return
    base = ("https://api.sandbox.africastalking.com" if settings.at_env == "sandbox"
            else "https://api.africastalking.com")
    data = {"username": settings.at_username, "to": phone, "message": text}
    if settings.at_sender_id:
        data["from"] = settings.at_sender_id
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"{base}/version1/messaging", data=data,
                              headers={"apiKey": settings.at_api_key, "Accept": "application/json"})
    if r.status_code not in (200, 201):
        raise OtpError("Could not send the SMS. Try again shortly.")
    recipients = r.json().get("SMSMessageData", {}).get("Recipients", [])
    if not recipients or recipients[0].get("statusCode") not in (100, 101, 102):
        raise OtpError("The SMS was not accepted. Check the phone number.")


async def create_challenge(session: AsyncSession, purpose: str, destination: str,
                           user_id=None, payload=None) -> OtpCode:
    since = datetime.now(timezone.utc) - timedelta(minutes=10)
    cond = OtpCode.destination == destination
    if user_id is not None:
        cond = or_(cond, OtpCode.user_id == user_id)
    recent = (await session.execute(
        select(func.count()).select_from(OtpCode).where(cond, OtpCode.created_at > since)
    )).scalar_one()
    if recent >= MAX_SENDS:
        raise OtpError("Too many codes requested. Wait a few minutes and try again.")

    code = f"{secrets.randbelow(10**6):06d}"
    row = OtpCode(
        id=uuid.uuid4(), purpose=purpose, destination=destination, user_id=user_id,
        payload=payload, expires_at=datetime.now(timezone.utc) + timedelta(seconds=OTP_TTL),
    )
    row.code_hash = _hash(code, row.id)
    session.add(row)
    await session.flush()

    msg = f"Your WiFi platform code is {code}. It expires in 5 minutes."
    if "@" in destination:
        await send_email(destination, "Your login code", msg)
    else:
        await send_sms(destination, msg)
    return row


async def verify_challenge(session: AsyncSession, challenge_id, purpose: str, code: str) -> OtpCode:
    row = (await session.execute(
        select(OtpCode).where(OtpCode.id == challenge_id).with_for_update()
    )).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if (row is None or row.purpose != purpose or row.used_at is not None
            or row.expires_at < now or row.attempts >= MAX_ATTEMPTS):
        raise OtpError("Invalid or expired code")   # one message for every failure

    row.attempts += 1
    if not hmac.compare_digest(row.code_hash, _hash(code, row.id)):
        await session.commit()    # save the failed attempt before raising
        raise OtpError("Invalid or expired code")
    row.used_at = now
    return row

async def send_email(to: str, subject: str, text: str) -> None:
    if settings.dev_print_otp:
        logger.warning("DEV EMAIL to %s: %s", to, text)
        return
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={"from": settings.mail_from, "to": [to], "subject": subject, "text": text},
        )
    if r.status_code not in (200, 201):
        raise OtpError("Could not send the email. Try again shortly.")


def mask(dest: str) -> str:
    if "@" in dest:
        name, domain = dest.split("@", 1)
        return name[:2] + "***@" + domain
    return dest[:5] + "****" + dest[-3:]    