from pydantic import BaseModel, Field


class Point(BaseModel):
    lat: float = Field(..., description="Широта (latitude)")
    lon: float = Field(..., description="Долгота (longitude)")


class SuggestItem(BaseModel):
    id: str | None = Field(default=None, description="Идентификатор объекта в 2GIS")
    title: str = Field(..., description="Название / текст подсказки")
    subtitle: str | None = Field(default=None, description="Уточнение адреса / город")
    full_address: str | None = Field(default=None, description="Полный адрес")
    type: str | None = Field(default=None, description="Тип объекта (building, street, etc.)")
    point: Point | None = Field(default=None, description="Координаты объекта (если доступны)")


class SuggestResponse(BaseModel):
    items: list[SuggestItem] = Field(default_factory=list, description="Список подсказок")
    total: int = Field(default=0, description="Количество найденных подсказок")


class GeocodeItem(BaseModel):
    id: str | None = Field(default=None, description="Идентификатор объекта в 2GIS")
    name: str = Field(..., description="Короткое наименование (ул. Ленина, 1)")
    full_name: str | None = Field(default=None, description="Полное наименование с регионом")
    address: str | None = Field(default=None, description="Адрес объекта")
    type: str | None = Field(default=None, description="Тип объекта")
    point: Point = Field(..., description="Координаты объекта")


class GeocodeResponse(BaseModel):
    items: list[GeocodeItem] = Field(default_factory=list, description="Список геокодированных объектов")
    total: int = Field(default=0, description="Количество результатов")
