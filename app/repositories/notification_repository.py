import json
from uuid import uuid4

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, selectinload

from app.models.entities import Notification, NotificationBatch, NotificationStatusHistory, OutboxMessage
from app.models.enums import NotificationPriority, NotificationStatus


class NotificationRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_batch_by_idempotency_key(self, idempotency_key: str) -> NotificationBatch | None:
        statement = (
            select(NotificationBatch)
            .options(selectinload(NotificationBatch.notifications))
            .where(NotificationBatch.idempotency_key == idempotency_key)
        )
        return self.session.scalars(statement).first()

    def create_batch(
        self,
        channel: str,
        message: str,
        priority: str,
        recipient_ids: list[str],
        idempotency_key: str | None,
        request_hash: str | None,
    ) -> NotificationBatch:
        batch = NotificationBatch(
            id=str(uuid4()),
            channel=channel,
            message=message,
            priority=priority,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            total_count=len(recipient_ids),
        )
        self.session.add(batch)
        self.session.flush()

        queue_priority = self._queue_priority(priority)
        for recipient_id in recipient_ids:
            notification = Notification(
                id=str(uuid4()),
                batch_id=batch.id,
                recipient_id=recipient_id,
                channel=channel,
                message=message,
                priority=priority,
                status=NotificationStatus.QUEUED.value,
            )
            self.session.add(notification)
            self.session.flush()

            self.session.add(
                NotificationStatusHistory(
                    notification_id=notification.id,
                    status=NotificationStatus.QUEUED.value,
                    details="Accepted and waiting for provider dispatch",
                )
            )
            self.session.add(
                OutboxMessage(
                    id=str(uuid4()),
                    batch_id=batch.id,
                    notification_id=notification.id,
                    payload=json.dumps({"notification_id": notification.id}),
                    priority=queue_priority,
                    status="pending",
                )
            )

        self.session.flush()
        self.session.refresh(batch, attribute_names=["notifications"])
        return batch

    def list_for_recipient(self, recipient_id: str) -> list[Notification]:
        statement = (
            select(Notification)
            .options(selectinload(Notification.history))
            .where(Notification.recipient_id == recipient_id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
        )
        return list(self.session.scalars(statement).all())

    def get_for_update(self, notification_id: str) -> Notification | None:
        statement: Select[tuple[Notification]] = (
            select(Notification)
            .where(Notification.id == notification_id)
            .with_for_update()
        )
        return self.session.scalars(statement).first()

    def mark_sent(self, notification: Notification, provider_message_id: str) -> None:
        notification.status = NotificationStatus.SENT.value
        notification.provider_message_id = provider_message_id
        notification.last_error = None
        self.session.add(
            NotificationStatusHistory(
                notification_id=notification.id,
                status=NotificationStatus.SENT.value,
                details="Provider accepted the message",
            )
        )

    def mark_delivered(self, notification: Notification) -> None:
        notification.status = NotificationStatus.DELIVERED.value
        notification.last_error = None
        self.session.add(
            NotificationStatusHistory(
                notification_id=notification.id,
                status=NotificationStatus.DELIVERED.value,
                details="Provider confirmed delivery",
            )
        )

    def mark_dropped(self, notification: Notification, reason: str) -> None:
        notification.status = NotificationStatus.DROPPED.value
        notification.last_error = reason
        self.session.add(
            NotificationStatusHistory(
                notification_id=notification.id,
                status=NotificationStatus.DROPPED.value,
                details=reason,
            )
        )

    def register_retry(self, notification: Notification, reason: str) -> int:
        notification.retry_count += 1
        notification.status = NotificationStatus.QUEUED.value
        notification.last_error = reason
        self.session.add(
            NotificationStatusHistory(
                notification_id=notification.id,
                status=NotificationStatus.QUEUED.value,
                details=f"Retry scheduled: {reason}",
            )
        )
        return notification.retry_count

    @staticmethod
    def _queue_priority(priority: str) -> int:
        if priority == NotificationPriority.TRANSACTIONAL.value:
            return 10
        return 1
