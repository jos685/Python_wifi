import asyncio
import os
import sys

from sqlalchemy import select

from app.crypto import decrypt
from app.db import SessionLocal
from app.models import NasDevice


async def main(path: str):
    async with SessionLocal() as s:
        rows = (await s.execute(select(NasDevice).where(NasDevice.is_active.is_(True)))).scalars().all()
    text = "\n".join(
        f'client {d.nas_identifier} {{\n    ipaddr = {d.nas_ip}\n    secret = "{decrypt(d.secret_enc)}"\n}}\n'
        for d in rows)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # secrets: owner only
    with os.fdopen(fd, "w") as f:
        f.write(text)
    print(f"Wrote {len(rows)} clients")

asyncio.run(main(sys.argv[1]))