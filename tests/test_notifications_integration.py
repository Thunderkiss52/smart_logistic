import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine, init_db, wait_for_database
from app.main import app
from app.messaging.rabbitmq import RabbitTopology
from app.models.entities import ProviderCall
from app.services.outbox_service import OutboxPublisher
from app.worker import DeliveryWorker


@pytest.fixture(autouse=True)
def clean_system():
    settings = get_settings()
    wait_for_database()
    init_db()

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    Redis.from_url(settings.redis_url, decode_responses=True).flushdb()
    topology = RabbitTopology(settings)
    topology.wait_until_ready()
    topology.purge()
    yield
    topology.purge()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.integration
def test_bulk_notification_is_delivered_once_with_status_history(client: TestClient):
    payload = {
        "channel": "sms",
        "message": "Route changed: loading starts at 15:30",
        "priority": "transactional",
        "recipient_ids": ["driver-100"],
    }

    response = client.post(
        "/api/v1/notifications/bulk",
        json=payload,
        headers={"Idempotency-Key": "route-change-001"},
    )

    assert response.status_code == 202
    body = response.json()
    assert body["duplicate"] is False
    assert body["accepted_count"] == 1

    OutboxPublisher().publish_pending()
    assert DeliveryWorker().process_one(timeout_seconds=3) is True

    history_response = client.get("/api/v1/subscribers/driver-100/notifications")
    assert history_response.status_code == 200
    notifications = history_response.json()

    assert len(notifications) == 1
    assert notifications[0]["current_status"] == "delivered"
    assert [item["status"] for item in notifications[0]["history"]] == [
        "queued",
        "sent",
        "delivered",
    ]
    assert notifications[0]["provider_message_id"].startswith("mock-sms-")

    with SessionLocal() as session:
        provider_call_count = session.scalar(select(func.count()).select_from(ProviderCall))
    assert provider_call_count == 1

    duplicate_response = client.post(
        "/api/v1/notifications/bulk",
        json=payload,
        headers={"Idempotency-Key": "route-change-001"},
    )
    assert duplicate_response.status_code == 200
    assert duplicate_response.json()["duplicate"] is True

    OutboxPublisher().publish_pending()
    assert DeliveryWorker().process_one(timeout_seconds=1) is False

    with SessionLocal() as session:
        provider_call_count_after_duplicate = session.scalar(select(func.count()).select_from(ProviderCall))
    assert provider_call_count_after_duplicate == 1


@pytest.mark.integration
def test_transactional_notification_overtakes_marketing_notification(client: TestClient):
    marketing_payload = {
        "channel": "email",
        "message": "Monthly promo",
        "priority": "marketing",
        "recipient_ids": ["client-marketing"],
    }
    transactional_payload = {
        "channel": "email",
        "message": "Access code: 4729",
        "priority": "transactional",
        "recipient_ids": ["client-transactional"],
    }

    assert client.post(
        "/api/v1/notifications/bulk",
        json=marketing_payload,
        headers={"Idempotency-Key": "marketing-001"},
    ).status_code == 202
    assert client.post(
        "/api/v1/notifications/bulk",
        json=transactional_payload,
        headers={"Idempotency-Key": "transactional-001"},
    ).status_code == 202

    OutboxPublisher().publish_pending()
    assert DeliveryWorker().process_one(timeout_seconds=3) is True

    transactional_history = client.get("/api/v1/subscribers/client-transactional/notifications").json()
    marketing_history = client.get("/api/v1/subscribers/client-marketing/notifications").json()

    assert transactional_history[0]["current_status"] == "delivered"
    assert marketing_history[0]["current_status"] == "queued"
