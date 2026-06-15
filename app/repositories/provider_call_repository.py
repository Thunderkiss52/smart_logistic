from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import ProviderCall


class ProviderCallRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_idempotency_key(self, provider: str, idempotency_key: str) -> ProviderCall | None:
        statement = select(ProviderCall).where(
            ProviderCall.provider == provider,
            ProviderCall.idempotency_key == idempotency_key,
        )
        return self.session.scalars(statement).first()

    def record_once(
        self,
        provider: str,
        idempotency_key: str,
        channel: str,
        recipient_id: str,
        message: str,
        provider_message_id: str,
        final_status: str,
        error: str | None,
    ) -> ProviderCall:
        existing = self.get_by_idempotency_key(provider, idempotency_key)
        if existing is not None:
            return existing

        provider_call = ProviderCall(
            provider=provider,
            idempotency_key=idempotency_key,
            channel=channel,
            recipient_id=recipient_id,
            message=message,
            provider_message_id=provider_message_id,
            final_status=final_status,
            error=error,
        )
        self.session.add(provider_call)
        try:
            self.session.flush()
            return provider_call
        except IntegrityError:
            self.session.rollback()
            existing_after_race = self.get_by_idempotency_key(provider, idempotency_key)
            if existing_after_race is None:
                raise
            return existing_after_race
