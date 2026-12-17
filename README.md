# Parkly Backend

Бэкенд сервиса умного поиска парковок в Москве (**Parkly**).

## Архитектура и технологии

- **FastAPI** — HTTP REST API
- **SQLAlchemy 2.0 (async)** + **asyncpg** — работа с PostgreSQL / PostGIS
- **Alembic** — миграции базы данных
- **2GIS Catalog API (Geosuggest & Geocoder)** — поисковые подсказки адресов, прямое и обратное геокодирование с ограничением по Москве (`region_id=32`)
- **Собственный Routing Engine** — маршрутизация по графу OpenStreetMap: CSR, R-tree, Dijkstra, A* и матрицы
- **Valhalla** — внешний HTTP-адаптер маршрутизации, сохранённый для совместимости
- **Pytest** + **Respx** — асинхронное тестирование с мокированием внешних HTTP-запросов

---

## Быстрый старт

### 1. Настройка окружения
Скопируйте пример конфигурации и укажите ваш ключ 2GIS:
```bash
cp .env.example .env
```

### 2. Запуск инфраструктуры (PostgreSQL + Valhalla)
```bash
docker compose up -d
```

### 3. Запуск сервера разработки
```bash
uv run uvicorn parkly.main:app --reload --port 8000
```
Интерактивная документация Swagger UI доступна по адресу: [http://localhost:8000/docs](http://localhost:8000/docs).

---

## API Эндпоинты

| Метод | Путь | Описание |
|---|---|---|
| `POST` | `/health`, `/api/v1/health` | Проверка жизнеспособности сервиса |
| `GET` | `/api/v1/suggest?q=...` | Автодополнение адресов (2GIS Geosuggest, Москва) |
| `GET` | `/api/v1/geocode?q=...` | Прямое геокодирование (адрес → координаты) |
| `GET` | `/api/v1/geocode?lat=...&lon=...` | Обратное геокодирование (координаты → адрес) |
| `GET` | `/api/v1/geocode/reverse?lat=...&lon=...` | Явное обратное геокодирование |

---

## Локальный Routing Engine

`parkly.routing.engine.LocalRoutingEngine` реализует `RouteMatrixEngine` поверх собственного графа:

- граф хранится в CSR (`offsets`/`targets`), геометрия сегментов — отдельно;
- пространственный поиск выполняется через R-tree (`rtree`);
- координаты привязываются к проекции на геометрию ребра, включая виртуальные вершины;
- `route()` использует A*, `matrix()` — Dijkstra;
- веса рёбер зависят от `TravelMode` и могут переопределяться динамическим провайдером без пересборки графа.

```python
from parkly.routing.engine import LocalRoutingEngine
from parkly.routing.types import LatLon, TravelMode

engine = LocalRoutingEngine.from_osm_xml("moscow.osm")

route = await engine.route(
    LatLon(55.7539, 37.6208),
    LatLon(55.7312, 37.6020),
    TravelMode.DRIVING,
)
```

XML-экстракт OSM можно получить из PBF через `osmium`:

```bash
osmium cat moscow.osm.pbf -o moscow.osm
```

Граф и R-tree загружаются один раз при создании движка и переиспользуются между запросами;
тяжёлые вычисления выполняются в отдельном потоке и не блокируют event loop.

---

## Тестирование

Запуск набора тестов:
```bash
pytest -v
```
