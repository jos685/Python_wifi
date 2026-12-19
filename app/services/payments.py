import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Customer, Package, Payment
from app.services import entitlements as ent_svc


class PaymentError(Exception):
    pass


async def confirm_payment(
    session: AsyncSession,
    provider: str,
    provider_ref: str,
    phone: str,
    amount_kes: int,
    package_id: uuid.UUID,
    raw: dict,
) -> Payment:
    """Called when a provider confirms money arrived. Safe to call twice."""
    provider_ref = provider_ref.strip().upper()

    # Seen this receipt before? Return it, grant nothing new.
    existing = (await session.execute(
        select(Payment).where(
            Payment.provider == provider, Payment.provider_ref == provider_ref
        )
    )).scalar_one_or_none()
    if existing:
        return existing

    package = await session.get(Package, package_id)
    if package is None:
        raise PaymentError("Package not found")
    if amount_kes < package.price_kes:
        raise PaymentError("Amount paid is less than the package price")

    # Get or create the customer from the phone number
    customer = (await session.execute(
        select(Customer).where(Customer.phone_e164 == phone)
    )).scalar_one_or_none()
    if customer is None:
        customer = Customer(phone_e164=phone)
        session.add(customer)
        await session.flush()

    ent = await ent_svc.grant(
        session, customer.id, package.duration_seconds, "purchase", package.id
    )
    payment = Payment(
        provider=provider, provider_ref=provider_ref, customer_id=customer.id,
        package_id=package.id, entitlement_id=ent.id,
        amount_kes=amount_kes, raw_payload=raw,
    )
    session.add(payment)
    await session.flush()
    return payment


async def find_for_redeem(
    session: AsyncSession, provider: str, provider_ref: str, phone: str
) -> Payment | None:
    """Pasted code + phone must both match. Returns None if not found."""
    result = await session.execute(
        select(Payment, Customer)
        .join(Customer, Customer.id == Payment.customer_id)
        .where(
            Payment.provider == provider,
            Payment.provider_ref == provider_ref.strip().upper(),
            Customer.phone_e164 == phone,
        )
    )
    row = result.first()
    return row[0] if row else None