import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.crypto import decrypt, encrypt
from app.db import get_session
from app.deps import owner_user
from app.models import OperatorUser, PaymentAccount
from app.payments import mpesa

router = APIRouter(prefix="/operator/payments", tags=["operator-payments"])


class PaymentIn(BaseModel):
    kind: Literal["till", "paybill"]
    shortcode: str = Field(pattern=r"^\d{5,7}$")          # store number (till) or paybill
    till_number: str | None = Field(default=None, pattern=r"^\d{5,7}$")
    consumer_key: str = Field(min_length=8, max_length=200)
    consumer_secret: str = Field(min_length=8, max_length=200)
    passkey: str = Field(min_length=8, max_length=300)


async def _mine(user, session):
    return (await session.execute(
        select(PaymentAccount).where(PaymentAccount.operator_id == user.operator_id)
    )).scalar_one_or_none()


@router.get("")
async def get_account(user: OperatorUser = Depends(owner_user),
                      session: AsyncSession = Depends(get_session)):
    a = await _mine(user, session)
    if a is None:
        return {"configured": False}
    return {"configured": True, "kind": a.kind, "shortcode": a.shortcode,
            "till_number": a.party_b if a.kind == "till" else None,
            "key_hint": "••••" + decrypt(a.consumer_key_enc)[-4:], "is_active": a.is_active}


@router.put("")
async def save_account(data: PaymentIn, user: OperatorUser = Depends(owner_user),
                       session: AsyncSession = Depends(get_session)):
    if data.kind == "till" and not data.till_number:
        raise HTTPException(422, "Enter your till number")
    party_b = data.till_number if data.kind == "till" else data.shortcode
    ttype = "CustomerBuyGoodsOnline" if data.kind == "till" else "CustomerPayBillOnline"

    creds = mpesa.Creds(settings.mpesa_env, data.consumer_key.strip(), data.consumer_secret.strip(),
                        data.shortcode, party_b, data.passkey.strip(), ttype, "")
    try:
        await mpesa.check_credentials(creds)
    except Exception:
        raise HTTPException(422, "Safaricom did not accept these keys. Check them, and that they "
                                 "belong to a live (production) app.")

    a = await _mine(user, session)
    if a is None:
        a = PaymentAccount(operator_id=user.operator_id, callback_token=secrets.token_urlsafe(32))
        session.add(a)
    a.kind, a.shortcode, a.party_b, a.transaction_type = data.kind, data.shortcode, party_b, ttype
    a.consumer_key_enc = encrypt(creds.consumer_key)
    a.consumer_secret_enc = encrypt(creds.consumer_secret)
    a.passkey_enc = encrypt(creds.passkey)
    a.is_active = True
    await session.commit()
    mpesa.forget_tokens()
    return {"ok": True}