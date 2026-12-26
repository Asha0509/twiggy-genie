from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": .env also holds keys read elsewhere (the LLM settings for Genie).
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    test_database_url: str = ""
    public_base_url: str = "http://localhost:8000"
    # 1 = real time. 60 = one minute passes every second, for demos.
    order_speed: float = 1

    @field_validator("database_url", "test_database_url")
    @classmethod
    def use_psycopg3(cls, url: str) -> str:
        # Neon hands out postgresql://, which SQLAlchemy maps to psycopg2; we install psycopg 3.
        return url.replace("postgresql://", "postgresql+psycopg://", 1)


settings = Settings()
