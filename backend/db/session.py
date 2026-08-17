from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.core.config import POSTGRES_URL


def _to_async_dsn(url: str) -> str:
    """Normalize a Postgres DSN to the asyncpg driver pipecat/alembic configs commonly pass in."""
    if url.startswith("postgresql+asyncpg://"):
        return url
    if url.startswith("postgresql://"):
        return "postgresql+asyncpg://" + url[len("postgresql://") :]
    return url


engine = create_async_engine(_to_async_dsn(POSTGRES_URL), pool_pre_ping=True)

async_session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncSession:
    async with async_session_factory() as session:
        yield session
