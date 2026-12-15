"""Prepare an opportunity amount change from a selected CRM record."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class OpportunityReader(Protocol):
    @property
    def amount(self) -> Decimal | None: ...


class FormCrm(Protocol):
    async def get_opportunity(self, opportunity_id: str) -> OpportunityReader: ...

    async def update_opportunity(
        self, opportunity_id: str, changes: dict[str, object]
    ) -> None: ...


@dataclass(frozen=True)
class PreparedAmountChange:
    opportunity_id: str
    previous_amount: Decimal | None
    new_amount: Decimal

    async def confirm(self, crm: FormCrm) -> None:
        current = await crm.get_opportunity(self.opportunity_id)
        if current.amount != self.previous_amount:
            raise ValueError("The amount has changed since this form was prepared.")
        await crm.update_opportunity(self.opportunity_id, {"amount": self.new_amount})


async def prepare_amount_change(
    crm: FormCrm, opportunity_id: str, amount: Decimal
) -> PreparedAmountChange:
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Enter a positive, finite amount.")
    opportunity = await crm.get_opportunity(opportunity_id)
    return PreparedAmountChange(opportunity_id, opportunity.amount, amount)
