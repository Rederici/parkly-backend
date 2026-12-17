import pytest

from parkly.routing.engine import LocalRoutingEngine, build_graph
from parkly.routing.exceptions import GraphNotLoaded, SpatialIndexUnavailable
from parkly.routing.ports import RouteMatrixEngine
from parkly.routing.types import TravelMode

from .conftest import A, B, E, square


class TestContract:
    def test_satisfies_routing_engine_port(self) -> None:
        assert isinstance(LocalRoutingEngine.from_network(square()), RouteMatrixEngine)


class TestStatus:
    async def test_reports_uninitialized_state(self) -> None:
        engine = LocalRoutingEngine()

        status = await engine.status()

        assert status.initialized is False
        assert status.graph_loaded is False
        assert status.spatial_index_ready is False
        assert status.node_count is None
        assert status.edge_count is None

    async def test_reports_load_error(self) -> None:
        engine = LocalRoutingEngine.failed("graph build failed")

        status = await engine.status()

        assert status.initialized is False
        assert status.errors == ("graph build failed",)
        assert status.raw["errors"] == ["graph build failed"]

    async def test_reports_loaded_graph(self) -> None:
        engine = LocalRoutingEngine.from_network(square())

        status = await engine.status()

        assert status.initialized is True
        assert status.graph_loaded is True
        assert status.spatial_index_ready is True
        assert status.node_count == 4
        assert status.edge_count == 8
        assert status.raw["node_count"] == 4
        assert status.raw["spatial_index_ready"] is True

    async def test_graph_without_spatial_index_is_reported(self) -> None:
        graph = build_graph(square())
        engine = LocalRoutingEngine(graph)

        status = await engine.status()

        assert status.graph_loaded is True
        assert status.spatial_index_ready is False
        assert status.initialized is False

    async def test_engine_version_is_set(self) -> None:
        engine = LocalRoutingEngine.from_network(square())

        assert (await engine.status()).version


class TestUnavailableComponents:
    async def test_route_without_graph_is_rejected(self) -> None:
        with pytest.raises(GraphNotLoaded):
            await LocalRoutingEngine().route(A, B, TravelMode.WALKING)

    async def test_matrix_without_graph_is_rejected(self) -> None:
        with pytest.raises(GraphNotLoaded):
            await LocalRoutingEngine().matrix([A], [B], TravelMode.WALKING)

    async def test_route_without_spatial_index_is_rejected(self) -> None:
        engine = LocalRoutingEngine(build_graph(square()))

        with pytest.raises(SpatialIndexUnavailable):
            await engine.route(A, E, TravelMode.WALKING)
