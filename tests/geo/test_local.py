from parkly.geo import local
from parkly.geo.schemas import Point

STREETS = ["Большой Златоустинский переулок, дом 4", "улица Арбат, дом 10", "улица Новый Арбат, дом 15"]


def test_address_is_found_by_parts_of_words(monkeypatch):
    rows = [(name, local._words(name), Point(lat=55.75, lon=37.6)) for name in STREETS]
    monkeypatch.setattr(local, "_addresses", lambda: rows)

    assert [item.title for item in local.suggest("Большой Златоуст пер", 5).items] == [STREETS[0]]
    assert [item.name for item in local.geocode("ул. Арбат, 10", 5).items] == [STREETS[1]]
    assert local.suggest("Несуществующая", 5).items == []
