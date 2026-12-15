"""Run an interactive opportunity search against FakeCrm."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "crm"))

# Both services expose modules under the app package in their own runtime.
import app  # noqa: E402

app.__path__.append(str(ROOT / "services" / "agent" / "app"))

from app.fake import FakeCrm  # noqa: E402
from app.models import Opportunity  # noqa: E402
from app.search_graph import build_search_graph  # noqa: E402


async def demo(term: str) -> None:
    path = ROOT / "mlops" / "datasets" / "opportunities.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    crm = FakeCrm(
        opportunities=[Opportunity.model_validate(item) for item in data["opportunities"]]
    )
    graph = build_search_graph(crm)
    config = {"configurable": {"thread_id": "demo-search"}}
    result = await graph.ainvoke({"action": "search", "term": term}, config=config)

    if result["outcome"] == "missing_search_term":
        print("Saisis un terme de recherche.")
        return
    if result["outcome"] == "no_match":
        print("Aucune opportunité trouvée.")
        return

    while result["outcome"] in {"ask_which_opportunity", "invalid_choice"}:
        for number, option in enumerate(result["opportunities"], start=1):
            print(f"{number}. {option['name']}")
        raw = input("Numéro de l’opportunité (Entrée pour quitter) : ").strip()
        if not raw:
            return
        try:
            number = int(raw)
        except ValueError:
            number = 0
        result = await graph.ainvoke(
            {"action": "choose", "option_number": number}, config=config
        )
        if result["outcome"] == "invalid_choice":
            print("Choix invalide. Réessaie.")

    record = result["opportunities"][0]
    print(f"Opportunité : {record['name']} ({record['id']})")
    print(f"Compte : {record['account_name']}")
    print(f"Montant : {record['amount']} | Étape : {record['stage_name']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("term", help="Nom d’opportunité ou de compte à rechercher")
    asyncio.run(demo(parser.parse_args().term))
