"""
Smoke test grup Mistral i Groq z MODEL_GROUPS.

Wywołuje każdą grupę jednym krótkim zapytaniem i wypisuje wynik, czas
i ewentualny błąd. Grupy audio (whisper) są pomijane.

Tryby:
  bezpośrednio przez Router (klucze z env: MISTRAL_API_KEY1, GROQ_API_KEY1):
      uv run python smoke_test.py
      uv run python smoke_test.py --providers groq
      uv run python smoke_test.py --only mistral-small gpt-oss-20b

  przez działające proxy (LITELLM_MASTER_KEY w env):
      uv run python smoke_test.py --proxy http://localhost:4000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

from llm_models import MODEL_GROUPS, build_router

PROMPT = "Odpowiedz jednym słowem: cześć."


def provider_of_group(cfg: dict) -> str:
    first = cfg["versions"][0]
    model = first if isinstance(first, str) else first["model"]
    return model.split("/", 1)[0].lower()


def select_groups(providers: list[str], only: list[str]) -> dict[str, dict]:
    groups = {}
    for name, cfg in MODEL_GROUPS.items():
        if only and name not in only:
            continue
        if not only and provider_of_group(cfg) not in providers:
            continue
        if cfg.get("kind", "chat") == "audio":
            continue
        groups[name] = cfg
    return groups


def call_router(router, name: str, cfg: dict) -> str:
    if cfg.get("kind") == "embedding":
        resp = router.embedding(model=name, input=["test"])
        return f"embedding dim={len(resp.data[0]['embedding'])}"
    resp = router.completion(
        model=name,
        messages=[{"role": "user", "content": PROMPT}],
        max_tokens=256,  # modele z reasoningiem potrzebują zapasu
    )
    text = (resp.choices[0].message.content or "").strip()
    return text[:40] or "(pusta odpowiedź — możliwe, że model zużył tokeny na reasoning)"


def call_proxy(base: str, key: str, name: str, cfg: dict) -> str:
    if cfg.get("kind") == "embedding":
        path, body = "/v1/embeddings", {"model": name, "input": ["test"]}
    else:
        path = "/v1/chat/completions"
        body = {
            "model": name,
            "messages": [{"role": "user", "content": PROMPT}],
            "max_tokens": 256,
        }
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        data = json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode()[:200]}") from e
    if cfg.get("kind") == "embedding":
        return f"embedding dim={len(data['data'][0]['embedding'])}"
    return (data["choices"][0]["message"]["content"] or "").strip()[:40] or "(pusta odpowiedź)"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--providers", nargs="+", default=["mistral", "groq"])
    parser.add_argument("--only", nargs="+", default=[], help="konkretne nazwy grup")
    parser.add_argument("--proxy", help="URL proxy, np. http://localhost:4000")
    args = parser.parse_args()

    groups = select_groups(args.providers, args.only)
    if not groups:
        print("Brak grup do przetestowania.")
        return 1

    router = None
    key = ""
    if args.proxy:
        key = os.environ.get("LITELLM_MASTER_KEY", "")
        if not key:
            print("Ustaw LITELLM_MASTER_KEY.")
            return 1
    else:
        router = build_router(groups=groups, skip_missing=True, num_retries=0)
        available = {m["model_name"] for m in router.model_list}
        for name in groups:
            if name not in available:
                print(f"{name:<24} POMINIĘTO — brak klucza API w środowisku")
        groups = {n: c for n, c in groups.items() if n in available}

    failures = 0
    for name, cfg in groups.items():
        start = time.perf_counter()
        try:
            out = (
                call_proxy(args.proxy, key, name, cfg)
                if args.proxy
                else call_router(router, name, cfg)
            )
            status = "OK  "
        except Exception as e:  # noqa: BLE001 — chcemy zobaczyć każdy błąd
            out, status = str(e).replace("\n", " ")[:200], "FAIL"
            failures += 1
        print(f"{name:<24} {status} {time.perf_counter() - start:5.1f}s  {out}")

    print(f"\n{len(groups) - failures}/{len(groups)} OK")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
