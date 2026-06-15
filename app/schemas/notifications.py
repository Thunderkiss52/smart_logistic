from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.enums import Channel, NotificationPriority, NotificationStatus


class BulkNotificationRequest(BaseModel):
    channel: Channel
    message: str = Field(min_length=1, max_length=5_000)
    recipient_ids: list[str] = Field(min_length=1, max_length=1_000)
    priority: NotificationPriority = NotificationPriority.MARKETING

    @field_validator("recipient_ids")
    @classmethod
    def recipient_ids_must_be_unique(cls, value: list[str]) -> list[str]:
        normalized = [recipient.strip() for recipient in value]
        if any(not recipient for recipient in normalized):
            raise ValueError("recipient id must not be empty")
        if len(set(normalized)) != len(normalized):
            raise ValueError("recipient ids must be unique")
        return normalized


class NotificationCreated(BaseModel):
    notification_id: str
    recipient_id: str
    status: NotificationStatus


class BulkNotificationResponse(BaseModel):
    batch_id: str
    duplicate: bool
    accepted_count: int
    notifications: list[NotificationCreated]


class NotificationHistoryItem(BaseModel):
    status: NotificationStatus
    details: str | None = None
    created_at: datetime


class NotificationStatusResponse(BaseModel):
    notification_id: str
    batch_id: str
    channel: Channel
    priority: NotificationPriority
    message: str
    current_status: NotificationStatus
    provider_message_id: str | None = None
    retry_count: int
    created_at: datetime
    updated_at: datetime
    history: list[NotificationHistoryItem]
