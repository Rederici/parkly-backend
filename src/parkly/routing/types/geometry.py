from dataclasses import dataclass

__all__ = [
    "Area",
    "LatLon",
    "Polygon",
    "Polyline",
    "Ring",
]


@dataclass(frozen=True, slots=True)
class LatLon:
    lat: float
    lon: float

    def __post_init__(self) -> None:
        if not -90.0 <= self.lat <= 90.0:
            raise ValueError(f"lat вне диапазона: {self.lat}")
        if not -180.0 <= self.lon <= 180.0:
            raise ValueError(f"lon вне диапазона: {self.lon}")


type Polyline = tuple[LatLon, ...]


@dataclass(frozen=True, slots=True)
class Ring:
    geometry: Polyline

    def __post_init__(self) -> None:
        if len(self.geometry) < 3:
            raise ValueError("Ring требует минимум 3 вершины")
        if self.geometry[0] == self.geometry[-1]:
            raise ValueError("Первая и последняя вершины не должны совпадать")


@dataclass(frozen=True, slots=True)
class Polygon:
    exterior: Ring
    holes: tuple[Ring, ...]


@dataclass(frozen=True, slots=True)
class Area:
    polygons: tuple[Polygon, ...]

    def __post_init__(self) -> None:
        if not self.polygons:
            raise ValueError("Area требует хотя бы один полигон")
