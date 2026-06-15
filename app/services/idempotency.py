import hashlib
import json

from redis import Redis

from app.core.config import get_settings
from app.schemas.notifications import BulkNotificationRequest


class IdempotencyConflict(Exception):
    pass


class IdempotencyInProgress(Exception):
    pass


class IdempotencyStore:
    def __init__(self, redis_client: Redis | None = None):
        settings = get_settings()
        self.redis = redis_client or Redis.from_url(settings.redis_url, decode_responses=True)
        self.ttl_seconds = settings.idempotency_ttl_seconds

    def acquire(self, key: str, request_hash: str) -> None:
        lock_key = self._lock_key(key)
        was_acquired = self.redis.set(lock_key, request_hash, nx=True, ex=self.ttl_seconds)
        if not was_acquired:
            stored_hash = self.redis.get(lock_key)
            if stored_hash != request_hash:
                raise IdempotencyConflict("Idempotency key is already used for another payload")
            raise IdempotencyInProgress("Request with this idempotency key is still being created")

    def release(self, key: str) -> None:
        self.redis.delete(self._lock_key(key))

    @staticmethod
    def _lock_key(key: str) -> str:
        return f"idempotency:{key}:lock"


def build_request_hash(payload: BulkNotificationRequest) -> str:
    raw = json.dumps(payload.model_dump(mode="json"), sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
