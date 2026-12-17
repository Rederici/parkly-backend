# Практическая работа № 6. Архитектура Parkly Backend и паттерн «Наблюдатель»

Вариант 3. Паттерн применяется в сценарии `GET /api/v1/parking/search`.

## Компоненты бэкенда до изменения

```mermaid
flowchart TB
    Client["Клиент Parkly"] --> API["FastAPI"]
    API --> Geo["Подсказки и геокодирование"]
    API --> Parking["Поиск и карточка парковки"]
    Geo --> Adapter["DgisAdapter"]
    Parking --> Repository["TwoGisRepository"]
    Repository --> HttpClient["TwoGisClient"]
    Adapter --> GIS["2ГИС Catalog API"]
    HttpClient --> GIS

    subgraph Modules["Другие подсистемы бэкенда"]
        Tariff["Расчёт тарифа"]
        Ranking["Ранжирование парковок"]
        RoutePort["RouteMatrixEngine / RoutingEngine"]
        Local["LocalRoutingEngine"]
        Valhalla["ValhallaHttpClient"]
        DB["DBManager / SQLAlchemy"]
    end

    Local -.->|реализует RouteMatrixEngine| RoutePort
    Valhalla -.->|реализует RoutingEngine| RoutePort
    Local --> Graph["Дорожная сеть RoadNetwork"]
    Valhalla --> Router["Сервис Valhalla"]
    DB --> Postgres[("PostgreSQL / PostGIS")]
```

`DgisAdapter` преобразует внешние ответы в модели Parkly. `TwoGisRepository` скрывает извлечение данных парковки и пагинацию 2ГИС. Протоколы маршрутизации описывают операции движков, а `VirtualGraphBuilder` собирает временное представление графа для расчёта маршрута. Модули тарифа, ранжирования, маршрутизации и БД существуют в бэкенде отдельно от HTTP-сценария поиска парковок.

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
