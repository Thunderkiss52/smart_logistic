from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import Notification, NotificationBatch
from app.repositories.notification_repository import NotificationRepository
from app.schemas.notifications import (
    BulkNotificationRequest,
    BulkNotificationResponse,
    NotificationCreated,
    NotificationHistoryItem,
    NotificationStatusResponse,
)
from app.services.idempotency import (
    IdempotencyConflict,
    IdempotencyInProgress,
    IdempotencyStore,
    build_request_hash,
)
from app.services.outbox_service import OutboxPublisher


class NotificationService:
    def __init__(
        self,
        session: Session,
        idempotency_store: IdempotencyStore | None = None,
        outbox_publisher: OutboxPublisher | None = None,
    ):
        self.session = session
        self.repository = NotificationRepository(session)
        self.idempotency_store = idempotency_store or IdempotencyStore()
        self.outbox_publisher = outbox_publisher or OutboxPublisher()

    def create_bulk(
        self,
        payload: BulkNotificationRequest,
        idempotency_key: str | None,
    ) -> BulkNotificationResponse:
        request_hash = build_request_hash(payload) if idempotency_key else None
        if idempotency_key:
            existing = self.repository.get_batch_by_idempotency_key(idempotency_key)
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise IdempotencyConflict("Idempotency key is already used for another payload")
                return self._batch_response(existing, duplicate=True)
            self.idempotency_store.acquire(idempotency_key, request_hash or "")

        try:
            batch = self.repository.create_batch(
                channel=payload.channel.value,
                message=payload.message,
                priority=payload.priority.value,
                recipient_ids=payload.recipient_ids,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
            )
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            if not idempotency_key:
                raise
            existing = self.repository.get_batch_by_idempotency_key(idempotency_key)
            if existing is None:
                raise
            return self._batch_response(existing, duplicate=True)
        finally:
            if idempotency_key:
                self.idempotency_store.release(idempotency_key)

        self.outbox_publisher.publish_pending(limit=len(payload.recipient_ids), batch_id=batch.id)
        return self._batch_response(batch, duplicate=False)

    def get_recipient_history(self, recipient_id: str) -> list[NotificationStatusResponse]:
        notifications = self.repository.list_for_recipient(recipient_id)
        return [self._notification_response(notification) for notification in notifications]

    @staticmethod
    def _batch_response(batch: NotificationBatch, duplicate: bool) -> BulkNotificationResponse:
        return BulkNotificationResponse(
            batch_id=batch.id,
            duplicate=duplicate,
            accepted_count=batch.total_count,
            notifications=[
                NotificationCreated(
                    notification_id=notification.id,
                    recipient_id=notification.recipient_id,
                    status=notification.status,
                )
                for notification in batch.notifications
            ],
        )

    @staticmethod
    def _notification_response(notification: Notification) -> NotificationStatusResponse:
        return NotificationStatusResponse(
            notification_id=notification.id,
            batch_id=notification.batch_id,
            channel=notification.channel,
            priority=notification.priority,
            message=notification.message,
            current_status=notification.status,
            provider_message_id=notification.provider_message_id,
            retry_count=notification.retry_count,
            created_at=notification.created_at,
            updated_at=notification.updated_at,
            history=[
                NotificationHistoryItem(
                    status=item.status,
                    details=item.details,
                    created_at=item.created_at,
                )
                for item in notification.history
            ],
        )
