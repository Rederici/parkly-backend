# Данные для интеграционных тестов

`moscow-center.osm.pbf` — небольшой экстракт центра Москвы, из которого
контейнер Valhalla строит граф.

```bash
cd tests/data
curl -L --fail -o central-fed-district-latest.osm.pbf https://download.geofabrik.de/russia/central-fed-district-latest.osm.pbf
docker run --rm -v "${PWD}:/data" --entrypoint osmium iboates/osmium extract -b 37.55,55.70,37.70,55.80 /data/central-fed-district-latest.osm.pbf -o /data/moscow-center.osm.pbf --overwrite
```

Границы (`lon_min`,`lat_min`,`lon_max`,`lat_max`) должны накрывать все точки,
которые используют тесты: Красная площадь, Третьяковка, Парк Горького,
Пушкинская площадь. Экстракт такого размера весит порядка десятка мегабайт.

Первый запуск строит граф, результат кэшируется в
`tests/data/.valhalla-cache/` и переиспользуется, пока PBF не изменится.

Добавьте в `.gitignore`:

```
tests/data/.valhalla-cache/
tests/data/*.osm.pbf
```