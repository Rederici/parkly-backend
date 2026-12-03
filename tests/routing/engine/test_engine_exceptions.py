import pytest

from parkly.routing.exceptions import (
    GeometryBuildError,
    GraphNotLoaded,
    InvalidLocation,
    RoutingError,
    SnapFailed,
    SpatialIndexUnavailable,
    UnsupportedTravelMode,
)

ERRORS = [
    GeometryBuildError,
    GraphNotLoaded,
    InvalidLocation,
    SnapFailed,
    SpatialIndexUnavailable,
    UnsupportedTravelMode,
]


@pytest.mark.parametrize("error", ERRORS)
def test_engine_errors_are_routing_errors(error: type[RoutingError]) -> None:
    assert issubclass(error, RoutingError)


@pytest.mark.parametrize("error", ERRORS)
def test_engine_errors_have_default_messages(error: type[RoutingError]) -> None:
    assert error.message


def test_engine_error_messages_are_distinct() -> None:
    messages = [error.message for error in ERRORS]

    assert len(set(messages)) == len(messages)


def test_snap_failure_is_not_no_route_or_outage() -> None:
    from parkly.routing.exceptions import EngineUnavailable, NoRouteFound

    assert not issubclass(SnapFailed, NoRouteFound)
    assert not issubclass(SnapFailed, EngineUnavailable)
