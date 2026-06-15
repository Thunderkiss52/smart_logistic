from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.notifications import BulkNotificationRequest, BulkNotificationResponse, NotificationStatusResponse
from app.services.idempotency import IdempotencyConflict, IdempotencyInProgress
from app.services.notification_service import NotificationService

router = APIRouter()


@router.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post(
    "/notifications/bulk",
    response_model=BulkNotificationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["notifications"],
)
def create_bulk_notifications(
    payload: BulkNotificationRequest,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    session: Session = Depends(get_db),
) -> BulkNotificationResponse:
    service = NotificationService(session)
    try:
        result = service.create_bulk(payload, idempotency_key=idempotency_key)
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except IdempotencyInProgress as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if result.duplicate:
        response.status_code = status.HTTP_200_OK
    return result


@router.get(
    "/subscribers/{recipient_id}/notifications",
    response_model=list[NotificationStatusResponse],
    tags=["notifications"],
)
def get_subscriber_notifications(
    recipient_id: str,
    session: Session = Depends(get_db),
) -> list[NotificationStatusResponse]:
    service = NotificationService(session)
    return service.get_recipient_history(recipient_id)
