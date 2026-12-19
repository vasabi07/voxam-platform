"""VOXAM backend: FastAPI app assembly.

Endpoints live in `routers/`, one module per area. This file only builds the
app, wires middleware and start-up hooks, and mounts the routers.
"""
import asyncio

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agents.chat_agent import get_chat_graph
from routers import chat, documents, exam, gk, learn, mastery, phone, text_exam
from routers.common import CORS_ORIGINS, IS_PROD
from security import require_jwt_for_chat

load_dotenv()

app = FastAPI(
    docs_url=None if IS_PROD else "/docs",
    redoc_url=None if IS_PROD else "/redoc",
    openapi_url=None if IS_PROD else "/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.middleware("http")(require_jwt_for_chat)

for module in (phone, documents, exam, text_exam, learn, chat, mastery, gk):
    app.include_router(module.router)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/")
async def root():
    return {"service": "voxam-api"}


@app.on_event("startup")
async def initialize_chat_graph():
    """Initialize chat graph on startup (within async context)."""
    get_chat_graph()  # Lazy init with AsyncRedisSaver
    print("✅ Chat graph initialized")

    # Warm the Neo4j connection so the first search after start-up is not 5 to 10 s slower than
    # the rest (the latency lab's first question: 5.5 s search vs 0.7 to 2.2 s warm). Best effort.
    async def _warm():
        try:
            from ingestion_workflow import get_neo4j_driver
            await asyncio.to_thread(lambda: get_neo4j_driver().verify_connectivity())
            print("✅ Neo4j connection warmed")
        except Exception as e:
            print(f"⚠️ Neo4j warm-up skipped: {e}")
    asyncio.create_task(_warm())


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
