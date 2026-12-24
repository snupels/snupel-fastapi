import asyncio
from collections.abc import AsyncGenerator

from sqlalchemy import text

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from . import database_connect_args, database_url

engine = create_async_engine(
    database_url(), pool_pre_ping=True, connect_args=database_connect_args()
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def database_ready() -> bool:
    """Return whether the database answers a trivial query within a few seconds."""
    try:
        async with asyncio.timeout(3):
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
    except Exception:
        return False
    return True
