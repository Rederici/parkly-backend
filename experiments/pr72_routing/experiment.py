"""Run the offline Parkly PR-72 experiment and export reproducible measurements."""

import argparse
import json
import math
import statistics
import time
from pathlib import Path

from routing import Graph, Route, build_graph, load_snapshot, search, via_way_candidates

HERE = Path(__file__).resolve().parent
MAX_SNAP_M = 50.0


def describe(graph: Graph, start: int, route: Route, restrictions: list[dict]) -> dict:
    return {
        "cost": route.cost,
        "distance_m": route.length_m,
        "static_seconds": route.seconds,
        "expanded": route.expanded,
        "geometry": [graph.points[start], *(graph.points[edge.end] for edge in route.edges)],
        "edge_keys": [edge.key for edge in route.edges],
        "via_way_review": via_way_candidates(route, restrictions),
    }


def benchmark(graph: Graph, start: int, goal: int, metric: str, algorithm: str, repeats: int):
    route = search(graph, start, goal, algorithm, metric)
    if route is None:
        return None, None
    timings = []
    for _ in range(repeats):
        before = time.perf_counter_ns()
        search(graph, start, goal, algorithm, metric)
        timings.append((time.perf_counter_ns() - before) / 1_000_000)
    return route, statistics.median(timings)


def penalty_demo(graph: Graph, start: int, goal: int, key: tuple[int, int, int], restrictions: list[dict]) -> dict:
    base = search(graph, start, goal)
    # A penalty above the total static weight of every edge excludes this edge
    # whenever a simple alternative exists.
    large = 2 * sum(edge.seconds for edges in graph.outgoing.values() for edge in edges)
    bypass = search(graph, start, goal, penalties={key: large})
    if base is None or bypass is None or key not in {edge.key for edge in base.edges}:
        raise ValueError("Choose an edge from the baseline route")
    if key in {edge.key for edge in bypass.edges}:
        raise ValueError("The chosen edge has no bypass in the experiment graph")
    threshold = bypass.seconds - base.seconds
    if threshold <= 0:
        raise ValueError("Choose an edge with a strictly more expensive bypass")
    below, above = max(0.0, threshold - 1.0), threshold + 1.0
    cases = {}
    for label, delay in (("baseline", 0), ("below", below), ("above", above)):
        route = search(graph, start, goal, penalties={key: delay})
        if route is None:
            raise RuntimeError("Route vanished despite only a finite delay")
        cases[label] = describe(graph, start, route, restrictions) | {
            "delay_seconds": delay,
            "uses_delayed_edge": key in {edge.key for edge in route.edges},
        }
    if not cases["below"]["uses_delayed_edge"] or cases["above"]["uses_delayed_edge"]:
        raise RuntimeError("Measured switching behavior disagrees with computed threshold")
    return {"edge": key, "threshold_seconds": threshold, "cases": cases}


def run(snapshot_path: Path, scenario_path: Path, repeats: int, *, respect_barriers: bool = True) -> dict:
    snapshot = load_snapshot(snapshot_path)
    spec = json.loads(scenario_path.read_text(encoding="utf-8-sig"))
    elements = snapshot["elements"]
    graph = build_graph(elements, tuple(spec["bounds"]), respect_barriers=respect_barriers)
    restrictions = [item for item in elements if item["type"] == "relation"]
    pairs = []
    for pair in spec["pairs"]:
        start, start_offset = graph.snap(tuple(pair["start"]), MAX_SNAP_M)
        goal, goal_offset = graph.snap(tuple(pair["finish"]), MAX_SNAP_M)
        result = pair | {
            "snap_nodes": [start, goal],
            "snap_offsets_m": [start_offset, goal_offset],
            "status": "ok",
            "modes": {},
        }
        for metric in ("distance", "time"):
            modes = {}
            for algorithm in ("dijkstra", "astar"):
                route, median = benchmark(graph, start, goal, metric, algorithm, repeats)
                modes[algorithm] = (
                    (describe(graph, start, route, restrictions) | {"median_ms": median}) if route else None
                )
            left, right = modes.values()
            if (left is None) != (right is None) or (
                left and right and not math.isclose(left["cost"], right["cost"], abs_tol=1e-6)
            ):
                raise RuntimeError(f"Algorithms disagree on scenario {pair['id']} ({metric})")
            if left is None:
                result["status"] = "no_route"
            result["modes"][metric] = modes
        pairs.append(result)
    penalty_spec = spec["penalty"]
    selected = next(pair for pair in pairs if pair["id"] == penalty_spec["pair"])
    penalty = (
        (
            penalty_demo(graph, *selected["snap_nodes"], tuple(penalty_spec["edge"]), restrictions)
            | {"pair": selected["id"]}
        )
        if respect_barriers
        else None
    )
    return {
        "graph": {
            "nodes": len(graph.points),
            "edges": sum(map(len, graph.outgoing.values())),
            "restrictions_in_snapshot": len(restrictions),
            "via_node_rules": sum(map(len, graph.turns.values())),
            "bounds": spec["bounds"],
            "sources": snapshot["sources"],
            "retrieved_at": snapshot["retrieved_at"],
        },
        "repeats_per_mode": repeats,
        "respect_barriers": respect_barriers,
        "pairs": pairs,
        "penalty": penalty,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=HERE / "osm-moscow.json.gz")
    parser.add_argument("--scenarios", type=Path, default=HERE / "scenarios.json")
    parser.add_argument("--output", type=Path, default=Path("pr72-local.json"))
    parser.add_argument("--repeats", type=int, default=25)
    parser.add_argument("--ignore-barriers", action="store_true", help="Reproduce the initial model")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    result = run(args.snapshot, args.scenarios, args.repeats, respect_barriers=not args.ignore_barriers)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {args.output} with {len(result['pairs'])} scenarios")


if __name__ == "__main__":
    main()
