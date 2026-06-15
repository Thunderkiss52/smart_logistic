from enum import Enum


class Channel(str, Enum):
    SMS = "sms"
    EMAIL = "email"


class NotificationPriority(str, Enum):
    TRANSACTIONAL = "transactional"
    MARKETING = "marketing"


class NotificationStatus(str, Enum):
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"
    DROPPED = "dropped"


class OutboxStatus(str, Enum):
    PENDING = "pending"
    PUBLISHED = "published"
