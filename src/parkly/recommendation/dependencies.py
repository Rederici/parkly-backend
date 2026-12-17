"""Собирает сервис подбора. Дороги и парковки загружаются один раз, при первом запросе."""

import gzip
from functools import cache
from typing import Annotated

from fastapi import Depends

from parkly.core.database.manager import DBManager
from parkly.core.settings import Settings
from parkly.recommendation.catalog import DatabaseParkingCatalog, FileParkingCatalog, ParkingCatalog
from parkly.recommendation.service import Area, RecommendationService
from parkly.routing.engine import LocalRoutingEngine, RoutingConfig, parse_osm_xml


@cache
def get_engine() -> LocalRoutingEngine:
    config = Settings.get().recommendation
    routing = RoutingConfig(
        search_radius_m=config.max_snap_distance_m,
        max_snap_distance_m=config.max_snap_distance_m,
    )
    opener = gzip.open if config.roads_path.suffix == ".gz" else open
    with opener(config.roads_path, "rb") as roads:
        return LocalRoutingEngine.from_network(parse_osm_xml(roads.read()), config=routing)


@cache
def get_catalog() -> ParkingCatalog:
    settings = Settings.get()
    if settings.recommendation.parking_source == "file":
        return FileParkingCatalog(settings.recommendation.parking_path)
    return DatabaseParkingCatalog(DBManager(settings.postgres.get_url()))


def get_recommendation_service() -> RecommendationService:
    area = Area(*Settings.get().recommendation.area)
    return RecommendationService(get_catalog(), get_engine(), area)


type RecommendationServiceDep = Annotated[RecommendationService, Depends(get_recommendation_service)]
