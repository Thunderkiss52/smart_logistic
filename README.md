# Notification Service

Микросервис массовой отправки SMS/Email-уведомлений с приоритетной очередью,
идемпотентностью, retry-механизмом и историей статусов доставки.

## Что реализовано

- `POST /api/v1/notifications/bulk` принимает массовую рассылку.
- Поддержаны каналы `sms` и `email`.
- Поддержаны типы трафика `transactional` и `marketing`.
- Транзакционные уведомления публикуются в RabbitMQ с максимальным приоритетом.
- Статусы уведомления сохраняются в PostgreSQL:
  - `queued` - принято и ожидает отправки;
  - `sent` - передано провайдеру;
  - `delivered` - провайдер подтвердил доставку;
  - `dropped` - провайдер отклонил сообщение или исчерпаны retry.
- `GET /api/v1/subscribers/{recipient_id}/notifications` возвращает текущие
  статусы и историю статусов конкретного получателя.
- Дедубликация запросов через `Idempotency-Key`.
- At-least-once доставка через durable RabbitMQ queue, manual ack и retry queue.
- Exactly-once на уровне бизнес-логики: провайдер вызывается с idempotency key
  равным `notification_id`, а таблица `provider_calls` защищена уникальным
  ключом.
- Outbox pattern: API сохраняет уведомления и события публикации в одной
  транзакции БД, отдельный процесс публикует outbox в RabbitMQ.
- Интеграционные тесты проверяют цепочку API -> outbox -> RabbitMQ -> worker ->
  provider stub -> PostgreSQL.

## Архитектура

```text
Client
  -> FastAPI
    -> NotificationService
      -> NotificationRepository
      -> PostgreSQL: batch, notifications, status history, outbox
      -> Redis: idempotency lock

Outbox worker
  -> PostgreSQL pending outbox
  -> RabbitMQ durable priority queue

Delivery worker
  -> RabbitMQ manual ack
  -> DeliveryService
  -> ProviderFactory
  -> SMS/Email provider stubs
  -> PostgreSQL status history + provider_calls
```

Слои разделены намеренно:

- `api` отвечает только за HTTP-контракт.
- `services` содержит бизнес-сценарии.
- `repositories` инкапсулируют работу с БД.
- `providers` изолируют внешние шлюзы.
- `messaging` содержит RabbitMQ-топологию и публикацию сообщений.

## Запуск

```bash
cp .env.example .env
docker compose up --build
```

После запуска:

- API: http://localhost:8000
- Swagger/OpenAPI: http://localhost:8000/docs
- RabbitMQ Management UI: http://localhost:15673  
  Логин: `guest`, пароль: `guest`

Проверка health endpoint:

```bash
curl http://localhost:8000/api/v1/health
```

## API

### Запуск массовой рассылки

```bash
curl -X POST http://localhost:8000/api/v1/notifications/bulk \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: route-change-2026-06-12-001" \
  -d '{
    "channel": "sms",
    "message": "Route changed: loading starts at 15:30",
    "priority": "transactional",
    "recipient_ids": ["driver-100", "driver-101"]
  }'
```

Пример ответа:

```json
{
  "batch_id": "2c5f4ad8-e2ce-4db0-899c-393a7ed85c7d",
  "duplicate": false,
  "accepted_count": 2,
  "notifications": [
    {
      "notification_id": "6c7f4f6a-6033-4430-a9a6-2eaf750d9c7c",
      "recipient_id": "driver-100",
      "status": "queued"
    },
    {
      "notification_id": "9e05395e-0c4e-46b2-a87c-ae1b39967a0a",
      "recipient_id": "driver-101",
      "status": "queued"
    }
  ]
}
```

Повтор запроса с тем же `Idempotency-Key` и тем же payload вернет уже созданный
batch с `"duplicate": true`. Тот же ключ с другим payload вернет `409 Conflict`.

### История уведомлений получателя

```bash
curl http://localhost:8000/api/v1/subscribers/driver-100/notifications
```

Пример статусов в ответе:

```json
[
  {
    "notification_id": "6c7f4f6a-6033-4430-a9a6-2eaf750d9c7c",
    "batch_id": "2c5f4ad8-e2ce-4db0-899c-393a7ed85c7d",
    "channel": "sms",
    "priority": "transactional",
    "message": "Route changed: loading starts at 15:30",
    "current_status": "delivered",
    "provider_message_id": "mock-sms-6c7f4f6a-6033-4430-a9a6-2eaf750d9c7c",
    "retry_count": 0,
    "created_at": "2026-06-12T08:53:38.412922Z",
    "updated_at": "2026-06-12T08:53:38.492141Z",
    "history": [
      {
        "status": "queued",
        "details": "Accepted and waiting for provider dispatch",
        "created_at": "2026-06-12T08:53:38.412922Z"
      },
      {
        "status": "sent",
        "details": "Provider accepted the message",
        "created_at": "2026-06-12T08:53:38.492141Z"
      },
      {
        "status": "delivered",
        "details": "Provider confirmed delivery",
        "created_at": "2026-06-12T08:53:38.492141Z"
      }
    ]
  }
]
```

## Поведение provider stubs

Внешние шлюзы заменены детерминированными заглушками:

- обычный `recipient_id` приводит к `delivered`;
- `recipient_id`, содержащий `invalid`, приводит к `dropped`;
- `recipient_id`, начинающийся с `tempfail`, имитирует временную ошибку и
  включает retry-механику.

## Тесты

Интеграционные тесты запускаются в Docker против реальных PostgreSQL, RabbitMQ и
Redis:

```bash
docker compose --profile test run --rm --build tests
```

Покрытые сценарии:

- создание рассылки через API;
- публикация outbox-события в RabbitMQ;
- обработка сообщения worker'ом;
- вызов нужного provider stub;
- смена статусов `queued -> sent -> delivered`;
- дедубликация по `Idempotency-Key`;
- приоритет `transactional` выше `marketing`.

## Технические решения

- PostgreSQL является источником правды для статусов и истории.
- RabbitMQ хранит durable очередь и поддерживает приоритеты через
  `x-max-priority`.
- Worker использует manual ack: сообщение подтверждается только после успешного
  изменения состояния в БД.
- Retry реализован отдельной RabbitMQ retry queue с TTL и dead-letter возвратом
  в основную очередь.
- Redis используется как быстрый lock для идемпотентности, а уникальный индекс
  в PostgreSQL остается финальной защитой от гонок.
- Код разделен по KISS/DRY/SOLID: контроллеры тонкие, бизнес-логика в сервисах,
  SQL изолирован в репозиториях, провайдеры заменяемы через factory.
