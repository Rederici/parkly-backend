# Parkly Backend

Бэкенд сервиса умного поиска парковок в Москве (**Parkly**).

## Архитектура и технологии

- **FastAPI** — HTTP REST API
- **SQLAlchemy 2.0 (async)** + **asyncpg** — работа с PostgreSQL / PostGIS
- **Alembic** — миграции базы данных
- **2GIS Catalog API (Geosuggest & Geocoder)** — поисковые подсказки адресов, прямое и обратное геокодирование с ограничением по Москве (`region_id=32`)
- **Valhalla** — локальный движок маршрутизации по графу OpenStreetMap (OSM)
- **Pytest** + **Respx** — асинхронное тестирование с мокированием внешних HTTP-запросов

---

## Быстрый старт

### 1. Настройка окружения
Скопируйте пример конфигурации и укажите ваш ключ 2GIS в `DGIS__API_KEY`.
Параметры `POSTGRES__*` используются приложением, а `DB_*` — Docker Compose:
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
| `GET` | `/api/v1/parking/search?lat=...&lon=...&radius_m=...` | Поиск парковок 2ГИС в радиусе |
| `GET` | `/api/v1/parking/{parking_id}` | Данные парковки 2ГИС |

В ответах парковок `capacity` — общая вместимость, `parking_type` — тип расположения
из 2ГИС, `level_count` — число уровней, `availability=unknown` — состояние свободных
мест неизвестно. Пустые значения означают, что 2ГИС не вернул данные.

Для аудита исходной выгрузки API Москвы без изменения координат:
```bash
python scripts/audit_parking_geodata.py --input data/raw/parkings.json --output-dir data/audit
```
Сводка и выборка для ручной проверки не подтверждают точность координат автоматически.

---

## Тестирование

Запуск набора тестов:
```bash
pytest -v
```
