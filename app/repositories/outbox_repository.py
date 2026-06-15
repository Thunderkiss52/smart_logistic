from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import OutboxMessage
from app.models.enums import OutboxStatus


class OutboxRepository:
    def __init__(self, session: Session):
        self.session = session

    def lock_pending(self, limit: int, batch_id: str | None = None) -> list[OutboxMessage]:
        statement = (
            select(OutboxMessage)
            .where(OutboxMessage.status == OutboxStatus.PENDING.value)
            .order_by(OutboxMessage.priority.desc(), OutboxMessage.created_at.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        if batch_id is not None:
            statement = statement.where(OutboxMessage.batch_id == batch_id)
        return list(self.session.scalars(statement).all())

    def mark_published(self, message: OutboxMessage) -> None:
        message.status = OutboxStatus.PUBLISHED.value
        message.published_at = datetime.now(timezone.utc)
        message.last_error = None

    def mark_failed(self, message: OutboxMessage, error: str) -> None:
        message.attempts += 1
        message.last_error = error[:2_000]
