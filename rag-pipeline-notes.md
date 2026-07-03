---
title: LangChain RAG Pipeline Notes
tags: [ai, langchain, rag, project]
---

## Why local embeddings

Using sentence-transformers locally instead of an API-based embedding model
avoids per-chunk API costs during re-indexing and keeps the vault private —
note content never leaves the machine except the final question sent to Claude.

## Chunking strategy

Splitting on markdown headers first, then paragraphs, keeps each chunk
topically coherent instead of cutting mid-thought. Chunk size of ~800 chars
balances retrieval precision against having enough context per chunk.
