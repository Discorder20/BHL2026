from radio_tools import get_tools as get_radio_tools

from crisis_agent.tools.radio import (
    get_latest_radio_transcript,
    get_radio_alerts,
    get_radio_summaries,
    search_radio_transcript,
)
from crisis_agent.tools.rag import list_crisis_docs, search_crisis_docs

RAG_TOOLS = [search_crisis_docs, list_crisis_docs]
RADIO_TOOLS = [
    get_radio_alerts,
    get_radio_summaries,
    search_radio_transcript,
    get_latest_radio_transcript,
]
RADIO_TOOLSET = get_radio_tools()
PROCEDURE_TOOLS = [
    tool
    for tool in RADIO_TOOLSET
    if tool.name
    in {
        "kb_search",
        "verify_citations",
        "kb_list_files",
        "kb_read_file",
        "kb_list_illustrations",
        "kb_get_illustration",
        "list_procedures",
        "show_procedure",
        "set_step",
        "current_step",
    }
]
BASE_TOOLS = [*RAG_TOOLS, *RADIO_TOOLS, *RADIO_TOOLSET]
