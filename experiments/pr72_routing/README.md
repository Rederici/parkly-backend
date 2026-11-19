# PR-72 — локальная маршрутизация Parkly

Экспериментальный модуль строит автомобильные маршруты до парковки на ограниченном графе OpenStreetMap. Дейкстра и A* реализованы в `routing.py`. Python 3.12 или новее, для локального расчёта достаточно стандартной библиотеки.

Из этой папки:

```powershell
python -B -m unittest -v test_routing
python -B route_cli.py --start 37.5842032 55.7549228 --finish 37.5930421 55.7549769
python -B experiment.py --output pr72-local.json
python -B experiment.py --ignore-barriers --output pr72-before-barriers.json
```

Координаты передаются как долгота и широта. `route_cli.py` возвращает статус, привязанные вершины, величины смещения, стоимость, геометрию, расстояние в метрах и статическое время в секундах. Граф и контрольные пары уже в репозитории. Граница снимка и источники записаны в файлах данных.

Для повторения внешнего сравнения укажите `DGIS_ROUTING_KEY` в окружении или в отдельном локальном файле. Сценарии запрашивают два режима и сохраняют только параметры без ключа, время запроса, HTTP-статус и нормализованный результат.

```powershell
python -B compare_2gis.py --env-file <путь-к-локальному-env> --output pr72-2gis.json
python -B render_maps.py --local pr72-local.json --before pr72-before-barriers.json --dgis pr72-2gis.json --output-dir report
```

Для построения карт нужен Matplotlib. Замеры времени поиска сравнивайте на одном компьютере. Режим 2ГИС с пробками зависит от времени запроса.

Снимок получен 19.11.2026 из [OSM API 0.6, bbox=37.583,55.748,37.608,55.762](https://api.openstreetmap.org/api/0.6/map?bbox=37.583,55.748,37.608,55.762). Формат подготовки описан в `prepare_osm.py`. © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright). [2ГИС Routing API](https://docs.2gis.com/api/navigation/routing/examples/routing).

Учебная модель учитывает одностороннее движение, часть правил доступа, статические барьеры и запреты поворота через одну вершину. Для интеграции потребуется расширить покрытие ограничений движения, улучшить привязку к дороге и проверить время на фактических поездках. См. [PR-72](https://denismalikov-1789578860613.atlassian.net/browse/PR-72).
