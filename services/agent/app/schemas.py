"""Structured output shared by the extraction block and the two agents."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict


class ExtractedOpportunityFields(BaseModel):
    """Fields mentioned in the request, before CRM lookup and validation."""

    model_config = ConfigDict(extra="forbid", strict=True)

    search_term: str | None = None
    name: str | None = None
    account_name: str | None = None
    amount: Decimal | None = None
    close_date: date | None = None
    stage_name: str | None = None


class ExtractedOpportunityRequest(BaseModel):
    """Opportunity intent and any fields supplied by the user."""

    model_config = ConfigDict(extra="forbid", strict=True)

    intent: Literal["search", "create", "update"]
    fields: ExtractedOpportunityFields
