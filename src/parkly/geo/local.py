"""Поиск адреса без ключа 2ГИС: ищем среди адресов парковок из нашего каталога."""

import json
from functools import cache

from parkly.core.settings import Settings
from parkly.geo.schemas import GeocodeItem, GeocodeResponse, Point, SuggestItem, SuggestResponse

# Эти слова люди пишут по-разному, поэтому в сравнении они не участвуют
IGNORED = {"улица", "ул", "переулок", "пер", "дом", "д", "москва", "г", "проспект", "площадь", "строение", "стр"}


def is_real_key(api_key: str) -> bool:
    return api_key not in ("", "not_set", "your_2gis_api_key_here")


def suggest(query: str, limit: int) -> SuggestResponse:
    items = [
        SuggestItem(id=address, title=address, full_address=address, type="building", point=point)
        for address, point in _find(query)[:limit]
    ]
    return SuggestResponse(items=items, total=len(items))


def geocode(query: str, limit: int) -> GeocodeResponse:
    items = [GeocodeItem(id=address, name=address, point=point) for address, point in _find(query)[:limit]]
    return GeocodeResponse(items=items, total=len(items))


def _find(query: str) -> list[tuple[str, Point]]:
    """Адреса, в которых есть начало каждого слова из запроса."""
    wanted = _words(query)
    if not wanted:
        return []
    return [
        (address, point)
        for address, words, point in _addresses()
        if all(any(word.startswith(part) for word in words) for part in wanted)
    ]


def _words(text: str) -> list[str]:
    clean = text.lower().replace("ё", "е").replace(",", " ").replace(".", " ")
    return [word for word in clean.split() if word not in IGNORED]


@cache
def _addresses() -> list[tuple[str, list[str], Point]]:
    config = Settings.get().recommendation
    south, west, north, east = config.area
    with config.parking_path.open(encoding="utf-8") as source:
        records = json.load(source)
    found = {
        record["address"]: Point(lat=record["lat"], lon=record["lon"])
        for record in records
        if record["address"] and south <= record["lat"] <= north and west <= record["lon"] <= east
    }
    return [(address, _words(address), point) for address, point in sorted(found.items())]
