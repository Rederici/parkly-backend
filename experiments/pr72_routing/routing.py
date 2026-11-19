"""Experimental, offline car routing over an OpenStreetMap snapshot."""

import gzip
import heapq
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

Point = tuple[float, float]  # longitude, latitude
Bounds = tuple[float, float, float, float]  # south, west, north, east

SPEED_KMH = {
    "motorway": 80,
    "trunk": 60,
    "primary": 50,
    "secondary": 45,
    "tertiary": 40,
    "unclassified": 30,
    "residential": 30,
    "living_street": 15,
    "service": 15,
    "motorway_link": 40,
    "trunk_link": 35,
    "primary_link": 30,
    "secondary_link": 25,
    "tertiary_link": 25,
}
DENIED_ACCESS = {"private", "no", "agricultural", "forestry", "permit", "customers"}
DEFAULT_BLOCKING_BARRIERS = {
    "block",
    "bollard",
    "bus_trap",
    "chain",
    "cycle_barrier",
    "gate",
    "jersey_barrier",
    "lift_gate",
    "planter",
    "sally_port",
    "swing_gate",
    "turnstile",
    "wall",
}
MAX_SPEED_MPS = max(SPEED_KMH.values()) / 3.6


def distance_m(a: Point, b: Point) -> float:
    lon_a, lat_a = map(math.radians, a)
    lon_b, lat_b = map(math.radians, b)
    hav = math.sin((lat_b - lat_a) / 2) ** 2 + math.cos(lat_a) * math.cos(lat_b) * math.sin((lon_b - lon_a) / 2) ** 2
    return 12_742_000 * math.asin(math.sqrt(min(1.0, hav)))


@dataclass(frozen=True)
class Edge:
    start: int
    end: int
    way: int
    length_m: float
    seconds: float

    @property
    def key(self) -> tuple[int, int, int]:
        return self.way, self.start, self.end


@dataclass
class Graph:
    points: dict[int, Point]
    outgoing: dict[int, list[Edge]]
    turns: dict[tuple[int, int], list[tuple[str, frozenset[int]]]]

    def snap(self, point: Point, limit_m: float) -> tuple[int, float]:
        node = min(self.points, key=lambda node: (distance_m(point, self.points[node]), node))
        offset = distance_m(point, self.points[node])
        if offset > limit_m:
            raise ValueError(f"No road vertex within {limit_m:g} m ({offset:.1f} m)")
        return node, offset


@dataclass
class Route:
    edges: list[Edge]
    cost: float
    expanded: int

    @property
    def length_m(self) -> float:
        return sum(edge.length_m for edge in self.edges)

    @property
    def seconds(self) -> float:
        return sum(edge.seconds for edge in self.edges)


def load_snapshot(path: Path) -> dict:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def directions(tags: dict) -> tuple[bool, bool]:
    direction = next(
        (tags[key] for key in ("oneway:motorcar", "oneway:motor_vehicle", "oneway:vehicle", "oneway") if key in tags),
        None,
    )
    if direction in {"reversible", "alternating"}:
        return False, False
    if direction == "-1":
        return False, True
    if direction in {"yes", "1", "true"} or (
        direction is None and (tags.get("junction") in {"roundabout", "circular"} or tags.get("highway") == "motorway")
    ):
        return True, False
    return True, True


def driving_access(tags: dict, direction: str) -> bool:
    for key in ("motorcar", "motor_vehicle", "vehicle", "access"):
        value = tags.get(f"{key}:{direction}", tags.get(key))
        if value is not None:
            return value not in DENIED_ACCESS
    return True


def blocks_car(tags: dict) -> bool:
    for key in ("motorcar", "motor_vehicle", "vehicle", "access"):
        if key in tags:
            return tags[key] in DENIED_ACCESS
    return tags.get("barrier") in DEFAULT_BLOCKING_BARRIERS


def build_graph(elements: list[dict], bounds: Bounds, *, respect_barriers: bool = True) -> Graph:
    south, west, north, east = bounds
    blocked = {
        node["id"]
        for node in elements
        if respect_barriers and node["type"] == "node" and blocks_car(node.get("tags", {}))
    }
    points = {}
    outgoing = defaultdict(list)
    for way in elements:
        tags = way.get("tags", {})
        highway = tags.get("highway")
        if way["type"] != "way" or highway not in SPEED_KMH or not way.get("geometry"):
            continue
        forward, backward = directions(tags)
        forward = forward and driving_access(tags, "forward")
        backward = backward and driving_access(tags, "backward")
        if not (forward or backward):
            continue
        speed = SPEED_KMH[highway] / 3.6
        nodes = list(zip(way["nodes"], way["geometry"], strict=True))
        for (start, a), (end, b) in pairwise(nodes):
            if a is None or b is None or start == end or start in blocked or end in blocked:
                continue
            pa, pb = (a["lon"], a["lat"]), (b["lon"], b["lat"])
            if not all(west <= lon <= east and south <= lat <= north for lon, lat in (pa, pb)):
                continue
            length = distance_m(pa, pb)
            if length == 0:
                continue
            points[start], points[end] = pa, pb
            if forward:
                outgoing[start].append(Edge(start, end, way["id"], length, length / speed))
            if backward:
                outgoing[end].append(Edge(end, start, way["id"], length, length / speed))
    for edges in outgoing.values():
        edges.sort(key=lambda edge: (edge.end, edge.way))
    return Graph(points, dict(outgoing), via_node_turns(elements))


def restriction_kind(tags: dict) -> str:
    exempt = {mode.strip() for mode in tags.get("except", "").split(";")}
    if exempt & {"motorcar", "motor_vehicle", "vehicle"}:
        return ""
    return next(
        (
            tags[key]
            for key in ("restriction:motorcar", "restriction:motor_vehicle", "restriction:vehicle", "restriction")
            if key in tags
        ),
        "",
    )


def via_node_turns(elements: list[dict]) -> dict:
    turns = defaultdict(list)
    for relation in elements:
        if relation["type"] != "relation":
            continue
        kind = restriction_kind(relation.get("tags", {}))
        if not kind.startswith(("no_", "only_")):
            continue
        members = relation.get("members", [])
        via = [member for member in members if member["role"] == "via"]
        if len(via) != 1 or via[0]["type"] != "node":
            continue
        destinations = frozenset(
            member["ref"] for member in members if member["role"] == "to" and member["type"] == "way"
        )
        if not destinations:
            continue
        for member in members:
            if member["role"] == "from" and member["type"] == "way":
                turns[via[0]["ref"], member["ref"]].append((kind, destinations))
    return dict(turns)


def permits_turn(graph: Graph, incoming: Edge, outgoing: Edge) -> bool:
    for kind, target_ways in graph.turns.get((incoming.end, incoming.way), ()):
        matches = outgoing.way in target_ways
        if outgoing.way == incoming.way and kind.endswith("u_turn"):
            matches = matches and outgoing.end == incoming.start
        if (kind.startswith("no_") and matches) or (kind.startswith("only_") and not matches):
            return False
    return True


def search(
    graph: Graph,
    start: int,
    goal: int,
    algorithm: str = "astar",
    metric: str = "time",
    penalties: dict[tuple[int, int, int], float] | None = None,
) -> Route | None:
    if algorithm not in {"astar", "dijkstra"} or metric not in {"time", "distance"}:
        raise ValueError("Unsupported algorithm or metric")
    if start not in graph.points or goal not in graph.points:
        raise ValueError("Missing endpoint in graph")
    penalties = penalties or {}
    if any(not math.isfinite(value) or value < 0 for value in penalties.values()):
        raise ValueError("Penalties must be finite and nonnegative")

    def heuristic(node: int) -> float:
        if algorithm == "dijkstra":
            return 0.0
        remaining = distance_m(graph.points[node], graph.points[goal])
        return remaining / MAX_SPEED_MPS if metric == "time" else remaining

    # Incoming edge is part of the state because turn legality depends on arrival direction.
    initial = (start, None)
    frontier = [(heuristic(start), 0.0, 0, initial)]
    best = {initial: 0.0}
    previous = {}
    sequence = 0
    expanded = 0
    while frontier:
        _, cost, _, state = heapq.heappop(frontier)
        node, incoming = state
        if cost != best[state]:
            continue
        expanded += 1
        if node == goal:
            edges = []
            while state != initial:
                state, edge = previous[state]
                edges.append(edge)
            return Route(list(reversed(edges)), cost, expanded)

        for edge in graph.outgoing.get(node, []):
            if incoming and not permits_turn(graph, incoming, edge):
                continue
            weight = edge.seconds + penalties.get(edge.key, 0.0) if metric == "time" else edge.length_m
            candidate = cost + weight
            successor = (edge.end, edge)
            if candidate < best.get(successor, math.inf):
                sequence += 1
                best[successor] = candidate
                previous[successor] = (state, edge)
                heapq.heappush(frontier, (candidate + heuristic(edge.end), candidate, sequence, successor))
    return None


def via_way_candidates(route: Route, restrictions: list[dict]) -> list[int]:
    """Flag crossings of via-way relations for manual audit."""
    ways = {edge.way for edge in route.edges}
    result = []
    for relation in restrictions:
        if not restriction_kind(relation.get("tags", {})):
            continue
        members = relation.get("members", [])
        via_ways = {member["ref"] for member in members if member["role"] == "via" and member["type"] == "way"}
        from_ways = {member["ref"] for member in members if member["role"] == "from"}
        if via_ways & ways and from_ways & ways:
            result.append(relation["id"])
    return sorted(result)
