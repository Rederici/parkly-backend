from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database
    db_username: str = "postgres"
    db_password: str = "postgres"
    db_name: str = "parkly"
    db_host: str = "localhost"
    db_port: int = 5432

    # 2GIS API (Geosuggest & Geocoder)
    dgis_api_key: str = ""
    dgis_api_base_url: str = "https://catalog.api.2gis.com"
    dgis_default_region_id: int = 32  # 32 is Moscow
    dgis_timeout_seconds: float = 5.0

    @property
    def db_url(self) -> str:
        return f"postgresql://{self.db_username}:{self.db_password}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def database_url_asyncpg(self) -> str:
        return f"postgresql+asyncpg://{self.db_username}:{self.db_password}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def DATABASE_URL_asyncpg(self) -> str:
        return self.database_url_asyncpg


config = Settings()
Config = Settings
