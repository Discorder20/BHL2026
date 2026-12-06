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
BASE_TOOLS = [*RAG_TOOLS, *RADIO_TOOLS]
