from typing import Protocol

from parkly.routing.types import TravelMode

from .csr import CsrGraph
from .geometry import FloatArray


class EdgeWeights(Protocol):
    def __call__(self, graph: CsrGraph, mode: TravelMode) -> FloatArray: ...


class StaticEdgeWeights:
    def __call__(self, graph: CsrGraph, mode: TravelMode) -> FloatArray:
        return graph.weights[mode]
