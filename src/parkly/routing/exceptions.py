"""Доменные ошибки маршрутизации.

Все ошибки наследуются от :class:`AppError` и могут быть отображены в HTTP-ответы
на транспортном слое.
"""

from parkly.core.exceptions import AppError


class RoutingError(AppError):
    """Базовая ошибка маршрутизации.

    Args:
        message: Необязательный текст ошибки. Если не задан, используется
            сообщение класса.
    """

    message = "Routing Engine Error"

    def __init__(self, message: str | None = None) -> None:
        """Сохраняет текст ошибки.

        Args:
            message: Необязательный текст. Если пуст, берётся `message` класса.
        """
        self.message = message or self.message
        self.kwargs = {}
        Exception.__init__(self, self.message)


class EngineUnavailable(RoutingError):
    """Движок маршрутизации недоступен."""

    message = "Routing Engine Unavailable"


class NoRouteFound(RoutingError):
    """Между точками не существует доступного маршрута."""

    message = "No route can be found"


class GraphNotLoaded(RoutingError):
    """Дорожный граф не загружен."""

    message = "Road graph is not loaded"


class SpatialIndexUnavailable(RoutingError):
    """Пространственный индекс не инициализирован."""

    message = "Spatial index is not initialized"


class SnapFailed(RoutingError):
    """Координату не удалось привязать к дорожной сети."""

    message = "Failed to snap coordinates to the road network"


class UnsupportedTravelMode(RoutingError):
    """Режим передвижения не поддерживается."""

    message = "Travel mode is not supported"


class InvalidLocation(RoutingError):
    """Переданы некорректные координаты или не `LatLon`."""

    message = "Invalid routing location"


class GeometryBuildError(RoutingError):
    """Не удалось построить геометрию результата."""

    message = "Failed to build result geometry"
