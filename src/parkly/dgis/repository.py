from parkly.parking.schemas import Parking, ParkingPoint, ParkingSearchResponse

from .client import TwoGisClient


class TwoGisRepository:
    PARKING_FIELDS = ",".join(
        [
            "items.point",
            "items.address",
            "items.full_address_name",
            "items.capacity",
            "items.is_paid",
            "items.access",
            "items.purpose",
            "items.paving_type",
            "items.level_count",
            "items.links",
        ]
    )

    def __init__(self, client: TwoGisClient) -> None:
        self._client = client

    @staticmethod
    def _parking(item: dict) -> Parking | None:
        point = item.get("point")
        if not isinstance(point, dict) or point.get("lat") is None or point.get("lon") is None:
            return None
        if item.get("id") is None:
            return None
        capacity_data = item.get("capacity")
        capacity_value = capacity_data.get("total") if isinstance(capacity_data, dict) else None
        try:
            capacity = int(capacity_value) if capacity_value is not None else None
            if capacity is not None and capacity < 0:
                capacity = None
        except (TypeError, ValueError):
            capacity = None
        try:
            location = ParkingPoint(lat=point["lat"], lon=point["lon"])
        except (ValueError, TypeError):
            return None
        return Parking(
            id=str(item["id"]),
            name=item.get("name") or item.get("full_name") or "Парковка",
            address=item.get("address_name") or item.get("full_address_name"),
            point=location,
            is_paid=item.get("is_paid"),
            capacity=capacity,
            parking_type=item.get("subtype"),
            level_count=item.get("level_count"),
        )

    async def search(self, lat: float, lon: float, radius_m: int, page: int, page_size: int) -> ParkingSearchResponse:
        # The active 2GIS key allows at most 10 items per upstream page.
        # Preserve Parkly's page/page_size contract, including non-multiples of 10.
        offset = (page - 1) * page_size
        upstream_page, skip = divmod(offset, 10)
        raw_items = []
        total = 0
        while len(raw_items) < skip + page_size:
            upstream_page += 1
            data = await self._client.get(
                "/items",
                {"q": "парковка", "type": "parking", "lat": lat, "lon": lon,
                 "radius": radius_m, "page": upstream_page, "page_size": 10, "fields": self.PARKING_FIELDS},
            )
            result = data["result"]
            total = result.get("total", 0)
            batch = result.get("items", [])
            raw_items.extend(batch)
            if len(batch) < 10:
                break
        items = [parking for item in raw_items[skip:skip + page_size]
                 if isinstance(item, dict) and (parking := self._parking(item)) is not None]
        return ParkingSearchResponse(items=items, total=total)

    async def by_id(self, parking_id: str) -> Parking | None:
        data = await self._client.get("/items/byid", {"id": parking_id, "fields": self.PARKING_FIELDS})
        for item in data["result"].get("items", []):
            if isinstance(item, dict) and item.get("type") == "parking":
                return self._parking(item)
        return None
