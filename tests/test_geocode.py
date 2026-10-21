import pytest
import respx
import httpx
from parkly.config import config


@pytest.mark.asyncio
@respx.mock
async def test_geocode_direct_success(async_client):
    mock_response = {
        "meta": {"code": 200},
        "result": {
            "total": 1,
            "items": [
                {
                    "id": "70000001087654399",
                    "name": "Красная площадь, 1",
                    "full_name": "Москва, Красная площадь, 1",
                    "address_name": "Красная площадь, 1",
                    "type": "building",
                    "point": {"lat": 55.7539, "lon": 37.6208},
                }
            ],
        },
    }

    route = respx.get(f"{config.dgis_api_base_url}/3.0/items/geocode").respond(
        status_code=200, json=mock_response
    )

    response = await async_client.get("/api/v1/geocode?q=Москва, Красная площадь 1")
    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 1
    item = data["items"][0]
    assert item["name"] == "Красная площадь, 1"
    assert item["full_name"] == "Москва, Красная площадь, 1"
    assert item["point"] == {"lat": 55.7539, "lon": 37.6208}

    assert route.called
    req = route.calls.last.request
    assert req.url.params["q"] == "Москва, Красная площадь 1"
    assert req.url.params["region_id"] == "32"
    assert req.url.params["key"] == config.dgis_api_key

    # Ключ не уходит наружу
    assert config.dgis_api_key not in response.text


@pytest.mark.asyncio
@respx.mock
async def test_geocode_direct_root_alias(async_client):
    respx.get(f"{config.dgis_api_base_url}/3.0/items/geocode").respond(
        status_code=200, json={"meta": {"code": 200}, "result": {"total": 0, "items": []}}
    )
    response = await async_client.get("/geocode?q=Тверская")
    assert response.status_code == 200


@pytest.mark.asyncio
@respx.mock
async def test_geocode_reverse_success(async_client):
    mock_response = {
        "meta": {"code": 200},
        "result": {
            "total": 1,
            "items": [
                {
                    "id": "70000001087654399",
                    "name": "Красная площадь, 1",
                    "full_name": "Москва, Красная площадь, 1",
                    "address_name": "Красная площадь, 1",
                    "type": "building",
                    "point": {"lat": 55.7539, "lon": 37.6208},
                }
            ],
        },
    }

    route = respx.get(f"{config.dgis_api_base_url}/3.0/items/geocode").respond(
        status_code=200, json=mock_response
    )

    response = await async_client.get("/api/v1/geocode?lat=55.7539&lon=37.6208")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["point"] == {"lat": 55.7539, "lon": 37.6208}

    req = route.calls.last.request
    assert req.url.params["lat"] == "55.7539"
    assert req.url.params["lon"] == "37.6208"


@pytest.mark.asyncio
@respx.mock
async def test_geocode_reverse_explicit_endpoint(async_client):
    mock_response = {
        "meta": {"code": 200},
        "result": {
            "total": 1,
            "items": [
                {
                    "id": "70000001087654399",
                    "name": "Красная площадь, 1",
                    "address_name": "Красная площадь, 1",
                    "point": {"lat": 55.7539, "lon": 37.6208},
                }
            ],
        },
    }

    respx.get(f"{config.dgis_api_base_url}/3.0/items/geocode").respond(
        status_code=200, json=mock_response
    )

    response = await async_client.get("/api/v1/geocode/reverse?lat=55.7539&lon=37.6208")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["name"] == "Красная площадь, 1"


@pytest.mark.asyncio
async def test_geocode_missing_parameters(async_client):
    response = await async_client.get("/api/v1/geocode")
    assert response.status_code == 400
    assert "Укажите параметр 'q'" in response.json()["detail"]


@pytest.mark.asyncio
@respx.mock
async def test_geocode_centroid_fallback(async_client):
    mock_response = {
        "meta": {"code": 200},
        "result": {
            "total": 1,
            "items": [
                {
                    "id": "123",
                    "name": "Здание с полигоном",
                    "geometry": {
                        "centroid": {"lat": 55.75, "lon": 37.61}
                    },
                }
            ],
        },
    }

    respx.get(f"{config.dgis_api_base_url}/3.0/items/geocode").respond(
        status_code=200, json=mock_response
    )

    response = await async_client.get("/api/v1/geocode?q=Здание")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["point"] == {"lat": 55.75, "lon": 37.61}


@pytest.mark.asyncio
@respx.mock
async def test_geocode_upstream_timeout(async_client):
    respx.get(f"{config.dgis_api_base_url}/3.0/items/geocode").mock(
        side_effect=httpx.TimeoutException("Connection timed out")
    )
    response = await async_client.get("/api/v1/geocode?q=Красная площадь")
    assert response.status_code == 504
    assert "timeout" in response.json()["detail"]


@pytest.mark.asyncio
@respx.mock
async def test_geocode_reverse_upstream_error(async_client):
    respx.get(f"{config.dgis_api_base_url}/3.0/items/geocode").respond(
        status_code=500, json={"meta": {"code": 500, "error": {"message": "Internal error"}}}
    )
    response = await async_client.get("/api/v1/geocode/reverse?lat=55.75&lon=37.61")
    assert response.status_code == 502
    assert "server error" in response.json()["detail"]
