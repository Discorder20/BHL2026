"""Trwała pamięć preferencji użytkownika."""

import asyncio
from pathlib import Path

from langchain_core.tools import tool


def build_memory_tools(workspace: Path) -> list:
    rules_file = workspace / "memory" / "user_rules.md"
    rules_file.parent.mkdir(parents=True, exist_ok=True)
    if not rules_file.exists():
        rules_file.write_text("# Zapamiętane preferencje użytkownika\n\n", encoding="utf-8")

    @tool
    async def remember_user_rule(rule: str) -> str:
        """Zapisuje stałą regułę użytkownika w pamięci długoterminowej."""
        cleaned = " ".join(rule.split()).strip()
        if not cleaned:
            return "Pusta reguła — nic nie zapisano."

        def append_rule() -> str:
            text = rules_file.read_text(encoding="utf-8")
            line = f"- {cleaned}"
            if line in text:
                return f"Ta reguła jest już w pamięci: {cleaned}"
            if not text.endswith("\n"):
                text += "\n"
            rules_file.write_text(text + line + "\n", encoding="utf-8")
            return f"Zapamiętano regułę: {cleaned}"

        return await asyncio.to_thread(append_rule)

    @tool
    async def list_user_rules() -> str:
        """Odczytuje wszystkie zapamiętane reguły."""
        return await asyncio.to_thread(rules_file.read_text, encoding="utf-8")

    @tool
    async def clear_user_rules() -> str:
        """Resetuje pamięć reguł użytkownika do ustawień domyślnych."""

        def reset_rules() -> str:
            rules_file.write_text(
                "# Zapamiętane preferencje użytkownika\n\n"
                "- Domyślny styl: zwięźle, po polsku, najważniejsze komunikaty na samej górze.\n",
                encoding="utf-8",
            )
            return "Wyczyszczono pamięć reguł użytkownika."

        return await asyncio.to_thread(reset_rules)

    return [remember_user_rule, list_user_rules, clear_user_rules]
