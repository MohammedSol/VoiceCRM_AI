"""Validate incoming client forms and acknowledge receipt."""

import os
from collections.abc import AsyncIterator
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, HttpUrl, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.models.entities import ClientRequestRecord

if TYPE_CHECKING:
    from crm_connector.salesforce import SalesforceCrm

router = APIRouter(prefix="/v1", tags=["client requests"])

RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ContactEmail = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
]


class Company(BaseModel):
    name: RequiredText
    legal_form: str | None = None
    industry: str | None = None
    website: HttpUrl | None = None
    employee_count: Annotated[int, Field(ge=0, strict=True)] | None = None


class Contact(BaseModel):
    first_name: RequiredText
    last_name: RequiredText
    job_title: str | None = None
    email: ContactEmail
    preferred_contact_channel: str | None = None
    preferred_language: str | None = None


class Address(BaseModel):
    street: RequiredText
    postal_code: RequiredText
    city: RequiredText
    country_code: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]


class RequestDetails(BaseModel):
    subject: RequiredText
    message: RequiredText


class ClientRequest(BaseModel):
    company: Company
    contact: Contact
    address: Address
    request: RequestDetails


class ClientRequestReceipt(BaseModel):
    request_id: UUID
    status: Literal["received"] = "received"


class ClientRequestSummary(ClientRequestReceipt):
    company_name: str
    subject: str
    created_at: datetime


class ClientRequestOpportunity(BaseModel):
    id: str
    name: str
    account_name: str


class ClientRequestAnalysis(BaseModel):
    request_type: Literal["devis", "information", "autre"]
    user_count: int | None
    crm_opportunities: list[ClientRequestOpportunity] | None = None


class PrepareAmountChange(BaseModel):
    opportunity_id: RequiredText
    new_amount: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]


class AmountChange(PrepareAmountChange):
    change_id: UUID
    previous_amount: Decimal | None
    status: Literal["prepared", "processing", "confirmed", "canceled", "failed"]


class ClientRequestDetail(BaseModel):
    request_id: UUID
    status: Literal["received", "analyzed"]
    analysis: ClientRequestAnalysis | None
    amount_change: AmountChange | None = None


DbSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.post("/client-requests")
async def receive_client_request(
    form: ClientRequest, session: DbSession
) -> ClientRequestReceipt:
    record = ClientRequestRecord(payload=form.model_dump(mode="json"))
    session.add(record)
    await session.commit()
    return ClientRequestReceipt(request_id=record.id)


@router.get("/client-requests")
async def list_client_requests(
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ClientRequestSummary]:
    records = await session.scalars(
        select(ClientRequestRecord)
        .order_by(ClientRequestRecord.created_at.desc(), ClientRequestRecord.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        ClientRequestSummary(
            request_id=record.id,
            company_name=record.payload["company"]["name"],
            subject=record.payload["request"]["subject"],
            created_at=record.created_at,
        )
        for record in records
    ]


@router.get("/client-requests/{request_id}")
async def get_client_request(
    request_id: UUID, session: DbSession
) -> ClientRequestDetail:
    record = await session.get(ClientRequestRecord, request_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Client request not found")

    analysis = (
        ClientRequestAnalysis.model_validate(record.analysis)
        if record.analysis is not None
        else None
    )
    return ClientRequestDetail(
        request_id=record.id,
        status="analyzed" if analysis is not None else "received",
        analysis=analysis,
        amount_change=(
            AmountChange.model_validate(record.amount_change)
            if record.amount_change is not None
            else None
        ),
    )


async def salesforce_for_changes() -> AsyncIterator["SalesforceCrm"]:
    if os.environ.get("CLIENT_REQUEST_SALESFORCE_WRITES") != "1":
        raise HTTPException(503, "Salesforce modifications are disabled")
    from crm_connector.salesforce import SalesforceCrm, SalesforceSettings

    try:
        settings = SalesforceSettings.from_env()
    except ValueError as error:
        raise HTTPException(503, "Salesforce configuration is incomplete") from error
    async with SalesforceCrm(settings) as crm:
        yield crm


async def lock_request(request_id: UUID, session: DbSession) -> ClientRequestRecord:
    record = await session.get(ClientRequestRecord, request_id, with_for_update=True)
    if record is None:
        raise HTTPException(404, "Client request not found")
    return record


@router.post("/client-requests/{request_id}/amount-change")
async def prepare_client_amount_change(
    request_id: UUID,
    form: PrepareAmountChange,
    session: DbSession,
    crm: Annotated[object, Depends(salesforce_for_changes)],
) -> AmountChange:
    from app.services.opportunity_form import prepare_amount_change
    from crm_connector.errors import CrmError

    record = await lock_request(request_id, session)
    if record.amount_change and record.amount_change["status"] == "processing":
        raise HTTPException(409, "Previous confirmation requires verification")
    options = (record.analysis or {}).get("crm_opportunities") or []
    if not any(item["id"] == form.opportunity_id for item in options):
        raise HTTPException(422, "Select an opportunity from this request's results")
    try:
        draft = await prepare_amount_change(crm, form.opportunity_id, form.new_amount)
    except (CrmError, ValueError) as error:
        raise HTTPException(502, "Could not read the Salesforce opportunity") from error
    change = AmountChange(
        **form.model_dump(),
        change_id=uuid4(),
        status="prepared",
        previous_amount=draft.previous_amount,
    )
    record.amount_change = change.model_dump(mode="json")
    await session.commit()
    return change


@router.post("/client-requests/{request_id}/amount-change/{change_id}/cancel")
async def cancel_client_amount_change(
    request_id: UUID, change_id: UUID, session: DbSession
) -> AmountChange:
    record = await lock_request(request_id, session)
    change = current_change(record, change_id)
    if change.status == "canceled":
        return change
    if change.status != "prepared":
        raise HTTPException(409, "Only prepared changes can be canceled")
    change.status = "canceled"
    record.amount_change = change.model_dump(mode="json")
    await session.commit()
    return change


def current_change(record: ClientRequestRecord, change_id: UUID) -> AmountChange:
    if not record.amount_change or record.amount_change["change_id"] != str(change_id):
        raise HTTPException(404, "Amount change not found")
    return AmountChange.model_validate(record.amount_change)


@router.post("/client-requests/{request_id}/amount-change/{change_id}/confirm")
async def confirm_client_amount_change(
    request_id: UUID,
    change_id: UUID,
    session: DbSession,
    crm: Annotated[object, Depends(salesforce_for_changes)],
) -> AmountChange:
    from app.services.opportunity_form import PreparedAmountChange
    from crm_connector.errors import CrmError

    record = await lock_request(request_id, session)
    change = current_change(record, change_id)
    if change.status == "confirmed":
        return change
    if change.status != "prepared":
        raise HTTPException(409, "Only prepared changes can be confirmed")

    change.status = "processing"
    record.amount_change = change.model_dump(mode="json")
    await session.commit()

    failure = None
    try:
        await PreparedAmountChange(
            change.opportunity_id, change.previous_amount, change.new_amount
        ).confirm(crm)
    except ValueError:
        change.status = "failed"
        failure = HTTPException(409, "The amount changed. Prepare a new modification.")
    except CrmError:
        failure = HTTPException(502, "Verify the amount in Salesforce before retrying")
    else:
        change.status = "confirmed"

    record.amount_change = change.model_dump(mode="json")
    await session.commit()
    if failure:
        raise failure
    return change
