"""Select a Salesforce test opportunity and review an amount change."""

import argparse
import asyncio
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from app.services.opportunity_form import prepare_amount_change
from app.services.search_graph import build_search_graph
from crm_connector.errors import CrmError
from crm_connector.salesforce import SalesforceCrm, SalesforceSettings


async def demo(account: str, amount: Decimal) -> None:
    async with SalesforceCrm(SalesforceSettings.from_env()) as crm:
        graph = build_search_graph(crm)
        config = {"configurable": {"thread_id": str(uuid4())}}
        result = await graph.ainvoke(
            {"action": "search", "term": account}, config=config
        )
        if result["outcome"] == "ask_which_opportunity":
            for index, record in enumerate(result["opportunities"], start=1):
                print(f"{index}. {record['name']} ({record['id']})")
            choice = input("Numéro de l’opportunité de test (Entrée pour quitter) : ")
            if not choice.strip():
                return
            result = await graph.ainvoke(
                {"action": "choose", "option_number": int(choice)}, config=config
            )

        if result["outcome"] != "show_details":
            raise ValueError(f"Sélection impossible : {result['outcome']}")

        selected = result["opportunities"][0]
        form = await prepare_amount_change(crm, selected["id"], amount)
        print(f"Opportunité : {selected['name']} ({form.opportunity_id})")
        print(f"Montant actuel : {form.previous_amount} → Montant proposé : {amount}")

        confirmed = input("Tape CONFIRMER pour appliquer la modification : ").strip()
        if confirmed == "CONFIRMER":
            await form.confirm(crm)
            expected = form.new_amount
        else:
            expected = form.previous_amount
            print("Modification annulée.")

        final = await crm.get_opportunity(form.opportunity_id)
        print(f"Montant relu dans Salesforce : {final.amount}")
        if final.amount != expected:
            raise ValueError(f"Le montant attendu était {expected}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", required=True)
    parser.add_argument("--amount", required=True)
    args = parser.parse_args()
    try:
        asyncio.run(demo(args.account, Decimal(args.amount)))
    except (CrmError, ValueError, InvalidOperation, EOFError) as error:
        parser.exit(1, f"Test interrompu : {error}\n")
