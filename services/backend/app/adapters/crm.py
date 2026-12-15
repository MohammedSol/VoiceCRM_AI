"""Backend adapters for the CRM creation workflow."""

from __future__ import annotations

from voicecrm_contracts import CrmOpportunityDraft


class CrmUnavailableError(Exception):
    """Raised when no CRM implementation is configured."""


class UnconfiguredCrm:
    async def create_opportunity(self, draft: CrmOpportunityDraft) -> str:
        del draft
        raise CrmUnavailableError("No CRM adapter is configured")


class FakeCrm:
    """In-memory CRM adapter for explicitly selected offline demos and tests."""

    def __init__(self) -> None:
        self.created: list[tuple[str, CrmOpportunityDraft]] = []

    async def create_opportunity(self, draft: CrmOpportunityDraft) -> str:
        record_id = f"006FAKE{len(self.created) + 1:09d}"
        self.created.append((record_id, draft))
        return record_id


class SalesforceCreationCrm:
    """Use the Salesforce connector after the workflow confirms a draft."""

    async def create_opportunity(self, draft: CrmOpportunityDraft) -> str:
        from crm_connector.models import OpportunityDraft
        from crm_connector.salesforce import SalesforceCrm, SalesforceSettings

        try:
            settings = SalesforceSettings.from_env()
        except ValueError as error:
            raise CrmUnavailableError(
                "Salesforce configuration is incomplete"
            ) from error

        opportunity = OpportunityDraft(
            name=draft.name,
            account_id=draft.account_id,
            amount=draft.amount,
            close_date=draft.close_date,
            stage_name=draft.stage_name,
        )
        async with SalesforceCrm(settings) as crm:
            record_id: str = await crm.create_opportunity(opportunity)
            return record_id
