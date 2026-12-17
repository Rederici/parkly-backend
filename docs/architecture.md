# Архитектура проекта Parkly

Проект разделён на два репозитория — `parkly-backend` и `parkly-frontend`, а внутри код организован по доменно-модульному принципу.

```mermaid
flowchart TB
    User(["Пользователь / Браузер"]) --> FE

    subgraph Frontend["parkly-frontend (SvelteKit)"]
        FE["routes/+page.svelte"] --> FEGeo["lib/geo (SearchBox, place-search)"]
        FE --> FEMap["lib/map (map-focus)"]
        FE --> FERouting["lib/routing (маршруты)"]
        FEGeo --> FEApi["lib/api (HTTP-клиент)"]
        FERouting --> FEApi
    end

    FEApi -->|"REST /api/v1/*"| App

    subgraph Backend["parkly-backend (FastAPI)"]
        subgraph API["Слой HTTP API (api/)"]
            App["main.py (FastAPI)"] --> Health["health.py (/health)"]
            App --> V1["v1.py (/api/v1)"]
        end

        V1 --> GeoRouter["geo/router.py"]
        V1 --> ParkingRouter["parking/router.py"]
        V1 --> RecRouter["recommendation/router.py"]

        subgraph Domains["Доменные модули"]
            subgraph GeoDomain["geo"]
                GeoRouter --> GeoLocal["local.py (локальный фолбэк)"]
            end

            subgraph ParkingDomain["parking"]
                ParkingRouter --> ParkingSearch["search.py / observers.py (ветка lab6)"]
                ParkingModels["models.py, tariff.py, ranking.py"]
            end

            subgraph RecDomain["recommendation"]
                RecRouter --> RecService["service.py (подбор A -> B)"]
                RecService --> RecCatalog["catalog.py (ParkingCatalog)"]
            end

            subgraph RoutingDomain["routing"]
                RoutingPorts["ports.py (RouteMatrixEngine / RoutingEngine)"]
                LocalEngine["engine/ (OSM, CSR-граф, R-Tree, A*/Дейкстра)"]
                ValhallaClient["valhalla/ (ValhallaHttpClient)"]
                LocalEngine -.-> RoutingPorts
                ValhallaClient -.-> RoutingPorts
            end

            RecService --> LocalEngine
        end

        subgraph Infra["Интеграции и ядро"]
            Dgis["dgis/ (DgisAdapter, TwoGisRepository, TwoGisClient)"]
            Core["core/ (settings, logger, http/exceptions)"]
            DB["core/database/ (DBManager, SQLAlchemy)"]
        end

        GeoRouter --> Dgis
        ParkingRouter --> Dgis
        ParkingSearch --> Dgis
        RecCatalog --> DB
        App -.-> Core
    end

    Dgis -->|"HTTPS"| TwoGisAPI(["2GIS Catalog / Geosuggest API"])
    DB -->|"SQL"| Postgres[("PostgreSQL")]
    ValhallaClient -->|"HTTP"| Valhalla(["Valhalla Server"])
    LocalEngine -->|"чтение"| OSM[("OSM / дорожная сеть")]
```

## Уровни и модули

1. **Фронтенд (`parkly-frontend`)** — интерфейс карты и поиска, общается с бэкендом через `lib/api`.
2. **Домены бэкенда (`geo`, `parking`, `recommendation`, `routing`)** — изолированная бизнес-логика; `recommendation` объединяет каталог парковок и локальный маршрутизатор `routing/engine`.
3. **Инфраструктура и интеграции (`dgis`, `core`, `core/database`)** — работа с внешним 2ГИС API, PostgreSQL, настройками, логированием и HTTP-ошибками.
