from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Notification Service"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://notifications:notifications@postgres:5432/notifications"
    redis_url: str = "redis://redis:6379/0"

    rabbitmq_url: str = "amqp://guest:guest@rabbitmq:5672/%2F"
    rabbitmq_exchange: str = "notifications"
    rabbitmq_send_queue: str = "notifications.send"
    rabbitmq_retry_queue: str = "notifications.retry"
    rabbitmq_retry_delay_ms: int = 5_000

    idempotency_ttl_seconds: int = 86_400
    max_delivery_attempts: int = 3
    worker_prefetch: int = 1
    outbox_batch_size: int = 100

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    return Settings()
