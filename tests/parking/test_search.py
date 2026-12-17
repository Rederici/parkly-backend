import logging
from unittest.mock import AsyncMock

import pytest

from parkly.parking.schemas import ParkingSearchResponse
from parkly.parking.search import ParkingSearchCompleted, ParkingSearchService


@pytest.mark.parametrize("observer_fails", [False, True])
async def test_search_notifies_each_observer_and_returns_repository_result(caplog, observer_fails):
    response = ParkingSearchResponse(items=[], total=42)
    repository = AsyncMock()
    repository.search.return_value = response
    first: list[ParkingSearchCompleted] = []
    second: list[ParkingSearchCompleted] = []

    def failing_observer(event: ParkingSearchCompleted) -> None:
        raise RuntimeError("Observer unavailable")

    observers = (first.append, failing_observer, second.append) if observer_fails else (first.append, second.append)
    service = ParkingSearchService(repository, observers)

    result = await service.search(55.75, 37.61, 3000, 2, 20)

    assert result is response
    repository.search.assert_awaited_once_with(55.75, 37.61, 3000, 2, 20)
    assert len(first) == len(second) == 1
    assert first[0] is second[0]
    assert first[0].returned_count == 0
    assert first[0].duration_ms >= 0
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert warnings == (["Parking search observer failed (RuntimeError)"] if observer_fails else [])
