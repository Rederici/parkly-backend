import pytest

from parkly.routing.engine import LocalRoutingEngine, a_star, build_graph, dijkstra
from parkly.routing.types import TravelMode

from .conftest import A, E, node_index, square


def doubled(graph, mode):
    return graph.weights[mode] * 2.0


class TestDynamicWeights:
    async def test_custom_weight_provider_overrides_base_weights(self) -> None:
        road = square()
        base_engine = LocalRoutingEngine.from_network(road)
        weighted_engine = LocalRoutingEngine.from_network(road, weights=doubled)

        base = await base_engine.route(A, E, TravelMode.DRIVING)
        weighted = await weighted_engine.route(A, E, TravelMode.DRIVING)

        assert weighted.duration.total_seconds() == pytest.approx(base.duration.total_seconds() * 2.0, rel=1e-6)
        assert weighted.distance_m == pytest.approx(base.distance_m, rel=1e-6)

    def test_a_star_stays_admissible_with_faster_dynamic_weights(self) -> None:
        road = square()
        graph = build_graph(road)
        view = graph.view(TravelMode.DRIVING, weights=graph.weights[TravelMode.DRIVING] / 2.0)
        target = node_index(road, "E")

        dijkstra_result = dijkstra(view, 0, targets={target})
        astar_result = a_star(view, 0, target)

        assert astar_result.costs[target] == pytest.approx(dijkstra_result.costs[target], rel=1e-9)

    async def test_weight_provider_does_not_change_base_weights(self) -> None:
        road = square()
        base_engine = LocalRoutingEngine.from_network(road)
        weighted_engine = LocalRoutingEngine.from_network(road, weights=doubled)
        before = await base_engine.route(A, E, TravelMode.DRIVING)

        await weighted_engine.route(A, E, TravelMode.DRIVING)
        after = await base_engine.route(A, E, TravelMode.DRIVING)

        assert after == before
