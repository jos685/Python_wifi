import base64
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app.config import settings

BASE_URLS = {
    "sandbox": "https://sandbox.safaricom.co.ke",
    "production": "https://api.safaricom.co.ke",
}


class MpesaError(Exception):
    pass


def _base() -> str:
    return BASE_URLS[settings.mpesa_env]


async def _get_token(client: httpx.AsyncClient) -> str:
    r = await client.get(
        f"{_base()}/oauth/v1/generate",
        params={"grant_type": "client_credentials"},
        auth=(settings.mpesa_consumer_key, settings.mpesa_consumer_secret),
    )
    if r.status_code != 200:
        raise MpesaError(f"Could not get Daraja token ({r.status_code})")
    return r.json()["access_token"]


async def stk_push(phone_e164: str, amount: int, reference: str, description: str) -> dict:
    timestamp = datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(
        f"{settings.mpesa_shortcode}{settings.mpesa_passkey}{timestamp}".encode()
    ).decode()
    msisdn = phone_e164.lstrip("+")  # Daraja wants 2547XXXXXXXX

    body = {
        "BusinessShortCode": settings.mpesa_shortcode,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": settings.mpesa_transaction_type,
        "PartyB": settings.mpesa_party_b or settings.mpesa_shortcode,
        "Amount": amount,
        "PartyA": msisdn,
        "PhoneNumber": msisdn,
        "CallBackURL": f"{settings.mpesa_callback_base_url}/payments/mpesa/callback/{settings.mpesa_callback_secret}",
        "AccountReference": reference[:12],
        "TransactionDesc": description[:13],
    }
    
    import logging
    logging.getLogger("uvicorn.error").warning(
        "STK CallBackURL host = %s", settings.mpesa_callback_base_url
    )

    async with httpx.AsyncClient(timeout=20) as client:
        token = await _get_token(client)
        r = await client.post(
            f"{_base()}/mpesa/stkpush/v1/processrequest",
            json=body,
            headers={"Authorization": f"Bearer {token}"},
        )
    data = r.json() if r.content else {}
    if r.status_code != 200 or data.get("ResponseCode") != "0":
        raise MpesaError(data.get("errorMessage") or data.get("ResponseDescription") or "STK push failed")
    return data  # contains CheckoutRequestID and MerchantRequestID


async def stk_query(checkout_request_id: str) -> dict:
    timestamp = datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(
        f"{settings.mpesa_shortcode}{settings.mpesa_passkey}{timestamp}".encode()
    ).decode()
    body = {
        "BusinessShortCode": settings.mpesa_shortcode,
        "Password": password,
        "Timestamp": timestamp,
        "CheckoutRequestID": checkout_request_id,
    }
    async with httpx.AsyncClient(timeout=15) as client:
        token = await _get_token(client)
        r = await client.post(
            f"{_base()}/mpesa/stkpushquery/v1/query",
            json=body,
            headers={"Authorization": f"Bearer {token}"},
        )
    return r.json() if r.content else {}    