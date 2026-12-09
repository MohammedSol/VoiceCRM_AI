"""Search CRM opportunities and keep pending choices in the conversation state."""

from typing import TYPE_CHECKING, Any, Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

if TYPE_CHECKING:
    from app.port import CrmPort


class SearchState(TypedDict, total=False):
    action: Literal["search", "choose"]
    term: str
    option_number: int
    pending_options: list[dict[str, Any]]
    opportunities: list[dict[str, Any]]
    outcome: Literal[
        "no_match", "show_details", "ask_which_opportunity", "invalid_choice",
        "no_pending_selection", "missing_search_term"
    ]


def build_search_graph(crm: "CrmPort"):
    async def handle_request(state: SearchState) -> SearchState:
        if state["action"] == "choose":
            options = state.get("pending_options", [])
            if not options:
                return {"outcome": "no_pending_selection", "opportunities": []}
            choice = state.get("option_number", 0)
            if type(choice) is not int or not 1 <= choice <= len(options):
                return {"outcome": "invalid_choice", "opportunities": options}
            record = await crm.get_opportunity(options[choice - 1]["id"])
            return {
                "outcome": "show_details",
                "opportunities": [record.model_dump(mode="json")],
                "pending_options": [],
            }

        term = state.get("term", "").strip()
        if not term:
            return {
                "outcome": "missing_search_term",
                "opportunities": [],
                "pending_options": [],
            }
        matches = await crm.search_opportunities(term)
        if not matches:
            return {"outcome": "no_match", "opportunities": [], "pending_options": []}
        if len(matches) == 1:
            record = await crm.get_opportunity(matches[0].id)
            return {
                "outcome": "show_details",
                "opportunities": [record.model_dump(mode="json")],
                "pending_options": [],
            }
        options = [record.model_dump(mode="json") for record in matches]
        return {
            "outcome": "ask_which_opportunity",
            "opportunities": options,
            "pending_options": options,
        }

    graph = StateGraph(SearchState)
    graph.add_node("search_or_choose", handle_request)
    graph.add_edge(START, "search_or_choose")
    graph.add_edge("search_or_choose", END)
    return graph.compile(checkpointer=InMemorySaver())
