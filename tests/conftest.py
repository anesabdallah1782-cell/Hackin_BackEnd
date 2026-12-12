"""Integration tests against a real PostgreSQL database (row locks, ON CONFLICT, triggers).

Set TEST_DATABASE_URL (default: postgresql+asyncpg://postgres:postgres@localhost:5432/eco_platform_test).
The schema is built by running the Alembic migrations, so they are tested too.
"""

import os

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/eco_platform_test"
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["EVENT_STATUS_SYNC_SECONDS"] = "0"
os.environ["ENVIRONMENT"] = "test"
os.environ["GEMINI_API_KEY"] = ""  # never call Google from tests (test_suggestions.py fakes the client)
os.environ["MEDIA_DIR"] = os.path.join(os.environ.get("TMPDIR", "/tmp"), "hackin-test-media")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-that-is-at-least-32-bytes-long")

from collections.abc import AsyncIterator  # noqa: E402
from datetime import timedelta  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.database import get_db  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.core.time import utcnow  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ActivityType, EnvironmentalEvent, EventStatus, User, UserRole  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "Passw0rd!"
_PASSWORD_HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    cfg.attributes["configure_logger"] = False
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.fixture
async def sessionmaker() -> AsyncIterator[async_sessionmaker]:
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    yield maker
    async with engine.begin() as conn:
        await conn.execute(
            text("TRUNCATE points_transactions, event_registrations, environmental_events, users CASCADE")
        )
    await engine.dispose()


@pytest.fixture
async def client(sessionmaker) -> AsyncIterator[AsyncClient]:
    async def _get_db():
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_db] = _get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/v1") as c:
        yield c
    app.dependency_overrides.clear()


class Factory:
    def __init__(self, sessionmaker: async_sessionmaker) -> None:
        self.sm = sessionmaker
        self._n = 0

    async def user(self, role: UserRole = UserRole.CITIZEN, wilaya: str = "Algiers", **kw) -> User:
        self._n += 1
        async with self.sm() as s:
            u = User(
                full_name=kw.pop("full_name", f"User {self._n}"),
                email=kw.pop("email", f"user{self._n}@example.com"),
                password_hash=_PASSWORD_HASH,
                role=role,
                wilaya=wilaya,
                **kw,
            )
            s.add(u)
            await s.commit()
            await s.refresh(u)
            return u

    async def admin(self) -> User:
        return await self.user(role=UserRole.PLATFORM_ADMIN)

    async def event(
        self, admin: User, *, starts_in_hours: float = 48, duration_hours: float = 3, **kw
    ) -> EnvironmentalEvent:
        start = utcnow() + timedelta(hours=starts_in_hours)
        defaults = dict(
            title="Test planting",
            description="",
            activity_type=ActivityType.TREE_PLANTING,
            wilaya="Algiers",
            latitude=36.75,
            longitude=3.06,
            start_at=start,
            end_at=start + timedelta(hours=duration_hours),
            max_participants=10,
            points_reward=50,
            provided_supplies=[],
            required_items=[],
            status=EventStatus.UPCOMING,
        )
        defaults.update(kw)
        async with self.sm() as s:
            e = EnvironmentalEvent(created_by_admin_id=admin.id, **defaults)
            s.add(e)
            await s.commit()
            await s.refresh(e)
            return e

    async def sql(self, statement: str, **params):
        async with self.sm() as s:
            result = await s.execute(text(statement), params)
            await s.commit()
            return result


@pytest.fixture
def factory(sessionmaker) -> Factory:
    return Factory(sessionmaker)


def auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role.value)}"}
