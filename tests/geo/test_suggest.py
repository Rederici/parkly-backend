import pytest
import respx

from parkly.core.settings import Settings


@pytest.mark.asyncio
@respx.mock
async def test_suggest_success(async_client, settings: Settings):
    """
    Проверка успешного автодополнения адреса:
    1. 2GIS возвращает подсказки с координатами.
    2. В запросе к 2GIS передаётся region_id=32 (Москва).
    3. Секретный API-ключ не утекает в тело ответа клиенту.
    """
    # Фиктивный ответ, который якобы вернул сервер 2GIS
    mock_2gis_response = {
        "meta": {"code": 200},
        "result": {
            "total": 1,
            "items": [
                {
                    "id": "70000001087654321",
                    "name": "ул. Тверская, 1",
                    "full_name": "Москва, ул. Тверская, 1",
                    "type": "building",
                    "point": {"lat": 55.7559, "lon": 37.6175},
                }
            ],
        },
    }

    # Перехватываем HTTP-запрос к 2GIS и отдаём наш фиктивный ответ
    route = respx.get(f"{settings.dgis.api_base_url}/3.0/suggests").respond(status_code=200, json=mock_2gis_response)

    # Делаем реальный запрос к нашему FastAPI-эндпоинту
    response = await async_client.get("/api/v1/suggest?q=Тверская")
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["title"] == "ул. Тверская, 1"
    assert data["items"][0]["point"] == {"lat": 55.7559, "lon": 37.6175}

    # Проверяем, что к 2GIS ушёл запрос с ограничением по Москве
    assert route.called
    assert route.calls.last.request.url.params["region_id"] == "32"

    # Критерий приёмки: ключ не должен уходить на фронтенд
    assert settings.dgis.api_key.get_secret_value() not in response.text


@pytest.mark.asyncio
async def test_suggest_empty_query(async_client):
    """
    Пустой запрос не должен тратить лимиты внешнего API 2GIS.
    """
    response = await async_client.get("/api/v1/suggest?q=   ")
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0}
