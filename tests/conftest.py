import httpx
import pytest
import pytest_asyncio

from parkly.core.settings import config
from parkly.main import app

INTEGRATION_FIXTURES = {"valhalla_url"}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if INTEGRATION_FIXTURES & set(item.fixturenames):  # pyright: ignore[reportAttributeAccessIssue]
            item.add_marker(pytest.mark.integration)


@pytest.fixture(autouse=True)
def setup_test_config():
    # Устанавливаем фиктивный API ключ для тестов моков
    original_key = config.dgis_api_key
    config.dgis_api_key = "test_2gis_secret_api_key_12345"
    yield
    config.dgis_api_key = original_key


@pytest_asyncio.fixture
async def async_client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
