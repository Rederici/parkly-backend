import httpx
import pytest
import pytest_asyncio

from parkly.config import config
from parkly.main import app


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
