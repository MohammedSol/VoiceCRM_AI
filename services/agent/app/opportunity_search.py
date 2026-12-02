async def search_opportunity(crm, term: str):
    matches = await crm.search_opportunities(term)

    if not matches:
        return {"outcome": "no_match", "opportunities": []}

    if len(matches) == 1:
        opportunity = await crm.get_opportunity(matches[0].id)
        return {"outcome": "show_details", "opportunities": [opportunity]}

    return {"outcome": "ask_which_opportunity", "opportunities": matches}

async def select_opportunity(crm, candidates, selected_id: str):
    if not any(item.id == selected_id for item in candidates):
        return {"outcome": "invalid_selection", "opportunities": candidates}

    opportunity = await crm.get_opportunity(selected_id)
    return {"outcome": "show_details", "opportunities": [opportunity]}