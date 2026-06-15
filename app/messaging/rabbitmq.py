import json
import time
from collections.abc import Iterable

import pika

from app.core.config import Settings, get_settings

SEND_ROUTING_KEY = "send"
RETRY_ROUTING_KEY = "retry"


class RabbitTopology:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def connection(self) -> pika.BlockingConnection:
        return pika.BlockingConnection(pika.URLParameters(self.settings.rabbitmq_url))

    def wait_until_ready(self, retries: int = 30, delay_seconds: float = 1.0) -> None:
        last_error: Exception | None = None
        for _ in range(retries):
            try:
                connection = self.connection()
                connection.close()
                return
            except pika.exceptions.AMQPError as exc:
                last_error = exc
                time.sleep(delay_seconds)
        raise RuntimeError("RabbitMQ is not available") from last_error

    def declare(self, channel: pika.adapters.blocking_connection.BlockingChannel) -> None:
        channel.exchange_declare(
            exchange=self.settings.rabbitmq_exchange,
            exchange_type="direct",
            durable=True,
        )
        channel.queue_declare(
            queue=self.settings.rabbitmq_send_queue,
            durable=True,
            arguments={"x-max-priority": 10},
        )
        channel.queue_bind(
            exchange=self.settings.rabbitmq_exchange,
            queue=self.settings.rabbitmq_send_queue,
            routing_key=SEND_ROUTING_KEY,
        )
        channel.queue_declare(
            queue=self.settings.rabbitmq_retry_queue,
            durable=True,
            arguments={
                "x-message-ttl": self.settings.rabbitmq_retry_delay_ms,
                "x-dead-letter-exchange": self.settings.rabbitmq_exchange,
                "x-dead-letter-routing-key": SEND_ROUTING_KEY,
                "x-max-priority": 10,
            },
        )
        channel.queue_bind(
            exchange=self.settings.rabbitmq_exchange,
            queue=self.settings.rabbitmq_retry_queue,
            routing_key=RETRY_ROUTING_KEY,
        )

    def purge(self) -> None:
        connection = self.connection()
        try:
            channel = connection.channel()
            self.declare(channel)
            channel.queue_purge(self.settings.rabbitmq_send_queue)
            channel.queue_purge(self.settings.rabbitmq_retry_queue)
        finally:
            connection.close()


class QueuePublisher:
    def __init__(self, topology: RabbitTopology | None = None):
        self.topology = topology or RabbitTopology()

    def publish(self, payload: dict, priority: int, routing_key: str = SEND_ROUTING_KEY) -> None:
        self.publish_many([(payload, priority, routing_key)])

    def publish_many(self, messages: Iterable[tuple[dict, int, str]]) -> None:
        connection = self.topology.connection()
        try:
            channel = connection.channel()
            self.topology.declare(channel)
            for payload, priority, routing_key in messages:
                channel.basic_publish(
                    exchange=self.topology.settings.rabbitmq_exchange,
                    routing_key=routing_key,
                    body=json.dumps(payload),
                    properties=pika.BasicProperties(
                        delivery_mode=pika.spec.PERSISTENT_DELIVERY_MODE,
                        content_type="application/json",
                        priority=priority,
                    ),
                    mandatory=True,
                )
        finally:
            connection.close()
