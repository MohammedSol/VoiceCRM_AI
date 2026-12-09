"""Publish saved requests to Kafka and retry unacknowledged messages."""

import asyncio
import json
import logging
import os

from aiokafka import AIOKafkaProducer
from aiokafka.errors import KafkaError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import SessionFactory, engine
from app.models.entities import ClientRequestRecord, utc_now

TOPIC = "voicecrm.client-requests.received"
logger = logging.getLogger(__name__)


async def publish_next(producer: AIOKafkaProducer) -> bool:
    async with SessionFactory.begin() as session:
        record = await session.scalar(
            select(ClientRequestRecord)
            .where(ClientRequestRecord.kafka_published_at.is_(None))
            .order_by(ClientRequestRecord.created_at, ClientRequestRecord.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if record is None:
            return False

        request_id = str(record.id)
        await asyncio.wait_for(
            producer.send_and_wait(
                TOPIC,
                key=request_id.encode("utf-8"),
                value=json.dumps({"request_id": request_id}).encode("utf-8"),
            ),
            timeout=15,
        )
        record.kafka_published_at = utc_now()
    logger.info("Published request %s to %s", request_id, TOPIC)
    return True


async def main() -> None:
    producer = AIOKafkaProducer(
        bootstrap_servers=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092"),
        acks="all",
        request_timeout_ms=10_000,
    )
    try:
        await producer.start()
        while True:
            try:
                if not await publish_next(producer):
                    await asyncio.sleep(1)
            except (KafkaError, SQLAlchemyError, TimeoutError):
                logger.exception("Publication pending; retrying in five seconds")
                await asyncio.sleep(5)
    finally:
        await producer.stop()
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
