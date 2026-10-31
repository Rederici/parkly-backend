from pydantic import BaseModel, Field


class Parking(BaseModel):
    id: str = Field(description="Идентификатор парковки")
    name: str = Field(description="Название парковки")
    address: str | None = Field(
        default=None,
        description="Адрес парковки",
    )
    point: "ParkingPoint" = Field(description="Координаты парковки")
    is_paid: bool | None = Field(
        default=None,
        description="Признак платной парковки, если известен",
    )
    capacity: int | None = Field(
        default=None,
        description="Вместимость парковки, если известна",
    )


class ParkingPoint(BaseModel):
    lat: float
    lon: float


class ParkingSearchResponse(BaseModel):
    items: list[Parking] = Field(default_factory=list)
    total: int = 0
