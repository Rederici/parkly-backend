"""Провайдеры весов рёбер.

Провайдер позволяет подменить базовые веса графа динамическими поправками
(пробки, ограничения, инциденты) без пересборки CSR и R-tree.
"""

from typing import Protocol

from parkly.routing.types import TravelMode

from .csr import CsrGraph
from .geometry import FloatArray


class EdgeWeights(Protocol):
    """Провайдер весов рёбер для режима передвижения.

    Провайдер вызывается при создании представления графа и возвращает
    массив длиной `edge_count`. Это точка подключения динамических
    факторов без изменения CSR.
    """

    def __call__(self, graph: CsrGraph, mode: TravelMode) -> FloatArray:
        """Возвращает веса рёбер для режима.

        Args:
            graph: CSR-граф.
            mode: Режим передвижения.

        Returns:
            Массив весов длиной `graph.edge_count`.
        """
        ...


class StaticEdgeWeights:
    """Провайдер, возвращающий базовые веса графа."""

    def __call__(self, graph: CsrGraph, mode: TravelMode) -> FloatArray:
        """Возвращает базовые веса режима.

        Args:
            graph: CSR-граф.
            mode: Режим передвижения.

        Returns:
            Массив базовых весов.
        """
        return graph.weights[mode]
