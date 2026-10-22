import pytest


@pytest.mark.asyncio
async def test_healthcheck(async_client):
    response = await async_client.post("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

    response_v1 = await async_client.post("/api/v1/health")
    assert response_v1.status_code == 200
    assert response_v1.json() == {"status": "ok"}
