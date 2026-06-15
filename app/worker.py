import json
import logging
import time

import pika

from app.core.config import get_settings
from app.core.database import SessionLocal, init_db, wait_for_database
from app.messaging.rabbitmq import RETRY_ROUTING_KEY, QueuePublisher, RabbitTopology
from app.services.delivery_service import DeliveryService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("pika").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


class DeliveryWorker:
    def __init__(self):
        self.settings = get_settings()
        self.topology = RabbitTopology(self.settings)
        self.publisher = QueuePublisher(self.topology)

    def process_one(self, timeout_seconds: int = 5) -> bool:
        connection = self.topology.connection()
        try:
            channel = connection.channel()
            self.topology.declare(channel)
            channel.basic_qos(prefetch_count=self.settings.worker_prefetch)
            deadline = time.monotonic() + timeout_seconds
            while time.monotonic() < deadline:
                method, properties, body = channel.basic_get(self.settings.rabbitmq_send_queue, auto_ack=False)
                if method is None:
                    time.sleep(0.2)
                    continue

                retry = False
                priority = properties.priority or 1
                try:
                    payload = json.loads(body.decode("utf-8"))
                    with SessionLocal() as session:
                        result = DeliveryService(session).deliver(payload["notification_id"])
                        retry = result.should_retry
                        priority = result.priority
                    if retry:
                        self.publisher.publish(payload, priority=priority, routing_key=RETRY_ROUTING_KEY)
                    channel.basic_ack(method.delivery_tag)
                    return True
                except Exception:
                    logger.exception("Failed to process notification message")
                    channel.basic_nack(method.delivery_tag, requeue=True)
                    return True
            return False
        finally:
            connection.close()

    def run_forever(self) -> None:
        logger.info("Delivery worker started")
        while True:
            try:
                self.process_one(timeout_seconds=5)
            except pika.exceptions.AMQPConnectionError:
                logger.warning("RabbitMQ is not available, retrying soon")
                time.sleep(2)


def main() -> None:
    wait_for_database()
    init_db()
    DeliveryWorker().run_forever()


if __name__ == "__main__":
    main()
