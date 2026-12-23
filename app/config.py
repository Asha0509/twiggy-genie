from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": .env also holds keys for later phases (LLM, ORDER_SPEED).
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    test_database_url: str = ""

    @field_validator("database_url", "test_database_url")
    @classmethod
    def use_psycopg3(cls, url: str) -> str:
        # Neon hands out postgresql://, which SQLAlchemy maps to psycopg2; we install psycopg 3.
        return url.replace("postgresql://", "postgresql+psycopg://", 1)


settings = Settings()
