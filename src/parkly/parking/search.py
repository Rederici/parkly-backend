from collections.abc import Callable, Iterable
from dataclasses import dataclass
from time import perf_counter
from typing import Protocol

from parkly.core.logger import logger
from parkly.parking.schemas import ParkingSearchResponse


class ParkingSearchRepository(Protocol):
    async def search(
        self, lat: float, lon: float, radius_m: int, page: int, page_size: int, /
    ) -> ParkingSearchResponse: ...


@dataclass(frozen=True, slots=True)
class ParkingSearchCompleted:
    duration_ms: float
    returned_count: int


type ParkingSearchObserver = Callable[[ParkingSearchCompleted], None]


class ParkingSearchService:
    def __init__(
        self,
        repository: ParkingSearchRepository,
        observers: Iterable[ParkingSearchObserver] = (),
    ) -> None:
        self._repository = repository
        self._observers = tuple(observers)

    async def search(self, lat: float, lon: float, radius_m: int, page: int, page_size: int) -> ParkingSearchResponse:
        started_at = perf_counter()
        response = await self._repository.search(lat, lon, radius_m, page, page_size)
        event = ParkingSearchCompleted(
            duration_ms=(perf_counter() - started_at) * 1000,
            returned_count=len(response.items),
        )

        for observer in self._observers:
            try:
                observer(event)
            except Exception as exc:
                logger.warning("Parking search observer failed (%s)", type(exc).__name__)

        return response
