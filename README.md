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

## Тестирование

Запуск набора тестов:
```bash
pytest -v
```
