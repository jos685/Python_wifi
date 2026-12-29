#cookiers are created here and their life spans given

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import settings

#operator cokkie
COOKIE_NAME = "op_session"
MAX_AGE = 60 * 60 * 12   # 12 hours

#this are customers cookies and theri life span
CUST_COOKIE = "cust_session"
CUST_MAX_AGE= 60 * 60 * 24 * 30
_cust_serializer = URLSafeTimedSerializer(settings.secret_key, salt="customer-session")

_ph = PasswordHasher()
_serializer = URLSafeTimedSerializer(settings.secret_key, salt="operator-session")
_DUMMY_HASH = _ph.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    # Always do the same work, so response time doesn't reveal whether an email exists
    try:
        return _ph.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False

def make_customer_token(customer_id) -> str:
    return _cust_serializer.dumps(str(customer_id))


def read_customer_token(token: str) -> str | None:
    try:
        return _cust_serializer.loads(token, max_age=CUST_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None

def make_token(user_id) -> str:
    return _serializer.dumps(str(user_id))


def read_token(token: str) -> str | None:
    try:
        return _serializer.loads(token, max_age=MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None