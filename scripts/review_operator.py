import asyncio
import sys

from sqlalchemy import select

from app.config import BASE_DIR, settings
from app.db import SessionLocal
from app.models import Operator, OperatorDocument, PaymentAccount


async def main(args):
    cmd = args[0]
    async with SessionLocal() as s:
        if cmd == "list":
            for o in (await s.execute(select(Operator).where(Operator.status == "in_review"))).scalars():
                print(o.slug, "|", o.name, "| submitted", o.submitted_at)
            return
        op = (await s.execute(select(Operator).where(Operator.slug == args[1]))).scalar_one_or_none()
        if op is None:
            sys.exit("No such operator")
        docs = (await s.execute(select(OperatorDocument).where(
            OperatorDocument.operator_id == op.id))).scalars().all()
        if cmd == "show":
            print(op.name, op.status, "ID:", op.id_number, "KRA:", op.kra_pin)
            for d in docs:
                print(" ", d.doc_type, d.status, BASE_DIR / settings.private_dir / d.file_path)
            acct = (await s.execute(select(PaymentAccount).where(
                PaymentAccount.operator_id == op.id))).scalar_one_or_none()
            print("payments:", f"{acct.kind} {acct.party_b}" if acct else "NOT SET UP")
        elif cmd == "approve":
            has_pay = (await s.execute(select(PaymentAccount.id).where(
                PaymentAccount.operator_id == op.id))).first() or op.use_platform_keys
            if not has_pay:
                sys.exit("Payments not set up. Refusing to approve.")
            for d in docs:
                d.status, d.note = "approved", None
            op.status, op.status_note = "active", None
        elif cmd == "reject":
            for d in docs:
                d.status, d.note = "rejected", args[2][:255]
            op.status, op.status_note = "rejected", args[2][:255]
        await s.commit()
        print("Done")

asyncio.run(main(sys.argv[1:]))