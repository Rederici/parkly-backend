"""Build one local route. Coordinates are passed as longitude latitude."""

import argparse
import json
from pathlib import Path

from experiment import MAX_SNAP_M, describe
from routing import build_graph, load_snapshot, search

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=float, nargs=2, required=True)
    parser.add_argument("--finish", type=float, nargs=2, required=True)
    parser.add_argument("--algorithm", choices=("dijkstra", "astar"), default="astar")
    parser.add_argument("--metric", choices=("time", "distance"), default="time")
    args = parser.parse_args()
    spec = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8-sig"))
    elements = load_snapshot(HERE / "osm-moscow.json.gz")["elements"]
    graph = build_graph(elements, tuple(spec["bounds"]))
    try:
        start, start_gap = graph.snap(tuple(args.start), MAX_SNAP_M)
        finish, finish_gap = graph.snap(tuple(args.finish), MAX_SNAP_M)
    except ValueError as error:
        print(json.dumps({"status": "snap_failed", "message": str(error)}))
        raise SystemExit(1) from None
    route = search(graph, start, finish, args.algorithm, args.metric)
    result = {
        "status": "ok" if route is not None else "no_route",
        "snap_nodes": [start, finish],
        "snap_offsets_m": [start_gap, finish_gap],
        "algorithm": args.algorithm,
        "metric": args.metric,
    }
    if route is not None:
        restrictions = [item for item in elements if item["type"] == "relation"]
        result.update(describe(graph, start, route, restrictions))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
