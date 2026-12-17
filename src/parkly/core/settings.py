from datetime import timedelta
from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class PostgresConfig(BaseModel):
    host: str
    port: int = 5432
    username: str
    password: SecretStr
    name: str = "parkly"

    def get_url(self, sync: bool = False) -> str:
        driver = "psycopg" if sync else "asyncpg"
        return f"postgresql+{driver}://{self.username}:{self.password.get_secret_value()}@{self.host}:{self.port}/{self.name}"


class DgisConfig(BaseModel):
    api_key: SecretStr
    api_base_url: str = "https://catalog.api.2gis.com"
    default_region_id: int = 32  # 32 is Moscow
    timeout: timedelta = timedelta(seconds=5)

    @field_validator("api_base_url")
    @classmethod
    def url_valitdation(cls, v: str) -> str:
        return str(HttpUrl(v)).rstrip("/")


class RecommendationConfig(BaseModel):
    """Откуда брать дороги и парковки для подбора."""

    roads_path: Path = Path("data/osm/moscow-center.osm")
    parking_source: Literal["database", "file"] = "database"
    parking_path: Path = Path("data/processed/parkings.json")
    # Границы карты дорог: юг, запад, север, восток
    area: tuple[float, float, float, float] = (55.738, 37.570, 55.776, 37.650)
    max_snap_distance_m: float = 100.0  # дальше от дороги точку не привязываем


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    postgres: PostgresConfig
    dgis: DgisConfig
    recommendation: RecommendationConfig = RecommendationConfig()

    @classmethod
    @cache
    def get(cls) -> Self:
        return cls.load()

    @classmethod
    def load(cls) -> Self:
        return cls()  # pyright: ignore[reportCallIssue]
