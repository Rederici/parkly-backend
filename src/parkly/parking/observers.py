from parkly.core.logger import logger
from parkly.parking.search import ParkingSearchCompleted


def log_parking_search(event: ParkingSearchCompleted) -> None:
    logger.info(
        "Parking search completed: returned_count=%d duration_ms=%.2f",
        event.returned_count,
        event.duration_ms,
    )
