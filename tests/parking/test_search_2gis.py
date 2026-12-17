import logging

import httpx
import pytest
import respx

from parkly.core.dependencies import get_settings
from parkly.main import app


@pytest.mark.asyncio
@respx.mock
async def test_search_returns_parking_fields_without_claiming_availability(async_client, settings, caplog):
    caplog.set_level(logging.INFO)
    app.dependency_overrides[get_settings] = lambda: settings
    route = respx.get("https://catalog.api.2gis.com/3.0/items").mock(
        return_value=httpx.Response(200, json={
            "meta": {"code": 200},
            "result": {"total": 1, "items": [{
                "id": "123", "type": "parking", "name": "Парковка", "address_name": "Москва",
                "point": {"lat": 55.75, "lon": 37.61}, "capacity": {"total": "140"},
                "subtype": "underground", "level_count": 4, "is_paid": True,
            }]},
        })
    )
    try:
        response = await async_client.get("/api/v1/parking/search?lat=55.75&lon=37.61&radius_m=3000")
        assert response.status_code == 200
        assert response.json()["items"] == [{
            "id": "123", "name": "Парковка", "address": "Москва",
            "point": {"lat": 55.75, "lon": 37.61}, "is_paid": True, "capacity": 140,
            "parking_type": "underground", "level_count": 4, "availability": "unknown",
        }]
        assert any(message.startswith("Parking search completed: returned_count=1 ") for message in caplog.messages)
        assert route.calls.last.request.url.params["radius"] == "3000"
        assert route.calls.last.request.url.params["type"] == "parking"
        assert "test_2gis_secret_api_key_12345" not in response.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
@respx.mock
async def test_search_preserves_requested_pages_with_ten_item_upstream_limit(async_client, settings):
    app.dependency_overrides[get_settings] = lambda: settings

    def upstream(request):
        page = int(request.url.params["page"])
        assert request.url.params["page_size"] == "10"
        items = [
            {"id": str(i), "type": "parking", "point": {"lat": 55.75, "lon": 37.61}}
            for i in range((page - 1) * 10, page * 10)
        ]
        return httpx.Response(200, json={"meta": {"code": 200}, "result": {"total": 100, "items": items}})

    route = respx.get("https://catalog.api.2gis.com/3.0/items").mock(side_effect=upstream)
    try:
        response = await async_client.get("/api/v1/parking/search?lat=55.75&lon=37.61&page=2&page_size=12")
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [str(i) for i in range(12, 24)]
        assert route.call_count == 2
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
@respx.mock
async def test_search_handles_missing_point_and_upstream_error(async_client, settings, caplog):
    caplog.set_level(logging.INFO)
    app.dependency_overrides[get_settings] = lambda: settings
    route = respx.get("https://catalog.api.2gis.com/3.0/items").mock(
        return_value=httpx.Response(200, json={
            "meta": {"code": 200},
            "result": {"total": 1, "items": [{"id": "123", "type": "parking"}]},
        })
    )
    try:
        response = await async_client.get("/api/v1/parking/search?lat=55.75&lon=37.61")
        assert response.status_code == 200
        assert response.json()["items"] == []
        route.mock(return_value=httpx.Response(200, json={"meta": {"code": 403}}))
        response = await async_client.get("/api/v1/parking/search?lat=55.75&lon=37.61")
        assert response.status_code == 502
        completed = [message for message in caplog.messages if message.startswith("Parking search completed:")]
        assert len(completed) == 1
        assert completed[0].startswith("Parking search completed: returned_count=0 ")
        assert "test_2gis_secret_api_key_12345" not in response.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
@respx.mock
async def test_get_parking_by_id_and_not_found(async_client, settings):
    app.dependency_overrides[get_settings] = lambda: settings
    route = respx.get("https://catalog.api.2gis.com/3.0/items/byid").mock(
        return_value=httpx.Response(200, json={
            "meta": {"code": 200}, "result": {"items": [{
                "id": "123", "type": "parking", "point": {"lat": 55.75, "lon": 37.61}
            }]}
        })
    )
    try:
        response = await async_client.get("/api/v1/parking/123")
        assert response.status_code == 200
        assert response.json()["availability"] == "unknown"
        assert response.json()["capacity"] is None
        route.mock(return_value=httpx.Response(200, json={"meta": {"code": 404}}))
        response = await async_client.get("/api/v1/parking/missing")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()
