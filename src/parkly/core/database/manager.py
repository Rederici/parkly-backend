from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from parkly.core.settings import config


class DBManager:
    def __init__(self, url: str):
        self.engine = create_async_engine(
            url=url,
            echo=False,
        )
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    @asynccontextmanager
    async def connect(self):
        async with self.engine.begin() as connection:
            try:
                yield connection
                await connection.commit()
            except Exception:
                await connection.rollback()
                raise

    @asynccontextmanager
    async def session(self):
        async with self.session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise


db_manager = DBManager(url=config.DATABASE_URL_asyncpg)
