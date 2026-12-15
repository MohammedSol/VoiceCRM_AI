"""Read client request events and load their forms from PostgreSQL."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import AsyncExitStack
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

from aiokafka import AIOKafkaConsumer

from app.db.session import SessionFactory, engine
from app.models.entities import ClientRequestRecord
from app.services.client_request_analysis import analyze_request
from app.services.client_request_publisher import TOPIC
from app.services.demo_crm_search import DemoCrmSearch, DemoOpportunity

if TYPE_CHECKING:
    from crm_connector.salesforce import SalesforceCrm

logger = logging.getLogger(__name__)


def load_demo_crm() -> DemoCrmSearch | None:
    if os.environ.get("CLIENT_REQUEST_CRM_DEMO") != "1":
        return None
    fixture = Path(__file__).with_name("demo_opportunities.json")
    records = json.loads(fixture.read_text(encoding="utf-8"))
    return DemoCrmSearch([DemoOpportunity.model_validate(record) for record in records])


async def analyze_and_store_request(
    request_id: UUID, crm: DemoCrmSearch | SalesforceCrm | None
) -> None:
    async with SessionFactory.begin() as session:
        record = await session.get(
            ClientRequestRecord, request_id, with_for_update=True
        )
        if record is None:
            raise LookupError(f"Client request {request_id} is missing from PostgreSQL")

        if record.analysis is not None:
            logger.info("Doublon Kafka ignoré — %s", request_id)
            return

        details = record.payload["request"]
        request_type, user_count = analyze_request(
            details["subject"], details["message"]
        )
        company_name = record.payload["company"]["name"]
        analysis: dict[str, object] = {
            "request_type": request_type,
            "user_count": user_count,
        }
        if request_type == "devis" and crm is not None:
            from app.services.search_graph import build_search_graph

            result = await build_search_graph(crm).ainvoke(
                {"action": "search", "term": company_name},
                config={"configurable": {"thread_id": str(request_id)}},
            )
            analysis["crm_opportunities"] = result["opportunities"]
        record.analysis = analysis

    logger.info(
        "Demande analysée — %s — %s — type=%s — utilisateurs=%s",
        request_id,
        company_name,
        request_type,
        user_count if user_count is not None else "non renseigné",
    )


async def consume_requests(crm: DemoCrmSearch | SalesforceCrm | None) -> None:
    consumer = AIOKafkaConsumer(
        TOPIC,
        bootstrap_servers=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092"),
        group_id="voicecrm-client-request-consumer",
        auto_offset_reset="earliest",
        enable_auto_commit=False,
    )
    try:
        await consumer.start()
        logger.info("En attente des demandes sur %s", TOPIC)
        async for message in consumer:
            request_id = UUID(json.loads(message.value)["request_id"])
            await analyze_and_store_request(request_id, crm)
            await consumer.commit()
    finally:
        await consumer.stop()
        await engine.dispose()


async def main() -> None:
    use_salesforce = os.environ.get("CLIENT_REQUEST_CRM_SALESFORCE") == "1"
    demo_crm = load_demo_crm()
    if use_salesforce and demo_crm is not None:
        raise ValueError("Choose either Salesforce or the demo CRM")

    async with AsyncExitStack() as stack:
        crm: DemoCrmSearch | SalesforceCrm | None = demo_crm
        if use_salesforce:
            from crm_connector.salesforce import SalesforceCrm, SalesforceSettings

            crm = await stack.enter_async_context(
                SalesforceCrm(SalesforceSettings.from_env())
            )
        await consume_requests(crm)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
