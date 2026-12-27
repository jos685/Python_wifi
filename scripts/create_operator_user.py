import asyncio
import getpass
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Operator, OperatorUser
from app.security import hash_password


async def main(slug: str, email: str):
    password = getpass.getpass("Password (min 10 characters): ")
    if len(password) < 10:
        sys.exit("Password too short")
    async with SessionLocal() as s:
        op = (await s.execute(select(Operator).where(Operator.slug == slug))).scalar_one_or_none()
        if op is None:
            sys.exit(f"No operator with slug {slug}")
        s.add(OperatorUser(operator_id=op.id, email=email.strip().lower(),
                           password_hash=hash_password(password)))
        await s.commit()
    print("Created.")

asyncio.run(main(sys.argv[1], sys.argv[2]))