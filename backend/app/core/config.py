from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "local"
    app_name: str = "Chatbot Fact Checker"
    backend_cors_origins: str = "http://localhost:5173,http://localhost:3000"
    redis_url: str | None = "redis://localhost:6379/0"
    cache_ttl_seconds: int = 3600
    lock_ttl_seconds: int = 30
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1)
    max_upload_files: int = Field(default=5, ge=0)
    llm_provider: str = "mock"
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen3:8b"

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.backend_cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
