from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.entities import Notification
from app.models.enums import NotificationStatus
from app.repositories.provider_call_repository import ProviderCallRepository


class TemporaryProviderError(Exception):
    pass


class PermanentProviderError(Exception):
    pass


@dataclass(frozen=True)
class ProviderResult:
    provider_message_id: str
    final_status: NotificationStatus
    error: str | None = None


class BaseProviderStub:
    provider_name = "base"

    def __init__(self, session: Session):
        self.repository = ProviderCallRepository(session)

    def send(self, notification: Notification) -> ProviderResult:
        if notification.recipient_id.startswith("tempfail"):
            raise TemporaryProviderError("Provider is temporarily unavailable")

        final_status = NotificationStatus.DELIVERED
        error = None
        if "invalid" in notification.recipient_id.lower() or "[drop]" in notification.message:
            final_status = NotificationStatus.DROPPED
            error = "Provider rejected recipient address"

        provider_call = self.repository.record_once(
            provider=self.provider_name,
            idempotency_key=notification.id,
            channel=notification.channel,
            recipient_id=notification.recipient_id,
            message=notification.message,
            provider_message_id=f"{self.provider_name}-{notification.id}",
            final_status=final_status.value,
            error=error,
        )
        return ProviderResult(
            provider_message_id=provider_call.provider_message_id,
            final_status=NotificationStatus(provider_call.final_status),
            error=provider_call.error,
        )


class SmsProviderStub(BaseProviderStub):
    provider_name = "mock-sms"


class EmailProviderStub(BaseProviderStub):
    provider_name = "mock-email"
