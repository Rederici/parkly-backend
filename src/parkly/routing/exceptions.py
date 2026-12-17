from parkly.core.exceptions import AppError


class RoutingError(AppError):
    message = "Routing Engine Error"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.message
        self.kwargs = {}
        Exception.__init__(self, self.message)


class EngineUnavailable(RoutingError):
    message = "Routing Engine Unavailable"


class NoRouteFound(RoutingError):
    message = "No route can be found"


class GraphNotLoaded(RoutingError):
    message = "Road graph is not loaded"


class SpatialIndexUnavailable(RoutingError):
    message = "Spatial index is not initialized"


class SnapFailed(RoutingError):
    message = "Failed to snap coordinates to the road network"


class UnsupportedTravelMode(RoutingError):
    message = "Travel mode is not supported"


class InvalidLocation(RoutingError):
    message = "Invalid routing location"


class GeometryBuildError(RoutingError):
    message = "Failed to build result geometry"
