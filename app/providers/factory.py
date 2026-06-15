from sqlalchemy.orm import Session

from app.models.enums import Channel
from app.providers.mock import EmailProviderStub, SmsProviderStub


class ProviderFactory:
    def build(self, channel: str, session: Session):
        if channel == Channel.SMS.value:
            return SmsProviderStub(session)
        if channel == Channel.EMAIL.value:
            return EmailProviderStub(session)
        raise ValueError(f"Unsupported notification channel: {channel}")
