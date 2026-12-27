import hashlib
import os
import secrets
import sys
import tempfile
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_REPO_ROOT = os.path.abspath(os.path.join(_BACKEND_DIR, ".."))
_PROTECTED_DB_PATHS = (
    os.path.join(_BACKEND_DIR, "sentinel.db"),
    os.path.join(_REPO_ROOT, "sentinel.db"),
)


def _sha256_if_exists(path: str) -> str | None:
    if not os.path.isfile(path):
        return None
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# Phase D.1: Force isolated disposable database and storage directories BEFORE importing app modules,
# so neither get_db nor direct AsyncSessionLocal() calls can ever write into backend/sentinel.db.
_PREV_ENV = {
    k: os.environ.get(k)
    for k in ("ENVIRONMENT", "DATABASE_URL", "STORAGE_DIR", "DERIVED_DIR", "REPORTS_DIR")
}
_TEST_TMP_DIR = tempfile.TemporaryDirectory(prefix="sentinel_pytest_")
_TEST_DB_FILE = os.path.join(_TEST_TMP_DIR.name, "session_isolation.sqlite").replace("\\", "/")
_TEST_STORAGE_DIR = os.path.join(_TEST_TMP_DIR.name, "storage")
_TEST_DERIVED_DIR = os.path.join(_TEST_TMP_DIR.name, "derived")
_TEST_REPORTS_DIR = os.path.join(_TEST_TMP_DIR.name, "reports")
for _d in (_TEST_STORAGE_DIR, _TEST_DERIVED_DIR, _TEST_REPORTS_DIR):
    os.makedirs(_d, exist_ok=True)

_INITIAL_PROTECTED_HASHES = {p: _sha256_if_exists(p) for p in _PROTECTED_DB_PATHS}

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DB_FILE}"
os.environ["STORAGE_DIR"] = _TEST_STORAGE_DIR
os.environ["DERIVED_DIR"] = _TEST_DERIVED_DIR
os.environ["REPORTS_DIR"] = _TEST_REPORTS_DIR
sys.path.insert(0, _BACKEND_DIR)

import app.models  # noqa: E402,F401 - ensure all ORM models are registered on Base.metadata
from app.core.security import get_password_hash  # noqa: E402
from app.core.rate_limiter import rate_limiter  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import engine as app_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.tests.auth_test_helpers import (  # noqa: E402
    SENT_TEST_EMAILS,
    clear_test_email_adapter,
    install_test_email_adapter,
    login_with_email_otp,
)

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
    # Initialize schema on both the per-session in-memory engine AND the app-level temp SQLite DB
    # (so even a test that bypasses dependency_overrides hits a disposable temp file, never sentinel.db).
    async with app_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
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
    try:
        yield
    finally:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
        await app_engine.dispose()

        # Session-end safety assertion: protected SQLite databases must remain byte-identical.
        for path, initial_hash in _INITIAL_PROTECTED_HASHES.items():
            current_hash = _sha256_if_exists(path)
            assert current_hash == initial_hash, (
                f"SAFETY VIOLATION: Protected database {path} was modified during pytest "
                f"(before={initial_hash}, after={current_hash})."
            )

        for key, prev_val in _PREV_ENV.items():
            if prev_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev_val
        _TEST_TMP_DIR.cleanup()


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
    """Reset in-memory rate-limiter state and test email outbox before each test."""
    rate_limiter._buckets.clear()
    SENT_TEST_EMAILS.clear()
    install_test_email_adapter()
    yield
    clear_test_email_adapter()
    rate_limiter._buckets.clear()


@pytest_asyncio.fixture
async def test_email_outbox():
    SENT_TEST_EMAILS.clear()
    return SENT_TEST_EMAILS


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
    res = await login_with_email_otp(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASS)
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
