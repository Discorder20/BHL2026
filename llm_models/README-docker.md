## Docker

```bash
cp .env.example .env        # uzupełnij klucze
docker compose up -d --build
curl -H "Authorization: Bearer $LITELLM_MASTER_KEY" localhost:4000/v1/models
```

### Inna aplikacja (inny compose)

```yaml
services:
  app:
    environment:
      OPENAI_BASE_URL: http://llm-proxy:4000
      OPENAI_API_KEY: ${LITELLM_MASTER_KEY}
    networks: [default, llm-net]
networks:
  llm-net:
    external: true
```

### Aktualizacja rejestru

Edytuj `registry.py`, zbumpuj wersję, potem:

```bash
LLM_MODELS_VERSION=0.5.1 docker compose up -d --build
```
