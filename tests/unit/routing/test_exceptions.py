import pytest

from parkly.routing.exceptions import EngineUnavailable, NoRouteFound, RoutingError

SPECIFIC_ERRORS = [EngineUnavailable, NoRouteFound]


class TestHierarchy:
    @pytest.mark.parametrize("error", SPECIFIC_ERRORS)
    def test_specific_errors_are_routing_errors(
        self, error: type[RoutingError]
    ) -> None:
        assert issubclass(error, RoutingError)

    def test_routing_error_is_a_regular_exception(self) -> None:
        assert issubclass(RoutingError, Exception)

    @pytest.mark.parametrize("error", SPECIFIC_ERRORS)
    def test_base_class_catches_every_specific_error(
        self, error: type[RoutingError]
    ) -> None:
        with pytest.raises(RoutingError):
            raise error("details")

    def test_no_route_is_not_an_outage(self) -> None:
        assert not issubclass(NoRouteFound, EngineUnavailable)
        assert not issubclass(EngineUnavailable, NoRouteFound)

        with pytest.raises(NoRouteFound):
            try:
                raise NoRouteFound("no path")
            except EngineUnavailable:
                pytest.fail("NoRouteFound не должен ловиться как EngineUnavailable")


class TestDefaultMessages:
    @pytest.mark.parametrize("error", [RoutingError, *SPECIFIC_ERRORS])
    def test_every_error_has_a_non_empty_default_message(
        self, error: type[RoutingError]
    ) -> None:
        assert isinstance(error.message, str)
        assert error.message

    def test_default_messages_are_distinct_per_error_type(self) -> None:
        messages = [e.message for e in (RoutingError, *SPECIFIC_ERRORS)]

        assert len(set(messages)) == len(messages)