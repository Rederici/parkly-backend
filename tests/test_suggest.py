import pytest
import respx
import httpx
from parkly.config import config


@pytest.mark.asyncio
@respx.mock
async def test_suggest_success(async_client):
    mock_response = {
        "meta": {"code": 200},
        "result": {
            "total": 2,
            "items": [
                {
                    "id": "70000001087654321",
                    "name": "ул. Тверская, 1",
                    "full_name": "Москва, ул. Тверская, 1",
                    "address_name": "ул. Тверская, 1",
                    "type": "building",
                    "point": {"lat": 55.7559, "lon": 37.6175},
                },
                {
                    "id": "70000001087654322",
                    "name": "Тверская улица",
                    "full_name": "Москва, Тверская улица",
                    "address_name": "Тверская улица",
                    "type": "street",
                },
            ],
        },
    }

    route = respx.get(f"{config.dgis_api_base_url}/3.0/suggests").respond(
        status_code=200, json=mock_response
    )

    response = await async_client.get("/api/v1/suggest?q=Тверская")
    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 2
    assert len(data["items"]) == 2

    item1 = data["items"][0]
    assert item1["id"] == "70000001087654321"
    assert item1["title"] == "ул. Тверская, 1"
    assert item1["subtitle"] == "Москва, ул. Тверская, 1"
    assert item1["type"] == "building"
    assert item1["point"] == {"lat": 55.7559, "lon": 37.6175}

    item2 = data["items"][1]
    assert item2["title"] == "Тверская улица"
    assert item2["point"] is None

    assert route.called
    req = route.calls.last.request
    assert req.url.params["q"] == "Тверская"
    assert req.url.params["region_id"] == "32"
    assert req.url.params["key"] == config.dgis_api_key

    # Ключ не попадает в тело ответа
    assert config.dgis_api_key not in response.text


@pytest.mark.asyncio
@respx.mock
async def test_suggest_root_alias(async_client):
    # Проверка работы без префикса /api/v1
    respx.get(f"{config.dgis_api_base_url}/3.0/suggests").respond(
        status_code=200,
        json={"meta": {"code": 200}, "result": {"total": 0, "items": []}},
    )
    response = await async_client.get("/suggest?q=Арбат")
    assert response.status_code == 200


@pytest.mark.asyncio
@respx.mock
async def test_suggest_ambiguous_query_custom_limit(async_client):
    mock_items = [
        {
            "id": f"70000000{i}",
            "name": f"Ленинский проспект, {i}",
            "full_name": f"Москва, Ленинский проспект, {i}",
            "type": "building",
            "point": {"lat": 55.70 + i * 0.01, "lon": 37.58 + i * 0.01},
        }
        for i in range(1, 6)
    ]

    respx.get(f"{config.dgis_api_base_url}/3.0/suggests").respond(
        status_code=200,
        json={"meta": {"code": 200}, "result": {"total": 5, "items": mock_items}},
    )

    response = await async_client.get("/api/v1/suggest?q=Ленинский&limit=5")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 5
    assert len(data["items"]) == 5
    assert all(item["point"] is not None for item in data["items"])


@pytest.mark.asyncio
async def test_suggest_empty_query(async_client):
    response = await async_client.get("/api/v1/suggest?q=   ")
    assert response.status_code == 200
    data = response.json()
    assert data["items"] == []
    assert data["total"] == 0


@pytest.mark.asyncio
@respx.mock
async def test_suggest_404_empty_results(async_client):
    respx.get(f"{config.dgis_api_base_url}/3.0/suggests").respond(
        status_code=404, json={"meta": {"code": 404, "error": {"message": "Not found"}}}
    )

    response = await async_client.get("/api/v1/suggest?q=НесуществующееМесто123456")
    assert response.status_code == 200
    data = response.json()
    assert data["items"] == []
    assert data["total"] == 0


@pytest.mark.asyncio
@respx.mock
async def test_suggest_upstream_auth_failure(async_client):
    respx.get(f"{config.dgis_api_base_url}/3.0/suggests").respond(
        status_code=403, json={"meta": {"code": 403, "error": {"message": "Forbidden"}}}
    )

    response = await async_client.get("/api/v1/suggest?q=Кремль")
    assert response.status_code == 502
    assert "authorization failure" in response.json()["detail"]


@pytest.mark.asyncio
@respx.mock
async def test_suggest_upstream_timeout(async_client):
    respx.get(f"{config.dgis_api_base_url}/3.0/suggests").mock(
        side_effect=httpx.TimeoutException("Connection timed out")
    )

    response = await async_client.get("/api/v1/suggest?q=Кремль")
    assert response.status_code == 504
    assert "timeout" in response.json()["detail"]


@pytest.mark.asyncio
async def test_suggest_missing_api_key_on_server(async_client):
    config.dgis_api_key = ""
    response = await async_client.get("/api/v1/suggest?q=Москва")
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]
