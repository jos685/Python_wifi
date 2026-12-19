#this file has db details of how ourr tests will use the db but strictly the test
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.models import Base, Customer, Operator, Package

# Same server and user as dev, but a different database name
TEST_DB_URL = settings.database_url.rsplit("/", 1)[0] + "/wifi_platform_test"


@pytest_asyncio.fixture
async def session():

    # Safety belt: refuse to run if this ever points at a non-test database
    assert TEST_DB_URL.endswith("_test"), "Tests must use the test database!"

    engine = create_async_engine(TEST_DB_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)    # start clean
        await conn.run_sync(Base.metadata.create_all)  # build tables from models

    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        yield s                                         # the test runs here

    await engine.dispose()


@pytest_asyncio.fixture
async def customer(session):
    c = Customer(phone_e164="+254712345678")
    session.add(c)
    await session.commit()
    return c


@pytest_asyncio.fixture
async def operator(session):
    op = Operator(name="Test Network")
    session.add(op)
    await session.commit()
    return op


@pytest_asyncio.fixture
async def non_pausable_package(session, operator):
    pkg = Package(
        operator_id=operator.id,   # the operator's id fills this in
        name="Day Pass",
        price_kes=80,
        duration_seconds=86400,
        is_pausable=False,
    )
    session.add(pkg)
    await session.commit()
    return pkg
