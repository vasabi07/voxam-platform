# VOXAM backend

FastAPI service, LangGraph agents, Celery tasks and the voice agents. The project overview, architecture
diagram and a reading guide are in the [root README](../README.md); this file is only the quick start.

```bash
uv sync --extra dev                  # install (Python 3.12)
cp .env.example .env                 # then fill in the keys you need
uvicorn api:app --reload --port 8000 # API (voice agents run inside this process)
uv run pytest -q                     # tests; no services needed, Docker-only tests are skipped
```

Full local stack (databases, LiveKit, workers): [docs/local_setup.md](../docs/local_setup.md).

| Directory | Contents |
|---|---|
| `agents/` | LangGraph agents (chat, exam, learn, correction, GK scraper) and the real-time voice code |
| `lib/` | Shared helpers: article extraction, scraper checks, TTS queue, text chunking |
| `services/` | Chat turn handling, recall over saved chats, mastery graph, Instagram |
| `tasks/` | Celery tasks: ingestion, correction, GK scraper |
| `evals/` | Offline eval harnesses (chat agent) |
| `tests/` | pytest suite |
| `archive/` | Older experiments; nothing imports them |
