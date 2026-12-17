from typing import Annotated

from fastapi import Depends

from parkly.core.dependencies import SettingsDep
from parkly.dgis.client import TwoGisClient
from parkly.dgis.dgis import DgisAdapter
from parkly.dgis.repository import TwoGisRepository


async def get_dgis_adapter(settings: SettingsDep):
    return DgisAdapter(
        base_url=settings.dgis.api_base_url,
        api_key=settings.dgis.api_key.get_secret_value(),
        default_region_id=settings.dgis.default_region_id,
    )


type DgisAdapterDep = Annotated[DgisAdapter, Depends(get_dgis_adapter)]


async def get_parking_repository(settings: SettingsDep):
    async with TwoGisClient(
        api_key=settings.dgis.api_key.get_secret_value(),
        base_url=f"{settings.dgis.api_base_url}/3.0",
        timeout=settings.dgis.timeout.total_seconds(),
    ) as client:
        yield TwoGisRepository(client)


type ParkingRepositoryDep = Annotated[TwoGisRepository, Depends(get_parking_repository)]
