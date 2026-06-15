import logging
import time

from app.core.config import get_settings
from app.core.database import init_db, wait_for_database
from app.services.outbox_service import OutboxPublisher

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    settings = get_settings()
    wait_for_database()
    init_db()
    publisher = OutboxPublisher()
    logger.info("Outbox worker started")
    while True:
        published = publisher.publish_pending(limit=settings.outbox_batch_size)
        if published:
            logger.info("Published %s outbox messages", published)
        time.sleep(1)


if __name__ == "__main__":
    main()
