class RoutingError(Exception):
    message = "Routing Engine Error"


class EngineUnavailable(RoutingError):
    message = "Routing Engine Unavailable"


class NoRouteFound(RoutingError):
    message = "No route can be found"
