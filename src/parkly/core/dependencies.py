from parkly.core.database import db_manager


async def get_session():
    async with db_manager as session:
        yield session
