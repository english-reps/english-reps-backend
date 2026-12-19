import ssl
from collections.abc import AsyncIterator
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


def connection_args(database_url: str) -> dict[str, object]:
    # asyncpg's string verify-full/verify-ca modes expect ~/.postgresql/root.crt.
    # Managed Postgres uses publicly trusted certificates; keep verification
    # while using the system CA store in local and container environments.
    ssl_mode = dict(parse_qsl(urlsplit(database_url).query)).get("ssl")
    if ssl_mode == "verify-full":
        return {"ssl": ssl.create_default_context()}
    if ssl_mode == "verify-ca":
        context = ssl.create_default_context()
        context.check_hostname = False
        return {"ssl": context}
    return {}


def create_db_engine(database_url: str, *, pool_pre_ping: bool = False) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=pool_pre_ping,
        connect_args=connection_args(database_url),
    )


engine = create_db_engine(get_settings().database_url, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with Session() as session:
        yield session
