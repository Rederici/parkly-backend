from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file="../../.env", extra="ignore")
    db_username: str
    db_password: str
    db_name: str
    db_host: str
    db_port: int

    @computed_field
    @property
    def db_url(self) -> str:
        return f"postgresql://{self.db_username}:{self.db_password}@{self.db_host}:{self.db_port}/{self.db_name}"


config = Config()
