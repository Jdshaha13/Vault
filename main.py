from typing import Optional

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.ingest import delete_note, ingest_directory, ingest_note
from app.rag_chain import answer_question

app = FastAPI(title="Notes RAG Pipeline", version="1.0.0")


def _check_secret(x_webhook_secret: Optional[str]):
    if not settings.ingest_webhook_secret:
        return  # no secret configured — open (fine for local dev only)
    if x_webhook_secret != settings.ingest_webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")


class IngestPayload(BaseModel):
    content: str
    source_path: str
    title: Optional[str] = None
    tags: Optional[list[str]] = None


class DeletePayload(BaseModel):
    source_path: str


class QueryPayload(BaseModel):
    question: str
    k: int = 5


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ingest")
def ingest(payload: IngestPayload, x_webhook_secret: Optional[str] = Header(None)):
    """
    Called by Make.com whenever a note is created or edited.
    Make.com sends the raw markdown content + its file path (used as
    the stable id), and this upserts it into the vector store.
    """
    _check_secret(x_webhook_secret)
    n_chunks = ingest_note(
        content=payload.content,
        source_path=payload.source_path,
        title=payload.title,
        tags=payload.tags,
    )
    return {"status": "ingested", "source_path": payload.source_path, "chunks": n_chunks}


@app.post("/delete")
def delete(payload: DeletePayload, x_webhook_secret: Optional[str] = Header(None)):
    """Called by Make.com when a note is deleted/renamed in the vault."""
    _check_secret(x_webhook_secret)
    n_removed = delete_note(payload.source_path)
    return {"status": "deleted", "source_path": payload.source_path, "chunks_removed": n_removed}


@app.post("/query")
def query(payload: QueryPayload):
    """Ask a question over the notes. Called from your own app/UI, not Make."""
    if not settings.anthropic_api_key:
        raise HTTPException(status_code=500, detail="ANTHROPIC_API_KEY not configured")
    return answer_question(payload.question, k=payload.k)


@app.post("/backfill")
def backfill(vault_path: str, x_webhook_secret: Optional[str] = Header(None)):
    """One-off: bulk-ingest an entire local vault path. Run this once
    before Make.com takes over incremental syncing."""
    _check_secret(x_webhook_secret)
    result = ingest_directory(vault_path)
    return {"status": "backfilled", **result}
