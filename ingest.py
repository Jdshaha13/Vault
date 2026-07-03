import hashlib
from pathlib import Path
from typing import Optional

import frontmatter
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

from app.config import settings
from app.vectorstore import get_vectorstore

splitter = RecursiveCharacterTextSplitter(
    chunk_size=settings.chunk_size,
    chunk_overlap=settings.chunk_overlap,
    separators=["\n## ", "\n### ", "\n\n", "\n", " ", ""],
)


def _note_id(source_path: str) -> str:
    """Stable id for a note, used so re-ingesting an edited note replaces
    its old chunks instead of duplicating them."""
    return hashlib.sha256(source_path.encode()).hexdigest()[:16]


def ingest_note(
    content: str,
    source_path: str,
    title: Optional[str] = None,
    tags: Optional[list[str]] = None,
) -> int:
    """
    Chunk one note, embed the chunks, and upsert them into Chroma.
    Any previous chunks from the same source_path are deleted first,
    so editing a note in Obsidian and re-syncing keeps the index fresh
    instead of accumulating stale duplicates.

    Returns the number of chunks written.
    """
    post = frontmatter.loads(content) if content.lstrip().startswith("---") else None
    body = post.content if post else content
    meta_title = title or (post.get("title") if post else None) or Path(source_path).stem
    meta_tags = tags or (post.get("tags") if post else None) or []

    note_id = _note_id(source_path)
    vs = get_vectorstore()

    # Remove old chunks for this note before writing new ones (upsert behavior)
    existing = vs.get(where={"note_id": note_id})
    if existing and existing.get("ids"):
        vs.delete(ids=existing["ids"])

    chunks = splitter.split_text(body)
    docs = [
        Document(
            page_content=chunk,
            metadata={
                "note_id": note_id,
                "source_path": source_path,
                "title": meta_title,
                "tags": ", ".join(meta_tags) if isinstance(meta_tags, list) else str(meta_tags),
                "chunk_index": i,
            },
        )
        for i, chunk in enumerate(chunks)
    ]

    if docs:
        ids = [f"{note_id}-{i}" for i in range(len(docs))]
        vs.add_documents(docs, ids=ids)

    return len(docs)


def delete_note(source_path: str) -> int:
    """Remove all chunks belonging to a note (e.g. Obsidian file deleted)."""
    note_id = _note_id(source_path)
    vs = get_vectorstore()
    existing = vs.get(where={"note_id": note_id})
    ids = existing.get("ids", []) if existing else []
    if ids:
        vs.delete(ids=ids)
    return len(ids)


def ingest_directory(vault_path: str) -> dict:
    """One-off bulk ingest of an entire Obsidian vault (or any folder of
    markdown files). Useful for the initial backfill before Make.com
    takes over incremental syncing."""
    root = Path(vault_path)
    results = {"files": 0, "chunks": 0}
    for md_file in root.rglob("*.md"):
        text = md_file.read_text(encoding="utf-8")
        n = ingest_note(text, source_path=str(md_file.relative_to(root)))
        results["files"] += 1
        results["chunks"] += n
    return results
