from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from .database.manager import DBManager
from .settings import Settings


async def get_settings() -> Settings:
    return Settings.load()


type SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_database_manager(settings: SettingsDep) -> DBManager:
    return DBManager(settings.postgres.get_url())


type DBManagerDep = Annotated[DBManager, Depends(get_database_manager)]


async def get_session(db_manager: DBManagerDep):
    async with db_manager.session() as session:
        yield session


type SqlAlchemySessionDep = Annotated[AsyncSession, Depends(get_session)]
