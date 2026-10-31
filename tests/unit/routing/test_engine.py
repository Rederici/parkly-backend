from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from datetime import timedelta

import pytest

from parkly.routing.types.engine import (
    Isochrone,
    Matrix,
    Route,
    TravelCost,
    TravelMode,
)
from parkly.routing.types.geometry import Area, LatLon, Polygon, Ring

A = LatLon(55.00, 37.00)
B = LatLon(55.00, 37.10)
C = LatLon(55.10, 37.10)
D = LatLon(55.10, 37.00)


def cost(seconds: float, meters: float | None = None) -> TravelCost:
    return TravelCost(
        duration=timedelta(seconds=seconds),
        distance_m=seconds * 10 if meters is None else meters,
    )


def matrix(
    sources: Sequence[LatLon],
    targets: Sequence[LatLon],
    table: Sequence[Sequence[TravelCost | None]],
) -> Matrix:
    return Matrix.from_table(sources, targets, table)


class TestTravelMode:
    def test_values_are_stable_strings(self) -> None:
        assert TravelMode.DRIVING == "driving"
        assert TravelMode.WALKING == "walking"

    def test_is_constructible_from_value(self) -> None:
        assert TravelMode("walking") is TravelMode.WALKING

    def test_rejects_unknown_value(self) -> None:
        with pytest.raises(ValueError):
            TravelMode("flying")


class TestRoute:
    def test_start_and_end_are_first_and_last_geometry_vertices(self) -> None:
        route = Route(timedelta(minutes=3), 1200.0, (A, B, C))

        assert route.start == A
        assert route.end == C

    def test_two_vertices_are_enough(self) -> None:
        route = Route(timedelta(seconds=30), 100.0, (A, B))

        assert (route.start, route.end) == (A, B)

    @pytest.mark.parametrize(
        "geometry",
        [(), (A,)],
        ids=["empty", "single-vertex"],
    )
    def test_rejects_geometry_shorter_than_two_vertices(self, geometry: tuple[LatLon, ...]) -> None:
        with pytest.raises(ValueError):
            Route(timedelta(seconds=1), 1.0, geometry)

    def test_is_immutable_and_hashable(self) -> None:
        route = Route(timedelta(seconds=1), 1.0, (A, B))

        assert hash(route) == hash(Route(timedelta(seconds=1), 1.0, (A, B)))
        with pytest.raises(FrozenInstanceError):
            route.distance_m = 5.0  # type: ignore


class TestTravelCost:
    def test_equality_is_structural(self) -> None:
        assert cost(60, 500.0) == cost(60, 500.0)
        assert cost(60, 500.0) != cost(61, 500.0)
        assert cost(60, 500.0) != cost(60, 501.0)

    def test_zero_cost_is_valid(self) -> None:
        assert TravelCost(timedelta(0), 0.0).duration == timedelta(0)


class TestIsochrone:
    def test_holds_duration_and_area(self) -> None:
        area = Area((Polygon(Ring((A, B, C)), ()),))

        isochrone = Isochrone(timedelta(minutes=10), area)

        assert isochrone.duration == timedelta(minutes=10)
        assert isochrone.area is area


class TestMatrixLookup:
    def test_one_to_many(self) -> None:
        user, p1, p2 = A, B, C
        m = matrix([user], [p1, p2], [[cost(60), None]])

        assert m.cost(user, p1) == cost(60)
        assert m.cost(user, p2) is None

    def test_many_to_one(self) -> None:
        p1, p2, dest = A, B, C
        m = matrix([p1, p2], [dest], [[cost(30)], [cost(45)]])

        assert m.costs_to(dest) == {p1: cost(30), p2: cost(45)}

    def test_table_cells_are_not_transposed(self) -> None:
        ac, ad, bc, bd = cost(1), cost(2), cost(3), cost(4)
        m = matrix([A, B], [C, D], [[ac, ad], [bc, bd]])

        assert m.cost(A, C) == ac
        assert m.cost(A, D) == ad
        assert m.cost(B, C) == bc
        assert m.cost(B, D) == bd

    def test_costs_from_returns_every_target_in_input_order(self) -> None:
        m = matrix([A], [D, B, C], [[cost(1), None, cost(3)]])

        result = m.costs_from(A)

        assert list(result) == [D, B, C]
        assert list(result.values()) == [cost(1), None, cost(3)]

    def test_costs_to_returns_every_source_in_input_order(self) -> None:
        m = matrix([D, B, C], [A], [[cost(1)], [None], [cost(3)]])

        result = m.costs_to(A)

        assert list(result) == [D, B, C]
        assert list(result.values()) == [cost(1), None, cost(3)]

    def test_costs_from_returns_independent_mapping_each_call(self) -> None:
        m = matrix([A], [B, C], [[cost(1), cost(2)]])

        first, second = m.costs_from(A), m.costs_from(A)

        assert first == second
        assert first is not second

    def test_direction_matters_in_square_matrix(self) -> None:
        zero = TravelCost(timedelta(0), 0.0)
        m = matrix([A, B], [A, B], [[zero, cost(10)], [cost(20), zero]])

        assert m.cost(A, A) == zero
        assert m.cost(A, B) == cost(10)
        assert m.cost(B, A) == cost(20)


class TestMatrixUnknownPoints:
    def test_unreachable_pair_is_none_not_an_error(self) -> None:
        m = matrix([A], [B], [[None]])

        assert m.cost(A, B) is None

    def test_unknown_source_raises(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(KeyError):
            m.cost(C, B)
        with pytest.raises(KeyError):
            m.costs_from(C)

    def test_unknown_target_raises(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(KeyError):
            m.cost(A, C)
        with pytest.raises(KeyError):
            m.costs_to(C)

    def test_roles_are_not_interchangeable(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(KeyError):
            m.cost(B, A)
        with pytest.raises(KeyError):
            m.costs_from(B)
        with pytest.raises(KeyError):
            m.costs_to(A)


class TestMatrixConstruction:
    @pytest.mark.parametrize(
        "table",
        [
            [],
            [[cost(1)]],
            [[cost(1), cost(2), cost(3)]],
            [[cost(1), cost(2)], [cost(1), cost(2)]],
        ],
        ids=["no-rows", "short-row", "long-row", "extra-row"],
    )
    def test_rejects_table_that_does_not_match_points(self, table: list[list[TravelCost | None]]) -> None:
        with pytest.raises(ValueError):
            matrix([A], [B, C], table)

    def test_accepts_any_sequences_and_stores_tuples(self) -> None:
        m = matrix([A, B], (C,), ([cost(1)], (cost(2),)))

        assert m.sources == (A, B)
        assert m.targets == (C,)

    def test_duplicate_points_collapse_in_lookups_but_not_in_inputs(self) -> None:
        m = matrix(
            [A],
            [B, B],
            [[cost(5), cost(5)]],
        )

        assert m.targets == (B, B)
        assert m.costs_from(A) == {B: cost(5)}
        assert m.cost(A, B) == cost(5)

    def test_costs_mapping_is_read_only(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(TypeError):
            m.costs[(A, B)] = None  # type: ignore

    def test_is_immutable(self) -> None:
        m = matrix([A], [B], [[cost(1)]])

        with pytest.raises(FrozenInstanceError):
            m.sources = (C,)  # type: ignore
