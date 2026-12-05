"""Wywołanie agenta uruchomionego przez `langgraph dev` przez HTTP."""

import asyncio
import sys

from langgraph_sdk import get_client

API_URL = "http://127.0.0.1:2024"
ASSISTANT_ID = "agent"  # klucz z langgraph.json -> "graphs"


async def main(question: str) -> None:
    client = get_client(url=API_URL)
    thread = await client.threads.create()
    result = await client.runs.wait(
        thread["thread_id"],
        ASSISTANT_ID,
        input={"messages": [{"role": "user", "content": question}]},
    )
    for msg in reversed(result["messages"]):
        if msg.get("type") == "ai":
            print(msg.get("content", ""))
            break


if __name__ == "__main__":
    asyncio.run(main(" ".join(sys.argv[1:]) or "Policz słowa w zdaniu: ala ma kota."))
