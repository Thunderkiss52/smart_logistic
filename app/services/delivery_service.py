from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.enums import NotificationStatus
from app.providers import ProviderFactory, TemporaryProviderError
from app.repositories.notification_repository import NotificationRepository


@dataclass(frozen=True)
class DeliveryResult:
    should_retry: bool
    priority: int


class DeliveryService:
    def __init__(self, session: Session, provider_factory: ProviderFactory | None = None):
        self.session = session
        self.repository = NotificationRepository(session)
        self.provider_factory = provider_factory or ProviderFactory()
        self.settings = get_settings()

    def deliver(self, notification_id: str) -> DeliveryResult:
        notification = self.repository.get_for_update(notification_id)
        if notification is None:
            return DeliveryResult(should_retry=False, priority=1)

        priority = self.repository._queue_priority(notification.priority)
        if notification.status in {NotificationStatus.DELIVERED.value, NotificationStatus.DROPPED.value}:
            return DeliveryResult(should_retry=False, priority=priority)

        provider = self.provider_factory.build(notification.channel, self.session)
        try:
            result = provider.send(notification)
            self.repository.mark_sent(notification, result.provider_message_id)
            if result.final_status == NotificationStatus.DELIVERED:
                self.repository.mark_delivered(notification)
            else:
                self.repository.mark_dropped(notification, result.error or "Provider rejected message")
            self.session.commit()
            return DeliveryResult(should_retry=False, priority=priority)
        except TemporaryProviderError as exc:
            retry_count = self.repository.register_retry(notification, str(exc))
            if retry_count >= self.settings.max_delivery_attempts:
                self.repository.mark_dropped(notification, "Retry limit exceeded")
                self.session.commit()
                return DeliveryResult(should_retry=False, priority=priority)
            self.session.commit()
            return DeliveryResult(should_retry=True, priority=priority)
