from typing import Any

from shared.two_gis.client import TwoGisClient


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
