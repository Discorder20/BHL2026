#!/usr/bin/env bash
# Uruchamia Radio Radar na http://localhost:3000.
# Backend (`uv run langgraph dev`) musi działać na NEXT_PUBLIC_API_URL.
set -e
cd "$(dirname "$0")"

if command -v bun >/dev/null 2>&1; then
  package_manager=(bun)
elif command -v pnpm >/dev/null 2>&1; then
  package_manager=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
  package_manager=(corepack pnpm)
else
  echo "Install Bun, pnpm, or enable Corepack to run Radio Radar." >&2
  exit 1
fi

[ -f .env.local ] || cp .env.local.example .env.local
if [ ! -x node_modules/.bin/next ]; then
  "${package_manager[@]}" install --frozen-lockfile
fi

echo "Starting Radio Radar on http://localhost:3000 ..."
exec "${package_manager[@]}" run dev
