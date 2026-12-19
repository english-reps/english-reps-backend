import ssl
from collections.abc import AsyncIterator
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings


def connection_args(database_url: str) -> dict[str, object]:
    # asyncpg's string verify-full mode expects ~/.postgresql/root.crt.
    # Managed Postgres uses publicly trusted certificates; keep full verification
    # while using the system CA store in local and container environments.
    if dict(parse_qsl(urlsplit(database_url).query)).get("ssl") == "verify-full":
        return {"ssl": ssl.create_default_context()}
    return {}


engine = create_async_engine(
    get_settings().database_url,
    pool_pre_ping=True,
    connect_args=connection_args(get_settings().database_url),
)
Session = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with Session() as session:
        yield session
