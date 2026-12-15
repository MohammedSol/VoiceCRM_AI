"""Expose the demo opportunities to the existing CRM search graph."""

from pydantic import BaseModel


class DemoOpportunity(BaseModel):
    id: str
    name: str
    account_name: str


class DemoCrmSearch:
    def __init__(self, opportunities: list[DemoOpportunity]) -> None:
        self.opportunities = opportunities

    async def search_opportunities(self, term: str) -> list[DemoOpportunity]:
        return [
            opportunity
            for opportunity in self.opportunities
            if opportunity.account_name.casefold() == term.casefold()
        ]

    async def get_opportunity(self, opportunity_id: str) -> DemoOpportunity:
        for opportunity in self.opportunities:
            if opportunity.id == opportunity_id:
                return opportunity
        raise LookupError(f"Demo opportunity {opportunity_id} not found")
