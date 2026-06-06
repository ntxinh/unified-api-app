from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str
    queue_backend: str = "memory"  # "memory" | "servicebus"
    service_bus_connection_string: str = ""
    service_bus_queue_name: str = "webhook-events"
    encryption_key: str  # base64-encoded 32-byte Fernet key
    api_key_header: str = "X-Api-Key"
    base_url: str = "http://localhost:8000"
    app_env: str = "development"

    @property
    def state_secret(self) -> str:
        # Separate signing secret derived from the master key.
        return self.encryption_key + ":oauth-state"


@lru_cache
def get_settings() -> Settings:
    return Settings()
