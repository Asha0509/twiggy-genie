from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    test_database_url: str = ""
    public_base_url: str = "http://localhost:8000"
    # 1 = real time. 60 = one minute passes every second, for demos.
    order_speed: float = 1
    # Genie's model: any OpenAI-compatible API (Ollama locally, Gemini when deployed).
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen3.5:9b"
    llm_api_key: str = "ollama"
    # Used when the main model fails or hits its limit.
    llm_fallback_base_url: str = ""
    llm_fallback_model: str = ""
    llm_fallback_api_key: str = ""

    @field_validator("database_url", "test_database_url")
    @classmethod
    def use_psycopg3(cls, url: str) -> str:
        # Neon hands out postgresql://, which SQLAlchemy maps to psycopg2; we install psycopg 3.
        return url.replace("postgresql://", "postgresql+psycopg://", 1)


settings = Settings()
