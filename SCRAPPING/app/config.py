"""Configuration centralisée du service Scraper & Vector Sync."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "SmartCampus Scraper & Vector Sync Service"
    APP_VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    # Base de données PostgreSQL + pgvector
    POSTGRES_USER: str = "smartcampus"
    POSTGRES_PASSWORD: str = "smartcampus_password"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "smartcampus"
    DATABASE_URL: str = ""

    # Données & Modèles
    DATA_DIR: Path = Path("data")
    EMBEDDING_MODEL: str = "intfloat/multilingual-e5-small"
    PARENT_MIN_CHARS: int = 350
    PARENT_MAX_CHARS: int = 1800
    CHILD_MIN_CHARS: int = 160
    CHILD_MAX_CHARS: int = 450
    MIN_CHUNK_CHARS: int = 60
    EMBEDDING_BATCH_SIZE: int = 32
    REQUEST_DELAY_SECONDS: float = 0.4

    # Worker de synchronisation en arrière-plan
    WORKER_ENABLED: bool = True
    SYNC_POLL_INTERVAL_SECONDS: float = 2.0
    RECOVER_STALE_JOBS_ON_START: bool = True

    def get_dsn(self) -> str:
        """Construit le DSN PostgreSQL (compatible psycopg3)."""
        if self.DATABASE_URL:
            dsn = self.DATABASE_URL
            if dsn.startswith("postgresql+psycopg2://"):
                dsn = "postgresql://" + dsn[len("postgresql+psycopg2://"):]
            elif dsn.startswith("postgresql+psycopg://"):
                dsn = "postgresql://" + dsn[len("postgresql+psycopg://"):]
            return dsn
        return (
            f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


settings = Settings()
