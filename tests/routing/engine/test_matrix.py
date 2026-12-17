import pytest

from parkly.routing.engine import LocalRoutingEngine
from parkly.routing.types import LatLon, TravelMode

from .conftest import A, B, D, E, F, disconnected, midpoint, square


class TestMatrix:
    async def test_contains_every_pair(self, engine: LocalRoutingEngine) -> None:
        sources = (A, B)
        targets = (E, F, D)

        matrix = await engine.matrix(sources, targets, TravelMode.DRIVING)

        assert matrix.sources == sources
        assert matrix.targets == targets
        for source in sources:
            for target in targets:
                assert matrix.cost(source, target) is not None

    async def test_agrees_with_route(self, engine: LocalRoutingEngine) -> None:
        sources = (A, B)
        targets = (E, F)

        matrix = await engine.matrix(sources, targets, TravelMode.DRIVING)

        for source in sources:
            for target in targets:
                cost = matrix.cost(source, target)
                route = await engine.route(source, target, TravelMode.DRIVING)
                assert cost is not None
                assert cost.duration.total_seconds() == pytest.approx(route.duration.total_seconds(), rel=1e-6)
                assert cost.distance_m == pytest.approx(route.distance_m, rel=1e-6)

    async def test_unreachable_target_is_none(self) -> None:
        road = disconnected()
        engine = LocalRoutingEngine.from_network(road)

        matrix = await engine.matrix([A], [LatLon(56.0, 38.0)], TravelMode.WALKING)

        assert matrix.cost(A, LatLon(56.0, 38.0)) is None

    async def test_source_to_itself_is_zero(self, engine: LocalRoutingEngine) -> None:
        matrix = await engine.matrix([A], [A], TravelMode.WALKING)

        cost = matrix.cost(A, A)

        assert cost is not None
        assert cost.duration.total_seconds() == 0.0
        assert cost.distance_m == 0.0

    async def test_duplicate_targets_are_preserved(self, engine: LocalRoutingEngine) -> None:
        matrix = await engine.matrix([A], [E, E], TravelMode.WALKING)

        assert matrix.targets == (E, E)
        assert matrix.cost(A, E) is not None

    async def test_empty_sources_are_rejected(self, engine: LocalRoutingEngine) -> None:
        with pytest.raises(ValueError):
            await engine.matrix([], [E], TravelMode.WALKING)

    async def test_empty_targets_are_rejected(self, engine: LocalRoutingEngine) -> None:
        with pytest.raises(ValueError):
            await engine.matrix([A], [], TravelMode.WALKING)

    async def test_mid_edge_endpoints(self) -> None:
        engine = LocalRoutingEngine.from_network(square())
        source = midpoint(A, B, 0.25)
        target = midpoint(D, E, 0.75)

        matrix = await engine.matrix([source], [target], TravelMode.DRIVING)
        route = await engine.route(source, target, TravelMode.DRIVING)

        cost = matrix.cost(source, target)
        assert cost is not None
        assert cost.duration.total_seconds() == pytest.approx(route.duration.total_seconds(), rel=1e-6)
        assert cost.distance_m == pytest.approx(route.distance_m, rel=1e-6)

    async def test_runs_one_search_per_source(
        self,
        engine: LocalRoutingEngine,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import parkly.routing.engine.matrix as matrix_module

        original = matrix_module.dijkstra
        calls: list[int] = []

        def counting_dijkstra(graph, source, **kwargs):
            calls.append(source)
            return original(graph, source, **kwargs)

        monkeypatch.setattr(matrix_module, "dijkstra", counting_dijkstra)

        await engine.matrix([A, B, D], [E, F], TravelMode.WALKING)

        assert len(calls) == 3
