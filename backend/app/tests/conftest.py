import os
import secrets
import sys
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

# Ensure test environment before loading settings/app
os.environ["ENVIRONMENT"] = "test"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import app.models  # noqa: F401 - ensure all ORM models are registered on Base.metadata
from app.core.security import get_password_hash
from app.core.rate_limiter import rate_limiter
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models.user import User, UserRole

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"

test_engine = create_async_engine(
    TEST_DB_URL,
    echo=False,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSessionLocal = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

TEST_ADMIN_EMAIL = "test_admin@sentinel.gov.in"
TEST_ADMIN_PASS = f"Adm!{secrets.token_hex(8)}9A"


@pytest_asyncio.fixture(scope="session", autouse=True)
async def prepare_database():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with TestSessionLocal() as session:
        admin = User(
            name="Test Security Admin",
            email=TEST_ADMIN_EMAIL,
            role=UserRole.ADMINISTRATOR.value,
            password_hash=get_password_hash(TEST_ADMIN_PASS),
            is_active=True,
        )
        session.add(admin)
        await session.commit()
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


async def override_get_db():
    async with TestSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


app.dependency_overrides[get_db] = override_get_db


@pytest_asyncio.fixture(autouse=True)
async def _reset_rate_limiter():
    """Reset in-memory rate-limiter state before each test so tests are isolated."""
    rate_limiter._buckets.clear()
    yield
    rate_limiter._buckets.clear()


@pytest_asyncio.fixture
async def db_session():
    async with TestSessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def admin_headers(client):
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASS},
    )
    assert res.status_code == 200
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
