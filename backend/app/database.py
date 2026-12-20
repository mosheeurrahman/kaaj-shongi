from contextlib import asynccontextmanager

from asyncpg import CannotConnectNowError, PostgresConnectionError, TooManyConnectionsError
from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy.exc import DBAPIError, TimeoutError as PoolTimeout
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker,
)
from app.config import settings


# Keep the pool ping and standalone reads out of explicit transactions.
# Both engines share the same pool. All normal sessions still use transactions.
_read_engine = create_async_engine(
    settings.database_url,
    echo=False,
    hide_parameters=True,
    pool_pre_ping=True,
    pool_use_lifo=True,
    isolation_level="AUTOCOMMIT",
    pool_timeout=8,
    connect_args={"timeout": 15},
)

engine = _read_engine.execution_options(isolation_level="READ COMMITTED")

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class DatabaseUnavailable(Exception):
    pass


@event.listens_for(_read_engine.sync_engine, "do_connect")
def connect(dialect, connection_record, args, kwargs):
    # Scope network errors to opening a database connection, not other services.
    try:
        return dialect.connect(*args, **kwargs)
    except (OSError, PostgresConnectionError, CannotConnectNowError, TooManyConnectionsError) as exc:
        raise DatabaseUnavailable from exc


def database_unavailable(exc):
    return isinstance(exc, (DatabaseUnavailable, PoolTimeout)) or (
        isinstance(exc, DBAPIError) and exc.connection_invalidated
    )


@asynccontextmanager
async def _session(bind):
    try:
        async with AsyncSessionLocal(bind=bind) as session:
            yield session
    except (DatabaseUnavailable, PoolTimeout, DBAPIError) as exc:
        if not database_unavailable(exc):
            raise
        raise HTTPException(
            503, "Database temporarily unavailable. Please try again later.",
            headers={"Retry-After": "10"},
        ) from exc


async def get_db():
    async with _session(engine) as session:
        yield session


async def get_read_db():
    """For independent SELECTs only. Never use for writes or row locks."""
    async with _session(_read_engine) as session:
        yield session
