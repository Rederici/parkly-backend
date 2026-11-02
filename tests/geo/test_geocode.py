import pytest
import respx

from parkly.core.settings import Settings


@pytest.mark.asyncio
@respx.mock
async def test_geocode_direct(async_client, settings: Settings):
    """
    Прямое геокодирование: адрес переводится в географические координаты.
    """
    mock_2gis_response = {
        "meta": {"code": 200},
        "result": {
            "total": 1,
            "items": [
                {
                    "id": "70000001087654399",
                    "name": "Красная площадь, 1",
                    "full_name": "Москва, Красная площадь, 1",
                    "point": {"lat": 55.7539, "lon": 37.6208},
                }
            ],
        },
    }

    respx.get(f"{settings.dgis.api_base_url}/3.0/items/geocode").respond(status_code=200, json=mock_2gis_response)

    response = await async_client.get("/api/v1/geocode?q=Москва, Красная площадь 1")
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["name"] == "Красная площадь, 1"
    assert data["items"][0]["point"] == {"lat": 55.7539, "lon": 37.6208}


@pytest.mark.asyncio
@respx.mock
async def test_geocode_reverse(async_client, settings: Settings):
    """
    Обратное геокодирование: по координатам точки получаем читаемый адрес.
    """
    mock_2gis_response = {
        "meta": {"code": 200},
        "result": {
            "total": 1,
            "items": [
                {
                    "name": "Красная площадь, 1",
                    "full_name": "Москва, Красная площадь, 1",
                    "point": {"lat": 55.7539, "lon": 37.6208},
                }
            ],
        },
    }

    respx.get(f"{settings.dgis.api_base_url}/3.0/items/geocode").respond(status_code=200, json=mock_2gis_response)

    response = await async_client.get("/api/v1/geocode?lat=55.7539&lon=37.6208")
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["name"] == "Красная площадь, 1"
