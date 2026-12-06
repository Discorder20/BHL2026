"""Wywołuje lokalny Crisis Agent uruchomiony przez `langgraph dev`."""

import asyncio
import os
import sys

from langgraph_sdk import get_client

API_URL = os.environ.get("LANGGRAPH_API_URL", "http://127.0.0.1:2024")
ASSISTANT_ID = os.environ.get("LANGGRAPH_ASSISTANT_ID", "agent")


async def main(question: str) -> None:
    client = get_client(url=API_URL)
    thread = await client.threads.create()
    result = await client.runs.wait(
        thread["thread_id"],
        ASSISTANT_ID,
        input={"messages": [{"role": "user", "content": question}]},
    )
    for message in reversed(result["messages"]):
        if message.get("type") == "ai":
            print(message.get("content", ""))
            return
    raise RuntimeError("Crisis Agent nie zwrócił odpowiedzi tekstowej.")


if __name__ == "__main__":
    asyncio.run(
        main(" ".join(sys.argv[1:]) or "Jakie lokalne dokumenty kryzysowe są dostępne?")
    )
