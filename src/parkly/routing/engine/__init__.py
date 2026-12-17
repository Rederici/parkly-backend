"""Публичный API локального Routing Engine.

Пакет объединяет хранение дорожного графа в CSR, пространственный индекс R-tree,
привязку координат, алгоритмы Dijkstra/A* и построение маршрутов и матриц.
Основная точка входа — :class:`LocalRoutingEngine`.
"""

from .builder import ROAD_CLASS_ORDER, build_graph
from .config import RoutingConfig, SearchAlgorithm
from .csr import CsrGraph, CsrView, EdgeInfo, OutgoingEdges
from .engine import LocalRoutingEngine
from .geometry import GeometryStore, Projection
from .osm import load_osm_xml, parse_osm_xml
from .pathfinding import SearchResult, a_star, dijkstra
from .profiles import DEFAULT_PROFILES, TravelProfile, TravelProfiles
from .resolver import GraphResolver, Snap
from .source import RoadClass, RoadNetwork, RoadNode, RoadSegment
from .spatial import RTreeSpatialIndex, SpatialIndex
from .virtual import VirtualGraph, VirtualGraphBuilder
from .weights import EdgeWeights, StaticEdgeWeights

__all__ = [
    "DEFAULT_PROFILES",
    "ROAD_CLASS_ORDER",
    "CsrGraph",
    "CsrView",
    "EdgeInfo",
    "EdgeWeights",
    "GeometryStore",
    "GraphResolver",
    "LocalRoutingEngine",
    "OutgoingEdges",
    "Projection",
    "RTreeSpatialIndex",
    "RoadClass",
    "RoadNetwork",
    "RoadNode",
    "RoadSegment",
    "RoutingConfig",
    "SearchAlgorithm",
    "SearchResult",
    "Snap",
    "SpatialIndex",
    "StaticEdgeWeights",
    "TravelProfile",
    "TravelProfiles",
    "VirtualGraph",
    "VirtualGraphBuilder",
    "a_star",
    "build_graph",
    "dijkstra",
    "load_osm_xml",
    "parse_osm_xml",
]
