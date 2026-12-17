import os

import httpx
import pytest
import pytest_asyncio
from pydantic import SecretStr

# Тесты не должны зависеть от личного .env разработчика
os.environ["DGIS__API_KEY"] = "test_key"

from parkly.core.settings import DgisConfig, PostgresConfig, Settings
from parkly.main import app

INTEGRATION_FIXTURES = {"valhalla_url"}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if INTEGRATION_FIXTURES & set(item.fixturenames):  # pyright: ignore[reportAttributeAccessIssue]
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        postgres=PostgresConfig(
            username="postgres",
            password=SecretStr("postgres"),
            host="localhost",
        ),
        dgis=DgisConfig(
            api_key=SecretStr("test_2gis_secret_api_key_12345"),
        ),
    )


@pytest_asyncio.fixture
async def async_client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
