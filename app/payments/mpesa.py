import base64
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app.config import settings

logger = logging.getLogger("uvicorn.error")
BASE_URLS = {"sandbox": "https://sandbox.safaricom.co.ke", "production": "https://api.safaricom.co.ke"}


class MpesaError(Exception):
    pass


@dataclass(frozen=True)
class Creds:
    env: str
    consumer_key: str
    consumer_secret: str
    shortcode: str
    party_b: str
    passkey: str
    transaction_type: str
    callback_url: str


def platform_creds() -> Creds:
    return Creds(
        settings.mpesa_env, settings.mpesa_consumer_key, settings.mpesa_consumer_secret,
        settings.mpesa_shortcode, settings.mpesa_party_b or settings.mpesa_shortcode,
        settings.mpesa_passkey, settings.mpesa_transaction_type,
        f"{settings.mpesa_callback_base_url}/payments/mpesa/callback/{settings.mpesa_callback_secret}",
    )


_tokens: dict[tuple[str, str], tuple[str, float]] = {}


def forget_tokens() -> None:
    _tokens.clear()


async def get_token(client: httpx.AsyncClient, c: Creds, force: bool = False) -> str:
    key = (c.env, c.consumer_key)
    cached = _tokens.get(key)
    if cached and not force and time.time() < cached[1]:
        return cached[0]
    r = await client.get(
        f"{BASE_URLS[c.env]}/oauth/v1/generate",
        params={"grant_type": "client_credentials"},
        auth=(c.consumer_key, c.consumer_secret),
    )
    if r.status_code != 200:
        raise MpesaError(f"Could not get Daraja token ({r.status_code})")
    data = r.json()
    _tokens[key] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)) - 60)
    return _tokens[key][0]


async def check_credentials(c: Creds) -> None:
    async with httpx.AsyncClient(timeout=15) as client:
        await get_token(client, c, force=True)


def _password(c: Creds) -> tuple[str, str]:
    ts = datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S")
    return base64.b64encode(f"{c.shortcode}{c.passkey}{ts}".encode()).decode(), ts


async def stk_push(c: Creds, phone_e164: str, amount: int, reference: str, description: str) -> dict:
    password, ts = _password(c)
    msisdn = phone_e164.lstrip("+")
    body = {
        "BusinessShortCode": c.shortcode, "Password": password, "Timestamp": ts,
        "TransactionType": c.transaction_type, "PartyB": c.party_b, "Amount": amount,
        "PartyA": msisdn, "PhoneNumber": msisdn, "CallBackURL": c.callback_url,
        "AccountReference": reference[:12], "TransactionDesc": description[:13],
    }
    async with httpx.AsyncClient(timeout=20) as client:
        token = await get_token(client, c)
        r = await client.post(f"{BASE_URLS[c.env]}/mpesa/stkpush/v1/processrequest",
                              json=body, headers={"Authorization": f"Bearer {token}"})
    data = r.json() if r.content else {}
    if r.status_code != 200 or data.get("ResponseCode") != "0":
        raise MpesaError(data.get("errorMessage") or data.get("ResponseDescription") or "STK push failed")
    return data


async def stk_query(c: Creds, checkout_request_id: str) -> dict:
    password, ts = _password(c)
    body = {"BusinessShortCode": c.shortcode, "Password": password, "Timestamp": ts,
            "CheckoutRequestID": checkout_request_id}
    async with httpx.AsyncClient(timeout=15) as client:
        token = await get_token(client, c)
        r = await client.post(f"{BASE_URLS[c.env]}/mpesa/stkpushquery/v1/query",
                              json=body, headers={"Authorization": f"Bearer {token}"})
    return r.json() if r.content else {}