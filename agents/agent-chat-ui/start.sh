#!/usr/bin/env bash
# Uruchamia agent-chat-ui na http://localhost:3000 (wymaga pnpm).
# Backend (`uv run langgraph dev`) musi działać na NEXT_PUBLIC_API_URL.
set -e
cd "$(dirname "$0")"

if command -v pnpm >/dev/null 2>&1; then
  pnpm_cmd=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
  pnpm_cmd=(corepack pnpm)
else
  echo "Install pnpm or enable Corepack to run the chat UI." >&2
  exit 1
fi

[ -f .env.local ] || cp .env.local.example .env.local
if [ ! -x node_modules/.bin/next ]; then
  "${pnpm_cmd[@]}" install --frozen-lockfile
fi

echo "Starting agent-chat-ui on http://localhost:3000 ..."
exec "${pnpm_cmd[@]}" run dev
