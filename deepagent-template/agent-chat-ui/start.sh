#!/usr/bin/env bash
# Uruchamia agent-chat-ui na http://localhost:3000 (wymaga pnpm).
# Backend (`uv run langgraph dev`) musi działać na NEXT_PUBLIC_API_URL.
set -e
cd "$(dirname "$0")"

[ -f .env.local ] || cp .env.local.example .env.local
[ -d node_modules ] || pnpm install

echo "Starting agent-chat-ui on http://localhost:3000 ..."
exec pnpm run dev
