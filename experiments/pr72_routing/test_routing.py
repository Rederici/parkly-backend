import math
import unittest

from compare_2gis import geometry, wkt_line
from experiment import penalty_demo
from routing import Graph, build_graph, directions, driving_access, search


def make_way(identifier, nodes, coordinates, **tags):
    return {
        "type": "way",
        "id": identifier,
        "nodes": nodes,
        "geometry": [{"lon": lon, "lat": lat} for lon, lat in coordinates],
        "tags": {"highway": "residential", **tags},
    }


A, B, C, D = (0, 0), (0.001, 0), (0, 0.001), (0.002, 0)
BOUNDS = (-1, -1, 1, 1)
WAYS = [make_way(10, [1, 2], [A, B]), make_way(20, [2, 4], [B, D]), make_way(30, [1, 3, 4], [A, C, D])]


class RoutingTests(unittest.TestCase):
    def test_known_path_and_cost_for_both_algorithms(self):
        graph = build_graph(WAYS, BOUNDS)
        for algorithm in ("dijkstra", "astar"):
            route = search(graph, 1, 4, algorithm, "distance")
            self.assertIsNotNone(route)
            self.assertEqual([edge.way for edge in route.edges], [10, 20])
            self.assertAlmostEqual(route.cost, 222.39, places=2)

    def test_reverse_oneway_and_unreachable(self):
        graph = build_graph([make_way(10, [1, 2], [A, B], oneway="-1")], BOUNDS)
        self.assertIsNone(search(graph, 1, 2))
        self.assertIsNotNone(search(graph, 2, 1))
        self.assertEqual(directions({"junction": "roundabout"}), (True, False))
        self.assertEqual(directions({"oneway": "yes", "oneway:motorcar": "no"}), (True, True))

    def test_specific_access_overrides_general_access(self):
        self.assertFalse(driving_access({"access": "yes", "motor_vehicle": "private"}, "forward"))
        self.assertTrue(driving_access({"access": "private", "motorcar": "yes"}, "forward"))
        self.assertFalse(driving_access({"access:backward": "no"}, "backward"))

    def test_forbidden_and_only_turns_change_route(self):
        for case in ("no_straight_on", "only_u_turn"):
            target = 20 if case.startswith("no_") else 10
            relation = {
                "type": "relation",
                "id": 11,
                "tags": {"restriction": case},
                "members": [
                    {"type": "way", "role": "from", "ref": 10},
                    {"type": "node", "role": "via", "ref": 2},
                    {"type": "way", "role": "to", "ref": target},
                ],
            }
            graph = build_graph(WAYS + [relation], BOUNDS)
            for algorithm in ("dijkstra", "astar"):
                route = search(graph, 1, 4, algorithm)
                self.assertEqual([edge.way for edge in route.edges], [30, 30])

    def test_synthetic_penalty_switches_to_bypass(self):
        graph = build_graph(WAYS, BOUNDS)
        demo = penalty_demo(graph, 1, 4, (10, 1, 2), [])
        self.assertTrue(demo["cases"]["below"]["uses_delayed_edge"])
        self.assertFalse(demo["cases"]["above"]["uses_delayed_edge"])
        self.assertTrue(math.isclose(demo["threshold_seconds"], 16.49, abs_tol=0.03))

    def test_private_barrier_changes_route(self):
        gate = {"type": "node", "id": 2, "tags": {"barrier": "gate", "motor_vehicle": "private"}}
        graph = build_graph(WAYS + [gate], BOUNDS)
        route = search(graph, 1, 4, metric="distance")
        self.assertEqual([edge.way for edge in route.edges], [30, 30])
        ignored = build_graph(WAYS + [gate], BOUNDS, respect_barriers=False)
        self.assertEqual([edge.way for edge in search(ignored, 1, 4).edges], [10, 20])

    def test_snap_rejects_distant_point(self):
        graph = Graph({1: A, 2: B}, {}, {})
        self.assertEqual(graph.snap(A, 50), (1, 0.0))
        with self.assertRaises(ValueError):
            graph.snap(D, 50)

    def test_2gis_lines_preserve_order_and_drop_altitude(self):
        self.assertEqual(wkt_line("LINESTRING Z (37.5 55.7 123,37.6 55.8 456)"), [[37.5, 55.7], [37.6, 55.8]])
        route = {
            "maneuvers": {
                "10": {"outcoming_path": {"geometry": [{"selection": "LINESTRING(3 4,5 6)"}]}},
                "2": {"outcoming_path": {"geometry": [{"selection": "LINESTRING(1 2,3 4)"}]}},
            }
        }
        self.assertEqual(geometry(route), [[[1, 2], [3, 4]], [[3, 4], [5, 6]]])


if __name__ == "__main__":
    unittest.main()
