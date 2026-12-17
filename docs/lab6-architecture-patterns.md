# Практическая работа № 6. Архитектура Parkly Backend и паттерн «Наблюдатель»

Вариант 3. Паттерн применяется в сценарии `GET /api/v1/parking/search`.

## Компоненты бэкенда до изменения

Схемы описывают исходный коммит `5d038b5`, от которого создана ветка практической.

### HTTP API и 2ГИС

```mermaid
flowchart TB
    Caller(["Клиент Parkly"]) --> App

    subgraph HTTP["HTTP API"]
        App["FastAPI<br/>main.py"] --> Health["GET /health<br/>api/health.py"]
        App --> Api["/api<br/>api/router.py"]
        Api --> V1["/v1<br/>api/v1.py"]
        V1 --> Geo["Подсказки и геокодирование<br/>geo/router.py"]
        V1 --> Parking["Поиск и карточка парковки<br/>parking/router.py"]
    end

    subgraph GIS["Интеграция с 2ГИС"]
        Geo --> Adapter["DgisAdapter<br/>dgis/dgis.py"]
        Parking --> Repository["TwoGisRepository<br/>dgis/repository.py"]
        Repository --> Client["TwoGisClient<br/>dgis/client.py"]
    end

    Adapter -->|через httpx.AsyncClient| Catalog["2ГИС Catalog API"]
    Client -->|HTTP| Catalog
```

Адаптер и репозиторий подключаются к своим роутерам через `Depends` в [dgis/dependencies.py](../src/parkly/dgis/dependencies.py). Адаптер нормализует данные в [модели для геокодирования](../src/parkly/geo/schemas.py). Репозиторий обрабатывает пагинацию и преобразует ответы 2ГИС в [модели парковок](../src/parkly/parking/schemas.py), которые также использует [ранжирование](../src/parkly/parking/ranking.py). Приложение регистрирует [обработчики ошибок](../src/parkly/core/http/exceptions.py), а эндпоинт `/health` использует [общий журнал](../src/parkly/core/logger.py).

### Маршрутизация

```mermaid
flowchart TB
    Local["LocalRoutingEngine<br/>routing/engine/engine.py"]
    Valhalla["ValhallaHttpClient<br/>routing/valhalla/client.py"]
    Ports["RouteMatrixEngine / RoutingEngine<br/>routing/ports.py"]
    Local -.->|route, matrix, status| Ports
    Valhalla -.->|также isochrone| Ports
    Valhalla --> Server["Сервис Valhalla"]

    Local -->|from_network| Builder["build_graph<br/>builder.py"]
    Builder -->|читает| Network["RoadNetwork<br/>source.py"]
    Builder -->|собирает| CSR["CsrGraph / CsrView<br/>csr.py"]

    Local -->|route| Resolver["GraphResolver<br/>resolver.py"]
    Local -->|route| Virtual["VirtualGraphBuilder / VirtualGraph<br/>virtual.py"]
    Local -->|route| Search["A* / Дейкстра<br/>pathfinding.py"]
    Local -->|route| Result["RouteBuilder<br/>route.py"]
    Local -->|matrix| Matrix["MatrixBuilder<br/>matrix.py"]

    Resolver -->|использует| Index["Пространственный индекс<br/>spatial.py"]
    Resolver -->|читает| CSR
    Virtual -->|строит поверх CsrView| CSR
    Search -->|обходит через SearchGraph| Virtual
```

`GraphResolver` привязывает координаты к дорожным сегментам. `VirtualGraphBuilder` добавляет точки запроса поверх представления базового графа. На полученном `VirtualGraph` алгоритм ищет путь, а `RouteBuilder` собирает итоговый маршрут. При расчёте матрицы `MatrixBuilder` сам вызывает привязку точек, строит виртуальный граф и запускает Дейкстру. Обе реализации маршрутизации используют [общие типы результатов](../src/parkly/routing/types/engine.py).

[Расчёт тарифа](../src/parkly/parking/tariff.py), ранжирование и маршрутизация доступны как самостоятельные подсистемы. [DBManager](../src/parkly/core/database/manager.py) управляет сессиями SQLAlchemy для PostgreSQL. Эти компоненты в базовой версии не участвуют в обработке `/api/v1/parking/search`.

## Поиск парковок с наблюдателем

```mermaid
sequenceDiagram
    participant Client as Клиент
    participant API as Роутер парковок
    participant Search as ParkingSearchService
    participant Repo as TwoGisRepository
    participant Observer as Подписчик

    Client->>API: GET /api/v1/parking/search
    API->>Search: search с параметрами запроса
    Search->>Repo: search с той же пагинацией
    alt Поиск завершился успешно
        Repo-->>Search: ParkingSearchResponse
        loop Каждый подключённый подписчик
            Search->>Observer: ParkingSearchCompleted
        end
        Search-->>API: ParkingSearchResponse
        API-->>Client: HTTP 200
    else Ошибка 2ГИС
        Repo-->>Search: Исключение
        Search-->>API: Исключение
        API-->>Client: HTTP 502 для ошибки запроса 2ГИС
    end
```

В базовой версии роутер вызывает репозиторий напрямую. В новой версии сервис поиска публикует событие с длительностью обращения к репозиторию и количеством элементов в ответе. Успешный поиск с пустой выдачей также даёт событие. Подписчики подключаются при сборке зависимости FastAPI и вызываются последовательно перед возвратом ответа. При исключении подписчика сервис продолжает рассылку и возвращает результат поиска.

## Разбор по SOLID

| Принцип | Как он проявляется в поиске парковок |
| --- | --- |
| SRP | Роутер отвечает за HTTP-контракт, репозиторий за данные 2ГИС, сервис за сценарий поиска, подписчик за запись в журнал. |
| OCP | Новый обработчик добавляется при сборке сервиса. Для этого достаточно передать ещё один обработчик события. |
| LSP | Любой репозиторий, который соблюдает контракт поиска и возвращает `ParkingSearchResponse`, подставляется в сервис. Журналирующий и тестовые подписчики подставляются по одному контракту вызова. |
| ISP | Сервису достаточно операции `search`. Операция `by_id` нужна сценарию карточки и в контракт поиска не входит. |
| DIP | Сервис принимает репозиторий через протокол `ParkingSearchRepository`, а обработчики через `ParkingSearchObserver`. Конкретные зависимости подставляются при сборке в FastAPI. |

Подписчики выполняются синхронно в рамках запроса. Для этой реализации достаточно короткой операции записи в журнал. Измеряемое время относится к обращению к репозиторию и включает его обработку данных, а время работы подписчиков в него не входит.

## Проверка сценария

- [Тесты сервиса](../tests/parking/test_search.py) проверяют, что два подписчика получают одно событие и что исключение обработчика не прерывает рассылку.
- [Тесты HTTP-поиска](../tests/parking/test_search_2gis.py) проверяют форму ответа, пагинацию 2ГИС, журналирование для полной и пустой выдачи, а также отсутствие события об успехе при ответе HTTP 502.

Результат полного прогона без Docker — 180 тестов прошли, 26 интеграционных тестов исключены настройкой pytest. Для тестов геокодирования использованы тестовые значения конфигурации PostgreSQL и 2ГИС.
