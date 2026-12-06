from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


# backend/.env, found from this file's location so it is read whatever folder the
# command is started from. "utf-8-sig" also accepts files saved by Windows editors with a BOM.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8-sig", extra="ignore")

    postgres_user: str = "zerorisipa"
    postgres_password: str = "zerorisipa"
    postgres_db: str = "zerorisipa"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    app_env: str = "dev"
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # Change the key in .env outside local development (e.g. `openssl rand -hex 32`).
    jwt_secret_key: str = "change-me-in-env"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # Cheia API pentru Google Gemini
    gemini_api_key: str = ""

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()