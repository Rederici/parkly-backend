from typing import Annotated

from fastapi import Depends

from parkly.dgis.dependencies import ParkingRepositoryDep
from parkly.parking.observers import log_parking_search
from parkly.parking.search import ParkingSearchService


async def get_parking_search_service(repository: ParkingRepositoryDep) -> ParkingSearchService:
    return ParkingSearchService(repository, observers=(log_parking_search,))


type ParkingSearchServiceDep = Annotated[ParkingSearchService, Depends(get_parking_search_service)]
