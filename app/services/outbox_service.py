import json

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.messaging.rabbitmq import QueuePublisher
from app.repositories.outbox_repository import OutboxRepository


class OutboxPublisher:
    def __init__(self, queue_publisher: QueuePublisher | None = None):
        self.settings = get_settings()
        self.queue_publisher = queue_publisher or QueuePublisher()

    def publish_pending(self, limit: int | None = None, batch_id: str | None = None) -> int:
        published = 0
        with SessionLocal() as session:
            repository = OutboxRepository(session)
            messages = repository.lock_pending(limit or self.settings.outbox_batch_size, batch_id=batch_id)
            for message in messages:
                try:
                    self.queue_publisher.publish(
                        payload=json.loads(message.payload),
                        priority=message.priority,
                    )
                    repository.mark_published(message)
                    published += 1
                except Exception as exc:  # pragma: no cover - depends on broker availability
                    repository.mark_failed(message, str(exc))
            session.commit()
        return published
