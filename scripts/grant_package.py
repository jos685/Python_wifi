import asyncio
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Customer, Operator, Package
from app.phone import normalize_ke_phone
from app.services import entitlements as ent_svc


async def main(slug: str, package_name: str, phone: str):
    msisdn = normalize_ke_phone(phone) or sys.exit("Bad phone")
    async with SessionLocal() as s:
        op = (await s.execute(select(Operator).where(Operator.slug == slug))).scalar_one_or_none() \
            or sys.exit("No such operator")
        pkg = (await s.execute(select(Package).where(
            Package.operator_id == op.id, Package.name == package_name))).scalar_one_or_none() \
            or sys.exit("No such package")
        cust = (await s.execute(select(Customer).where(Customer.phone_e164 == msisdn))).scalar_one_or_none()
        if cust is None:
            cust = Customer(phone_e164=msisdn)
            s.add(cust)
            await s.flush()
        await ent_svc.grant(s, cust.id, pkg.duration_seconds, "promo", pkg.id)
        await s.commit()
    print("Granted", pkg.name, "to", msisdn)

asyncio.run(main(*sys.argv[1:4]))